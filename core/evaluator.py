# -*- coding: utf-8 -*-
"""
evaluator.py
评估引擎：仅使用用户自行添加的大模型 API（OpenAI 兼容 Chat Completions）。

原则：
    - 不包含任何本地启发式评分逻辑，也不做静默回退；
    - 维度分 0~10，权重之和为 1.0；加权总分 = Σ(维度分 × 权重) × 10（0~100）；
    - 网络、鉴权、返回格式等任何异常都会抛出 LLMEvaluationError，由界面提示失败。
"""

import difflib
import json
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Tuple
from urllib.parse import urlsplit, urlunsplit

from .models import DocumentInfo, DimensionScore, EvaluationResult
from . import config


class LLMEvaluationError(Exception):
    """大模型评估失败（配置缺失、网络异常、返回格式错误等）。"""


MAX_PROMPT_CHARS = 30000
FALLBACK_PROMPT_CHARS = (12000, 6000)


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

    total = round(_clamp(weighted * 10, 0, 100), 1)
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
    )


# ---------------------------------------------------------------------------
# 大模型评估
# ---------------------------------------------------------------------------
def build_llm_prompt(doc: DocumentInfo, max_text_chars: int = MAX_PROMPT_CHARS) -> Tuple[str, str]:
    """构建发给大模型的系统提示词与用户提示词（同时用于提示词留档）。"""
    dimension_desc = "\n".join(
        f"{i + 1}. {d['name']}（权重 {int(d['weight'] * 100)}%）：{d['desc']}"
        for i, d in enumerate(config.DIMENSIONS)
    )
    system_prompt = (
        "你是一位严格的文档质量评审专家。请依据给定的评估维度对文档打分并撰写评语。"
        "你必须仅返回合法的 JSON，不要输出任何额外文字或 Markdown 代码块标记。"
    )
    user_prompt = (
        f"请评估以下文档，并严格按照要求输出 JSON。\n\n"
        f"【评估维度】\n{dimension_desc}\n\n"
        f"【输出格式要求】\n"
        f"返回一个 JSON 对象，包含键 \"dimensions\"，其值为数组，每个元素包含：\n"
        f"  - \"key\": 维度标识（必须使用下面给出的 key）\n"
        f"  - \"score\": 0~10 的数字评分\n"
        f"  - \"comment\": 针对该维度的具体评语（中文，不少于 20 字）\n"
        f"维度 key 列表：{', '.join(d['key'] for d in config.DIMENSIONS)}\n\n"
        f"【文档内容】\n{doc.text[:max_text_chars]}\n"
    )
    return system_prompt, user_prompt


def result_from_llm_response(doc: DocumentInfo, content: str) -> EvaluationResult:
    """解析大模型返回的 JSON 文本并组装 EvaluationResult（不联网，便于测试/预览）。"""
    text = (content or "").strip()
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        # 某些兼容接口不带 response_format 时会输出 Markdown 代码块，尝试截取首个 JSON 对象
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise LLMEvaluationError("模型返回内容不是合法 JSON")
        try:
            parsed = json.loads(text[start:end + 1])
        except (TypeError, ValueError) as exc:
            raise LLMEvaluationError("模型返回内容不是合法 JSON") from exc
    if not isinstance(parsed, dict) or not isinstance(parsed.get("dimensions"), list):
        raise LLMEvaluationError("模型返回格式错误：缺少 dimensions 数组")

    raw_scores: Dict[str, Dict[str, Any]] = {}
    for item in parsed["dimensions"]:
        if isinstance(item, dict) and item.get("key"):
            raw_scores[str(item["key"])] = item

    scores: Dict[str, Tuple[float, str, Dict[str, Any]]] = {}
    for d in config.DIMENSIONS:
        item = raw_scores.get(d["key"], {})
        try:
            score = _clamp(float(item.get("score", 6)))
        except (TypeError, ValueError) as exc:
            raise LLMEvaluationError(f"模型对维度「{d['name']}」返回了无效评分") from exc
        comment = str(item.get("comment", "")).strip()
        if not comment:
            comment = f"{d['name']}表现一般，建议进一步完善。"
        scores[d["key"]] = (round(score, 1), comment, {"评分来源": "大模型评估"})
    return assemble(doc, scores, llm_raw=content)


def _chat_completion_urls(api_base: str) -> List[str]:
    """把用户填写的 API 地址规范化为待尝试的 Chat Completions 端点。

    支持：
      - 完整端点：https://host/.../chat/completions（原样使用，不重复拼接）
      - Base URL：https://host/v1 或 https://host/compatible-mode/v1
        → 追加 /chat/completions
      - 裸域名/不完整路径：额外尝试追加 /v1/chat/completions（如仅填 https://api.openai.com）
    """
    raw = api_base.strip()
    parts = urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise LLMEvaluationError("API 地址格式无效，需以 http:// 或 https:// 开头")

    path = parts.path.rstrip("/")
    if path.lower().endswith("/chat/completions"):
        paths = [path]
    elif path.lower().endswith("/v1"):
        paths = [path + "/chat/completions"]
    else:
        # 未以 /v1 结尾：优先 OpenAI 兼容网关常见的 /v1/chat/completions，再尝试直接拼接
        paths = [path + "/v1/chat/completions", path + "/chat/completions"]

    urls: List[str] = []
    for candidate in paths:
        url = urlunsplit((parts.scheme, parts.netloc, candidate, parts.query, ""))
        if url not in urls:
            urls.append(url)
    return urls


def _extract_http_error_detail(exc: urllib.error.HTTPError, api_key: str = "") -> str:
    """从 HTTP 错误响应中提取服务端错误信息（脱敏并截断，便于界面给出可操作提示）。"""
    try:
        raw = exc.read(8192)
    except Exception:
        return ""
    if not raw:
        return ""
    text = raw.decode("utf-8", errors="replace").strip()
    message = ""
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict):
                message = str(err.get("message") or err.get("msg") or err.get("detail") or "")
            elif err:
                message = str(err)
            if not message:
                message = str(
                    data.get("message") or data.get("msg") or data.get("detail") or data.get("error_description") or ""
                )
    except (TypeError, ValueError):
        message = ""
    if not message:
        message = re.sub(r"<[^>]+>", " ", text)
        message = re.sub(r"\s+", " ", message).strip()
    if api_key:
        message = message.replace(api_key, "***")
    message = re.sub(r"\s+", " ", message).strip()
    if len(message) > 220:
        message = message[:220] + "…"
    return message


def _is_context_length_error(detail: str) -> bool:
    lowered = detail.lower()
    keywords = (
        "context", "max_tokens", "maximum length", "token limit", "too many tokens",
        "too long", "length limit", "exceed", "上下文", "过长", "超过", "长度",
    )
    return any(word in lowered for word in keywords)


def _http_error_message(exc: urllib.error.HTTPError, detail: str = "") -> str:
    message = f"大模型调用失败：HTTP {exc.code} {exc.reason}"
    if detail:
        message += f"（服务端返回：{detail}）"
    if exc.code == 405 and not detail:
        message += "（接口拒绝该请求方法：请检查 API 地址是否为 OpenAI 兼容的 Base URL，如 …/v1，网页聊天地址不能作为 API 地址）"
    elif exc.code == 404 and not detail:
        message += "（接口路径不存在：请检查 API 地址，可填 Base URL（如 …/v1）或完整 …/chat/completions 地址）"
    elif exc.code in (401, 403) and not detail:
        message += "（鉴权失败：请检查 API Key 是否正确、是否拥有该模型权限）"
    elif exc.code == 429 and not detail:
        message += "（请求过于频繁或额度不足，请稍后重试）"
    elif exc.code == 400 and not detail:
        message += "（请检查模型名称、API 地址与该服务商支持的参数，确认模型 ID 填写正确）"
    return message


def _extract_supported_models(detail: str) -> List[str]:
    """从 400 错误信息中提取服务端声明的可用模型 ID 列表。

    例：The supported API model names are deepseek-flash, deepseek-v4-pro,
    but you passed DeepSeek 4.1Flash.
    """
    match = re.search(
        r"supported\s+(?:api\s+)?models?(?:\s+names?)?\s+(?:are|is)\s+(.+?)"
        r"(?:,\s*but\s+you\s+passed|[.;]|$)",
        detail,
        re.IGNORECASE,
    )
    if not match:
        return []
    raw = match.group(1)
    names = []
    for item in re.split(r"\s*,\s*|\s+and\s+|、|；", raw):
        name = item.strip().strip("\"'` ")
        if name and len(name) <= 80 and name not in names:
            names.append(name)
    return names


def _pick_model_id(requested: str, supported: List[str]) -> str | None:
    """按归一化相似度从服务端支持列表中选择最匹配的模型 ID；不确定时返回 None。"""
    req_norm = re.sub(r"[^a-z0-9]", "", requested.lower())
    if not req_norm:
        return None
    scored = []
    for candidate in supported:
        cand_norm = re.sub(r"[^a-z0-9]", "", candidate.lower())
        if not cand_norm:
            continue
        score = 1.0 if cand_norm == req_norm else difflib.SequenceMatcher(
            None, req_norm, cand_norm
        ).ratio()
        scored.append((score, candidate))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_name = scored[0]
    if best_score < 0.72:
        return None
    if len(scored) > 1 and best_score - scored[1][0] < 0.05:
        return None
    return best_name


# 记录「用户填写的模型名 → 服务端实际接受的模型 ID」映射（仅内存，不含凭据）
_MODEL_ID_CACHE: Dict[Tuple[str, str], str] = {}


def _request_llm_content(
    url: str,
    api_key: str,
    payload: Dict[str, Any],
    timeout: float,
) -> str:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        result = json.loads(resp.read().decode("utf-8"))
    return result["choices"][0]["message"]["content"]


def call_llm(doc: DocumentInfo, llm_config: Dict[str, Any]) -> EvaluationResult:
    """调用用户配置的 OpenAI 兼容接口；失败直接抛 LLMEvaluationError，不回退。"""
    api_base = str(llm_config.get("api_base") or "").strip()
    api_key = str(llm_config.get("api_key") or "").strip()
    model = str(llm_config.get("model") or "").strip()
    if not api_base or not api_key or not model:
        raise LLMEvaluationError("模型 API 配置不完整（需要模型名称、API 地址与 API Key）")

    urls = _chat_completion_urls(api_base)
    timeout = llm_config.get("timeout", 60)
    temperature = llm_config.get("temperature", config.LLM_CONFIG["temperature"])
    cache_key = (api_base.lower(), model)
    model_override: str | None = _MODEL_ID_CACHE.get(cache_key)
    url_index = 0
    use_response_format = True
    use_temperature = True
    text_limit = MAX_PROMPT_CHARS

    while True:
        url = urls[url_index]
        system_prompt, user_prompt = build_llm_prompt(doc, text_limit)
        payload: Dict[str, Any] = {
            "model": model_override or model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if use_temperature:
            payload["temperature"] = temperature
        if use_response_format:
            payload["response_format"] = {"type": "json_object"}

        try:
            content = _request_llm_content(url, api_key, payload, timeout)
            if model_override:
                _MODEL_ID_CACHE[cache_key] = model_override
            return result_from_llm_response(doc, content)
        except urllib.error.HTTPError as exc:
            detail = _extract_http_error_detail(exc, api_key)
            # 404/405 多为 Base URL / 路径不匹配：仅对剩余候选地址再试
            if exc.code in (404, 405) and url_index < len(urls) - 1:
                url_index += 1
                continue
            # 400：模型名不是服务端可用的 model ID 时，从服务端支持列表匹配后重试一次
            if exc.code == 400 and model_override is None:
                supported = _extract_supported_models(detail)
                matched_model = _pick_model_id(model, supported) if supported else None
                if matched_model and matched_model.lower() != model.lower():
                    model_override = matched_model
                    continue
            # 400 且提示上下文超长：按更短文档截断重试（先于参数兼容重试，避免多余请求）
            if exc.code == 400 and _is_context_length_error(detail):
                next_limits = [n for n in FALLBACK_PROMPT_CHARS if n < text_limit and n < len(doc.text)]
                if next_limits:
                    text_limit = next_limits[0]
                    continue
            # 400：兼容不支持 response_format（json_object）的网关，去掉该参数重试一次
            if exc.code == 400 and use_response_format:
                use_response_format = False
                continue
            # 400：部分推理/兼容模型不接受 temperature，去掉该参数再试一次
            if exc.code == 400 and use_temperature:
                use_temperature = False
                continue
            raise LLMEvaluationError(_http_error_message(exc, detail)) from exc
        except LLMEvaluationError:
            raise
        except Exception as exc:  # 网络/响应结构等异常直接上报
            raise LLMEvaluationError(f"大模型调用失败：{exc}") from exc


def evaluate(doc: DocumentInfo, llm_config: Dict[str, Any] = None) -> EvaluationResult:
    """统一评估入口：必须提供有效的用户模型配置，无本地评分兜底。"""
    if (
        not llm_config
        or not llm_config.get("enabled")
        or not llm_config.get("api_key")
        or not llm_config.get("api_base")
        or not llm_config.get("model")
    ):
        raise LLMEvaluationError("尚未配置可用的模型 API")
    return call_llm(doc, llm_config)
