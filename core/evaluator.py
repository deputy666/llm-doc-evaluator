# -*- coding: utf-8 -*-
"""
evaluator.py
评估引擎：仅使用用户自行添加的大模型 API（OpenAI 兼容 Chat Completions）。

原则：
    - 不包含任何本地启发式评分逻辑，也不做静默回退；
    - 维度分 0~10，权重之和为 1.0；原始总分 = Σ(维度分 × 权重) × 10（0~100），
      再按 config.SCORE_SCALE / SCORE_OFFSET 做线性标定得到对外总分；
    - 网络、鉴权、返回格式等任何异常都会抛出 LLMEvaluationError，由界面提示失败。

长文与缓存策略：
    - 单次请求只放入 PROMPT_CHUNK_CHARS 个字符；超出时按段落/句子边界切分为多段，
      逐段送评后再做一次全文综合汇总，保证全文都被评估而不是只评开头；
    - 仅当分段数超过 MAX_PROMPT_CHUNKS 时才截断，并在结果中明确记录截断与覆盖率；
    - 所有静态说明（角色、维度标准、评分原则、输出格式）都放在同一段 system 提示词中，
      动态文档内容只放在 user 消息末尾，使多次调用共享稳定前缀，提高服务商自动
      提示词缓存（prefix cache）命中率；
    - 解析返回体中的缓存命中/未命中 token 数并在结果中保留，界面可展示命中率。
"""

import json
import re
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from .models import DocumentInfo, DimensionScore, EvaluationResult
from . import config


class LLMEvaluationError(Exception):
    """大模型评估失败（配置缺失、网络异常、返回格式错误等）。"""


ProgressCallback = Optional[Callable[[str], None]]


def _clamp(x: float, lo: float = 0.0, hi: float = 10.0) -> float:
    return max(lo, min(hi, x))


# ---------------------------------------------------------------------------
# 结果组装
# ---------------------------------------------------------------------------
def _grade_of(total: float) -> Tuple[str, str]:
    for low, high, grade, comment in config.GRADE_BANDS:
        if low <= total <= high:
            return grade, comment
    return config.GRADE_BANDS[-1][2], config.GRADE_BANDS[-1][3]


def assemble(
    doc: DocumentInfo,
    scores: Dict[str, Tuple[float, str, Dict[str, Any]]],
    llm_raw: str = "",
) -> EvaluationResult:
    """把各维度得分组装成完整评估结果（engine 固定为 llm）。"""
    dimensions = []
    weighted = 0.0
    for d in config.DIMENSIONS:
        s, comment, evidence = scores[d["key"]]
        dimensions.append(
            DimensionScore(
                key=d["key"],
                name=d["name"],
                weight=d["weight"],
                score=s,
                comment=comment,
                evidence=evidence,
            )
        )
        weighted += s * d["weight"]

    raw_total = _clamp(weighted * 10, 0, 100)
    scale = float(getattr(config, "SCORE_SCALE", 1.0))
    offset = float(getattr(config, "SCORE_OFFSET", 0.0))
    total = round(_clamp(raw_total * scale + offset, 0, 100), 1)
    grade, overall = _grade_of(total)

    ranked = sorted(dimensions, key=lambda x: x.score, reverse=True)
    strengths = [f"{d.name}（{d.score:g}分）" for d in ranked[:2] if d.score >= 7]
    weaknesses = [f"{d.name}（{d.score:g}分）" for d in ranked[-2:] if d.score < 8]
    suggestions = [f"【{d.name}】{d.comment}" for d in ranked[-3:] if d.score < 9]

    return EvaluationResult(
        document=doc,
        dimensions=dimensions,
        total_score=total,
        grade=grade,
        overall_comment=overall,
        strengths=strengths,
        weaknesses=weaknesses,
        suggestions=suggestions,
        engine="llm",
        llm_raw_response=llm_raw,
        covered_chars=doc.char_count,
    )


# ---------------------------------------------------------------------------
# 提示词：静态部分全部集中在 system，动态内容放 user 末尾（利于前缀缓存）
# ---------------------------------------------------------------------------
def build_system_prompt() -> str:
    """构建稳定不变的 system 提示词（所有请求共用，便于命中提示词缓存）。"""
    blocks = []
    for i, d in enumerate(config.DIMENSIONS, 1):
        block = f"{i}. {d['name']}（权重 {int(d['weight'] * 100)}%）：{d['desc']}"
        criteria = d.get("criteria") or []
        if criteria:
            block += "\n   评分要点：" + "；".join(criteria)
        blocks.append(block)
    rubric = "\n".join(blocks)
    keys = ", ".join(d["key"] for d in config.DIMENSIONS)
    return (
        "你是一位严格、公正的文档质量评审专家。请依据统一的评分标准评估文档，"
        "并且只返回一个合法 JSON 对象，不要输出 Markdown 代码块标记或任何额外文字。\n\n"
        "【评估维度（每项 0~10 分，可保留 1 位小数）】\n"
        f"{rubric}\n\n"
        "【评分原则】\n"
        "1. 以文档中实际出现的内容为唯一依据，不臆测、不编造文档没有的信息或数据。\n"
        "2. 严格区分原文质量与文本提取痕迹：若文档信息标注来源为 PDF 等自动提取文本，"
        "其中可能包含断行、连字符、图注或公式/表格错位等提取痕迹；不要仅因这些提取痕迹扣减"
        "“语言表达”或“格式规范”分数，应判断是否为作者原文本身的表达或格式问题。\n"
        "3. 对长文档分段评估时，每次只评价当前片段可见的内容，不要因为看不到其他片段而扣减"
        "“内容完整性”，重点评价本片段的信息密度、逻辑、表达、事实与格式；系统随后会汇总"
        "所有片段给出全文最终评分。\n"
        "4. 评分尺度参考：9~10 分优秀；7~8.9 分良好；6~6.9 分中等；4~5.9 分及格；4 分以下待改进。\n"
        "5. 每个维度的评语使用中文，结合文档具体内容说明依据与改进点，约 20~120 字。\n\n"
        "【输出格式要求】\n"
        '返回 JSON 对象，结构为：{"dimensions": [{"key": "...", "score": 0~10 的数字, '
        '"comment": "..."}]}\n'
        f"dimensions 必须且只能包含以下 6 个 key：{keys}"
    )


def _source_description(doc: DocumentInfo) -> str:
    if doc.source_type == "pdf":
        return "PDF 自动提取文本（可能存在断行、图注/公式错位等提取痕迹）"
    if doc.source_type == "docx":
        return "DOCX 提取文本"
    if doc.source_type == "txt":
        return "TXT 文本"
    return "直接输入文本"


def build_llm_prompt(doc: DocumentInfo, text: Optional[str] = None) -> Tuple[str, str]:
    """构建单次评估的 system / user 提示词（text 缺省时使用整篇文档）。"""
    body = doc.text if text is None else text
    user_prompt = (
        "【任务】请对下面这份文档执行六维度评估，并严格按系统说明返回 JSON。\n"
        f"【文档信息】文件名：{doc.filename}；来源：{_source_description(doc)}；"
        f"本次送评字符数：{len(body)}；全文段落数：{doc.paragraph_count}\n"
        f"【文档正文】\n{body}\n"
    )
    return build_system_prompt(), user_prompt


def _build_chunk_prompt(
    doc: DocumentInfo, chunk: str, index: int, total: int, start: int, end: int
) -> Tuple[str, str]:
    """构建长文分段评估的提示词：任务说明保持稳定前缀，动态片段置于末尾。"""
    system_prompt = build_system_prompt()
    user_prompt = (
        "【任务】下面是一份长文档的其中一个片段。请仅就本片段可见内容完成六维度评估；"
        "不要因为看不到其他片段而扣减“内容完整性”，重点评价本片段的信息密度、逻辑衔接、"
        "语言、事实与格式，并严格按系统说明返回 JSON。\n"
        "【片段处理规则】\n"
        "- 本片段的评分与评语将用于后续全文汇总，请如实反映本片段质量；\n"
        "- 不要猜测或补写本片段之外的内容；\n"
        "- 若片段从句子中间开始或结束，请忽略边界处的残缺词句。\n"
        f"【片段信息】第 {index}/{total} 段；字符范围 {start}-{end}；"
        f"来源：{_source_description(doc)}；片段字符数：{len(chunk)}\n"
        f"【片段正文】\n{chunk}\n"
    )
    return system_prompt, user_prompt


def _build_synthesis_prompt(
    doc: DocumentInfo,
    chunk_reports: List[Dict[str, Any]],
    total_chunks: int,
    truncated: bool,
    total_chars: int,
    covered_chars: int,
) -> Tuple[str, str]:
    """构建长文汇总提示词：把各片段评估结果按顺序交给模型综合成全文评分。"""
    system_prompt = build_system_prompt()
    coverage = (
        f"已评估 {len(chunk_reports)}/{total_chunks} 段（已截断，仅覆盖前 {covered_chars} 字，"
        f"全文 {total_chars} 字）"
        if truncated
        else f"已完整评估 {len(chunk_reports)} 段，覆盖全文 {total_chars} 字"
    )
    reports_json = json.dumps(chunk_reports, ensure_ascii=False, separators=(",", ":"))
    user_prompt = (
        "【任务】下面是一份长文档按顺序分段评估的结果汇总。请综合所有片段，给出全文最终的"
        "六维度评分与评语，并严格按系统说明返回 JSON。\n"
        "【汇总要求】\n"
        "- 最终评分应体现全文整体质量，综合各片段得分与评语，而不是只看第一段或简单取平均；\n"
        "- 评语要指出全文层面的主要优点与问题，避免把小片段的局部问题夸大；\n"
        "- 各片段得分仅代表该片段局部质量，最终评分可结合全文修正；\n"
        "- 若标注为已截断，评语中不要臆测未评估部分的内容。\n"
        f"【文档信息】文件名：{doc.filename}；来源：{_source_description(doc)}；"
        f"字符数：{total_chars}；分段覆盖情况：{coverage}\n"
        f"【各片段评估结果】\n{reports_json}\n"
    )
    return system_prompt, user_prompt


# ---------------------------------------------------------------------------
# 长文切分
# ---------------------------------------------------------------------------
def _split_text_chunks(text: str, budget: int) -> List[Tuple[int, int, str]]:
    """把文本按段落/句子边界切分为不超过 budget 字符的片段，返回 (start, end, 内容)。"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= budget:
        return [(0, len(text), text)]

    chunks: List[Tuple[int, int, str]] = []
    n = len(text)
    pos = 0
    while pos < n:
        if n - pos <= budget:
            piece = text[pos:].strip()
            if piece:
                chunks.append((pos, n, piece))
            break
        window = text[pos:pos + budget]
        min_cut = max(1, int(budget * 0.5))
        cut = -1
        # 优先在段落/换行边界切分
        for sep in ("\n\n", "\n"):
            idx = window.rfind(sep)
            if idx >= min_cut:
                cut = idx + len(sep)
                break
        # 其次在句末标点处切分
        if cut == -1:
            best = -1
            for sep in ("。", "！", "？", "；", "! ", "? ", "; ", ". "):
                idx = window.rfind(sep)
                if idx >= min_cut:
                    best = max(best, idx + len(sep))
            cut = best if best != -1 else budget
        end = pos + cut
        piece = text[pos:end].strip()
        if piece:
            chunks.append((pos, end, piece))
        pos = end
        while pos < n and text[pos].isspace():
            pos += 1
    return chunks


def _plan_chunks(text: str) -> Tuple[List[Tuple[int, int, str]], int, bool]:
    """返回 (实际评估的分段列表, 原始分段总数, 是否截断)。"""
    budget = max(1000, int(getattr(config, "PROMPT_CHUNK_CHARS", 24000)))
    max_chunks = max(1, int(getattr(config, "MAX_PROMPT_CHUNKS", 24)))
    all_chunks = _split_text_chunks(text, budget)
    truncated = len(all_chunks) > max_chunks
    selected = all_chunks[:max_chunks] if truncated else all_chunks
    return selected, len(all_chunks), truncated


# ---------------------------------------------------------------------------
# 返回解析与 HTTP 调用
# ---------------------------------------------------------------------------
def _parse_dimensions_payload(content: str) -> Dict[str, Tuple[float, str]]:
    """解析模型返回的 JSON，返回 key -> (score, comment)。"""
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise LLMEvaluationError("模型返回内容不是合法 JSON") from exc
    if not isinstance(parsed, dict) or not isinstance(parsed.get("dimensions"), list):
        raise LLMEvaluationError("模型返回格式错误：缺少 dimensions 数组")

    raw_scores: Dict[str, Dict[str, Any]] = {}
    for item in parsed["dimensions"]:
        if isinstance(item, dict) and item.get("key"):
            raw_scores[str(item["key"])] = item

    dims: Dict[str, Tuple[float, str]] = {}
    for d in config.DIMENSIONS:
        item = raw_scores.get(d["key"], {})
        try:
            score = _clamp(float(item.get("score", 6)))
        except (TypeError, ValueError) as exc:
            raise LLMEvaluationError(f"模型对维度「{d['name']}」返回了无效评分") from exc
        comment = str(item.get("comment", "")).strip()
        if not comment:
            comment = f"{d['name']}表现一般，建议进一步完善。"
        dims[d["key"]] = (round(score, 1), comment)
    return dims


def result_from_llm_response(doc: DocumentInfo, content: str) -> EvaluationResult:
    """解析大模型返回的 JSON 文本并组装 EvaluationResult（不联网，便于测试/预览）。"""
    dims = _parse_dimensions_payload(content)
    scores: Dict[str, Tuple[float, str, Dict[str, Any]]] = {
        key: (score, comment, {"评分来源": "大模型评估"})
        for key, (score, comment) in dims.items()
    }
    return assemble(doc, scores, llm_raw=content)


def _extract_usage(data: Dict[str, Any]) -> Dict[str, int]:
    """从返回体 usage 中提取提示词 token 与缓存命中/未命中 token 数。"""
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return {"prompt": 0, "hit": 0, "miss": 0}
    prompt = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    details = usage.get("prompt_tokens_details")
    hit = 0
    for key in ("prompt_cache_hit_tokens", "cached_tokens"):
        if usage.get(key) is not None:
            hit = int(usage.get(key) or 0)
            break
    if not hit and isinstance(details, dict):
        hit = int(details.get("cached_tokens") or 0)
    miss = int(usage.get("prompt_cache_miss_tokens") or 0)
    if not miss and prompt:
        miss = max(0, prompt - hit)
    return {"prompt": prompt, "hit": hit, "miss": miss}


def _merge_usage(acc: Dict[str, int], usage: Dict[str, int]) -> None:
    for key in ("prompt", "hit", "miss"):
        acc[key] = acc.get(key, 0) + int(usage.get(key, 0))


def _request_json(
    messages: List[Dict[str, str]], llm_config: Dict[str, Any]
) -> Tuple[str, Dict[str, int]]:
    """发起一次 OpenAI 兼容 Chat Completions 请求，返回 (content, usage)。"""
    api_base = str(llm_config.get("api_base") or "").strip()
    api_key = str(llm_config.get("api_key") or "").strip()
    model = str(llm_config.get("model") or "").strip()
    payload = {
        "model": model,
        "messages": messages,
        "temperature": llm_config.get("temperature", config.LLM_CONFIG["temperature"]),
        "response_format": {"type": "json_object"},
    }
    url = api_base.rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=llm_config.get("timeout", 60)) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
    except LLMEvaluationError:
        raise
    except Exception as exc:  # 网络/鉴权/响应结构等异常直接上报
        raise LLMEvaluationError(f"大模型调用失败：{exc}") from exc
    return content, _extract_usage(data)


def _report_progress(progress: ProgressCallback, text: str) -> None:
    if progress is None:
        return
    try:
        progress(text)
    except Exception:
        pass


def _apply_coverage(
    result: EvaluationResult,
    chunk_count: int,
    covered_chars: int,
    total_chars: int,
    truncated: bool,
    total_chunks: int,
) -> None:
    result.chunk_count = chunk_count
    result.covered_chars = covered_chars
    result.truncated = truncated
    if truncated:
        pct = covered_chars / total_chars * 100 if total_chars else 0.0
        result.coverage_note = (
            f"内容过长已截断：仅评估前 {covered_chars:,} 字（约 {pct:.0f}%，全文 {total_chars:,} 字），"
            "其余内容未送入模型，评分仅反映已评估部分。"
        )
    elif chunk_count > 1:
        result.coverage_note = (
            f"长文已分段完整评估：全文 {total_chars:,} 字分为 {chunk_count} 段，"
            "逐段评估后综合汇总，无截断。"
        )
    else:
        result.coverage_note = ""
    if truncated and total_chunks > chunk_count:
        result.coverage_note += f"（原文档需 {total_chunks} 段，最多评估 {chunk_count} 段）"


def call_llm(
    doc: DocumentInfo, llm_config: Dict[str, Any], progress: ProgressCallback = None
) -> EvaluationResult:
    """调用用户配置的 OpenAI 兼容接口；长文自动分段评估并汇总，失败直接抛错。"""
    api_base = str(llm_config.get("api_base") or "").strip()
    api_key = str(llm_config.get("api_key") or "").strip()
    model = str(llm_config.get("model") or "").strip()
    if not api_base or not api_key or not model:
        raise LLMEvaluationError("模型 API 配置不完整（需要模型名称、API 地址与 API Key）")

    chunks, total_chunks, truncated = _plan_chunks(doc.text)
    if not chunks:
        raise LLMEvaluationError("文档内容为空，无法评估")
    total_chars = len(doc.text.strip())
    usage_acc: Dict[str, int] = {"prompt": 0, "hit": 0, "miss": 0}

    # 短文档或仅一段：单次评估
    if len(chunks) == 1 and not truncated:
        start, end, body = chunks[0]
        system_prompt, user_prompt = build_llm_prompt(doc, text=body)
        content, usage = _request_json(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            llm_config,
        )
        _merge_usage(usage_acc, usage)
        result = result_from_llm_response(doc, content)
        covered = max(0, min(total_chars, len(body)))
        _apply_coverage(result, 1, covered, total_chars, False, total_chunks)
        result.cache_hit_tokens = usage_acc["hit"]
        result.cache_miss_tokens = usage_acc["miss"]
        return result

    # 长文档：逐段评估 -> 汇总综合
    chunk_reports: List[Dict[str, Any]] = []
    covered_chars = 0
    for i, (start, end, body) in enumerate(chunks, 1):
        _report_progress(progress, f"长文分段评估：正在分析第 {i}/{len(chunks)} 段…")
        system_prompt, user_prompt = _build_chunk_prompt(
            doc, body, i, len(chunks), start, end
        )
        try:
            content, usage = _request_json(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                llm_config,
            )
            _merge_usage(usage_acc, usage)
            dims = _parse_dimensions_payload(content)
        except LLMEvaluationError as exc:
            raise LLMEvaluationError(
                f"长文第 {i}/{len(chunks)} 段评估失败：{exc}"
            ) from exc
        covered_chars += len(body)
        chunk_reports.append(
            {
                "segment": i,
                "chars": len(body),
                "dimensions": {
                    key: {"score": score, "comment": comment[:200]}
                    for key, (score, comment) in dims.items()
                },
            }
        )

    _report_progress(progress, "已完成各段分析，正在综合汇总全文评分…")
    system_prompt, user_prompt = _build_synthesis_prompt(
        doc, chunk_reports, total_chunks, truncated, total_chars, covered_chars
    )
    try:
        content, usage = _request_json(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            llm_config,
        )
        _merge_usage(usage_acc, usage)
        result = result_from_llm_response(doc, content)
    except LLMEvaluationError as exc:
        raise LLMEvaluationError(f"长文汇总评估失败：{exc}") from exc

    _apply_coverage(
        result,
        len(chunks),
        total_chars if not truncated else covered_chars,
        total_chars,
        truncated,
        total_chunks,
    )
    result.cache_hit_tokens = usage_acc["hit"]
    result.cache_miss_tokens = usage_acc["miss"]
    return result


def evaluate(
    doc: DocumentInfo, llm_config: Dict[str, Any] = None, progress: ProgressCallback = None
) -> EvaluationResult:
    """统一评估入口：必须提供有效的用户模型配置，无本地评分兜底。"""
    if (
        not llm_config
        or not llm_config.get("enabled")
        or not llm_config.get("api_key")
        or not llm_config.get("api_base")
        or not llm_config.get("model")
    ):
        raise LLMEvaluationError("尚未配置可用的模型 API")
    return call_llm(doc, llm_config, progress=progress)
