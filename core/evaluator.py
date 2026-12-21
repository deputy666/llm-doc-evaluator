# -*- coding: utf-8 -*-
"""
evaluator.py
评估引擎：内置启发式评分 + 可选大模型评分。

两种工作模式：
    1. heuristic（默认）：无需联网、无需 API Key，基于文本客观指标打分。
    2. llm：调用 OpenAI 兼容的 Chat Completions API，由大模型打分并撰写评语。
       若调用失败，自动回退到 heuristic，保证系统始终可用。

评分规则：
    - 每个维度 0~10 分，权重之和为 1.0；
    - 加权总分 = Σ(维度分 × 权重) × 10，落在 0~100；
    - 等级按 config.GRADE_BANDS 划分。
"""

import json
import urllib.request
import urllib.error
from typing import Dict, Any, List, Tuple

from .models import DocumentInfo, DimensionScore, EvaluationResult
from .analyzer import analyze
import config


def _clamp(x: float, lo: float = 0.0, hi: float = 10.0) -> float:
    return max(lo, min(hi, x))


def _band(score: float) -> str:
    if score >= 9:
        return "优秀"
    if score >= 8:
        return "良好"
    if score >= 7:
        return "中等"
    if score >= 6:
        return "及格"
    return "待改进"


def _norm(value: float, full: float) -> float:
    """将指标归一化到 0~1。"""
    return min(max(value / full, 0.0), 1.0)


# ---------------------------------------------------------------------------
# 各维度启发式评分函数
# 返回 (score, comment, evidence)
# ---------------------------------------------------------------------------

def score_content(f: Dict[str, Any]) -> Tuple[float, str, Dict[str, Any]]:
    length_factor = _norm(f["nonspace_count"], 800)
    para_factor = _norm(f["paragraph_count"], 5)
    detail_factor = _norm(f["number_count"] + f["list_count"], 8)

    score = _clamp(1.5 + 4.5 * length_factor + 2 * para_factor + 2 * detail_factor)

    issues = []
    if length_factor < 0.4:
        issues.append("篇幅偏短，论述展开不足")
    if para_factor < 0.4:
        issues.append("段落划分较少，内容组织单薄")
    if detail_factor < 0.4:
        issues.append("缺少数据、案例等支撑性细节")

    if score >= 8.5:
        comment = "内容充实完整，主题覆盖全面，并有充足的数据与细节支撑。"
    elif issues:
        comment = "内容基本成篇，但" + "；".join(issues) + "，建议补充论据与具体细节。"
    else:
        comment = "内容较完整，主题明确，建议进一步丰富典型案例以提升说服力。"

    evidence = {
        "正文字数": f["nonspace_count"],
        "段落数": f["paragraph_count"],
        "数据/列表元素数": f["number_count"] + f["list_count"],
    }
    return round(score, 1), comment, evidence


def score_structure(f: Dict[str, Any]) -> Tuple[float, str, Dict[str, Any]]:
    heading_factor = _norm(f["heading_count"], 4)
    frame_factor = _norm(f["intro_hits"] + f["conclusion_hits"], 3)
    transition_factor = _norm(f["transition_count"], 8)
    para_factor = _norm(f["paragraph_count"], 5)

    score = _clamp(2 + 3 * heading_factor + 2 * frame_factor + 2 * transition_factor + 1 * para_factor)

    issues = []
    if heading_factor < 0.3:
        issues.append("缺少清晰的标题层级")
    if frame_factor < 0.3:
        issues.append("引言/总结不明显，首尾呼应不足")
    if transition_factor < 0.3:
        issues.append("段落间过渡衔接较少")

    if score >= 8.5:
        comment = "结构清晰完整，标题层级分明，逻辑衔接自然，首尾呼应良好。"
    elif issues:
        comment = "整体结构尚可，但" + "；".join(issues) + "，建议优化篇章布局。"
    else:
        comment = "结构较清晰，建议增加小标题与过渡句，使层次更分明。"

    evidence = {
        "标题数": f["heading_count"],
        "引言/总结词命中": f["intro_hits"] + f["conclusion_hits"],
        "过渡词命中": f["transition_count"],
    }
    return round(score, 1), comment, evidence


def score_language(f: Dict[str, Any]) -> Tuple[float, str, Dict[str, Any]]:
    variation = _norm(f["sentence_len_std"], 15)
    punct = _norm(f["punctuation_types"], 6)
    vocab = _norm(f["vocab_diversity"], 0.35)
    avoid_long = 1 - _norm(f["long_sentence_ratio"], 0.3)
    avoid_short = 1 - _norm(f["short_sentence_ratio"], 0.3)
    repeat_penalty = _norm(f["repeated_phrase_ratio"], 0.15)

    score = _clamp(3 + 2 * variation + 1 * punct + 2 * vocab + 1 * avoid_long + 1 * avoid_short - 2 * repeat_penalty, 0.5)

    issues = []
    if variation < 0.35:
        issues.append("句式长度变化不足，表达略显呆板")
    if vocab < 0.4:
        issues.append("用词重复度偏高")
    if repeat_penalty > 0.5:
        issues.append("存在较多重复表述")
    if avoid_long < 0.4:
        issues.append("长句偏多，影响可读性")

    if score >= 8.5:
        comment = "语言流畅自然，句式富有变化，用词准确且标点规范。"
    elif issues:
        comment = "表达基本通顺，但" + "；".join(issues) + "，建议润色句式、丰富措辞。"
    else:
        comment = "语言表达较好，可进一步锤炼重点语句，增强可读性。"

    evidence = {
        "平均句长": f["avg_sentence_len"],
        "句长标准差": f["sentence_len_std"],
        "词汇丰富度": f["vocab_diversity"],
        "重复短语比例": f["repeated_phrase_ratio"],
    }
    return round(score, 1), comment, evidence


def score_accuracy(f: Dict[str, Any]) -> Tuple[float, str, Dict[str, Any]]:
    """事实准确性启发式代理指标（无法替代人工/大模型核查）。"""
    data_factor = _norm(f["number_count"], 6)
    citation_factor = _norm(f["citation_count"], 2)
    hedge_factor = _norm(f["hedge_count"], 4)

    score = _clamp(4 + 2 * data_factor + 2 * citation_factor + 2 * hedge_factor)

    issues = []
    if data_factor < 0.35:
        issues.append("缺少具体数据支撑")
    if citation_factor < 0.3:
        issues.append("缺少引用标注或参考来源")
    if hedge_factor < 0.3:
        issues.append("表述较为绝对，严谨性不足")

    if score >= 8.5:
        comment = "论述有数据与引用支撑，表述严谨客观，事实性表现较好。"
    elif issues:
        comment = "论述具备一定依据，但" + "；".join(issues) + "，建议补充来源并增强表述严谨性。"
    else:
        comment = "事实性表现尚可，建议增加可核查的数据与引用以提升可信度。"

    evidence = {
        "数字/数据数量": f["number_count"],
        "引用标志数": f["citation_count"],
        "严谨限定词命中": f["hedge_count"],
    }
    return round(score, 1), comment, evidence


def score_depth(f: Dict[str, Any]) -> Tuple[float, str, Dict[str, Any]]:
    vocab = _norm(f["vocab_diversity"], 0.35)
    insight = _norm(f["insight_count"], 8)
    conclusion = _norm(f["conclusion_hits"], 2)
    repeat_penalty = _norm(f["repeated_phrase_ratio"], 0.15)

    score = _clamp(2.5 + 3 * vocab + 3 * insight + 1.5 * conclusion - 2 * repeat_penalty, 0.5)

    issues = []
    if insight < 0.35:
        issues.append("分析性论述偏少，深度不足")
    if vocab < 0.4:
        issues.append("词汇多样性不足")
    if conclusion < 0.3:
        issues.append("缺少结论升华或独到观点")
    if repeat_penalty > 0.5:
        issues.append("模板化表述较多，原创性受限")

    if score >= 8.5:
        comment = "观点有深度，分析充分，体现独立思考与较强的原创性。"
    elif issues:
        comment = "有一定思考痕迹，但" + "；".join(issues) + "，建议加强分析与观点提炼。"
    else:
        comment = "内容具备一定深度，建议进一步加入对比、因果分析与个人见解。"

    evidence = {
        "词汇丰富度": f["vocab_diversity"],
        "深度分析词命中": f["insight_count"],
        "结论词命中": f["conclusion_hits"],
    }
    return round(score, 1), comment, evidence


def score_format(f: Dict[str, Any]) -> Tuple[float, str, Dict[str, Any]]:
    heading = _norm(f["heading_count"], 3)
    listing = _norm(f["list_count"], 4)
    clean = 1 - _norm(f["messy_count"], 5)
    blank_penalty = _norm(f["blank_lines"], max(f["line_count"] * 0.3, 1))

    score = _clamp(4 + 2 * heading + 2 * listing + 1 * clean + 1 * (1 - blank_penalty))

    issues = []
    if heading < 0.3:
        issues.append("标题层级不清晰")
    if listing < 0.25:
        issues.append("列表/编号使用较少")
    if clean < 0.8:
        issues.append("存在异常字符，排版需清理")
    if blank_penalty > 0.5:
        issues.append("空行过多，排版松散")

    if score >= 8.5:
        comment = "排版整洁规范，标题与列表层级清晰，格式统一。"
    elif issues:
        comment = "格式基本规范，但" + "；".join(issues) + "，建议统一排版格式。"
    else:
        comment = "格式尚可，建议补充标题层级与列表，使版面更规整。"

    evidence = {
        "标题数": f["heading_count"],
        "列表项数": f["list_count"],
        "异常字符数": f["messy_count"],
        "空行数": f["blank_lines"],
    }
    return round(score, 1), comment, evidence


SCORERS = {
    "content_completeness": score_content,
    "logical_structure": score_structure,
    "language_expression": score_language,
    "factual_accuracy": score_accuracy,
    "originality_depth": score_depth,
    "format_compliance": score_format,
}


# ---------------------------------------------------------------------------
# 结果组装
# ---------------------------------------------------------------------------

def _grade_of(total: float) -> Tuple[str, str]:
    for low, high, grade, comment in config.GRADE_BANDS:
        if low <= total <= high:
            return grade, comment
    return config.GRADE_BANDS[-1][2], config.GRADE_BANDS[-1][3]


def assemble(doc: DocumentInfo, scores: Dict[str, Tuple[float, str, Dict[str, Any]]],
             engine: str = "heuristic", llm_raw: str = "") -> EvaluationResult:
    """把各维度得分组装成完整评估结果。"""
    dimensions = []
    weighted = 0.0
    for d in config.DIMENSIONS:
        s, comment, evidence = scores[d["key"]]
        dimensions.append(DimensionScore(
            key=d["key"], name=d["name"], weight=d["weight"],
            score=s, comment=comment, evidence=evidence,
        ))
        weighted += s * d["weight"]

    total = round(_clamp(weighted * 10, 0, 100), 1)
    grade, overall = _grade_of(total)

    # 优势维度 / 待改进维度（按得分排序）
    ranked = sorted(dimensions, key=lambda x: x.score, reverse=True)
    strengths = [f"{d.name}（{d.score:g}分）" for d in ranked[:2] if d.score >= 7]
    weaknesses = [f"{d.name}（{d.score:g}分）" for d in ranked[-2:] if d.score < 8]

    # 改进建议：取得分最低的 3 个维度的评语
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
        engine=engine,
        llm_raw_response=llm_raw,
    )


def evaluate_heuristic(doc: DocumentInfo) -> EvaluationResult:
    """使用内置启发式引擎评估。"""
    features = analyze(doc)
    scores = {key: scorer(features) for key, scorer in SCORERS.items()}
    return assemble(doc, scores, engine="heuristic")


# ---------------------------------------------------------------------------
# 大模型评估（可选）
# ---------------------------------------------------------------------------

def build_llm_prompt(doc: DocumentInfo) -> Tuple[str, str]:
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
        f"【文档内容】\n{doc.text[:30000]}\n"
    )
    return system_prompt, user_prompt


def call_llm(doc: DocumentInfo, llm_config: Dict[str, Any]) -> EvaluationResult:
    """调用 OpenAI 兼容接口进行评估；任何异常都回退到启发式引擎。"""
    system_prompt, user_prompt = build_llm_prompt(doc)
    payload = {
        "model": llm_config.get("model", "gpt-4o-mini"),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": llm_config.get("temperature", 0.2),
        "response_format": {"type": "json_object"},
    }
    url = llm_config.get("api_base", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {llm_config.get('api_key', '')}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=llm_config.get("timeout", 60)) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        content = result["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        raw_scores = {item["key"]: item for item in parsed["dimensions"]}

        scores = {}
        for d in config.DIMENSIONS:
            item = raw_scores.get(d["key"], {})
            score = _clamp(float(item.get("score", 6)))
            comment = str(item.get("comment", "")).strip() or f"{d['name']}表现一般，建议进一步完善。"
            scores[d["key"]] = (round(score, 1), comment, {"评分来源": "大模型评估"})
        return assemble(doc, scores, engine="llm", llm_raw=content)
    except Exception as exc:  # 网络/格式/配额等任何问题都安全回退
        result = evaluate_heuristic(doc)
        result.overall_comment += f"（大模型调用失败，已回退至内置引擎：{exc}）"
        result.engine = "heuristic(fallback)"
        return result


def evaluate(doc: DocumentInfo, llm_config: Dict[str, Any] = None) -> EvaluationResult:
    """统一评估入口。"""
    if llm_config and llm_config.get("enabled") and llm_config.get("api_key"):
        return call_llm(doc, llm_config)
    return evaluate_heuristic(doc)
