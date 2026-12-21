# -*- coding: utf-8 -*-
"""
analyzer.py
文本特征分析模块。

从文档文本中提取可用于评分的客观指标（不直接打分），
供 evaluator.py 使用。所有指标均为启发式代理指标，适合课堂演示；
若需更准确的事实性判断，可切换为大模型评估引擎。

注意：本模块只做统计与特征提取，不做主观价值判断。
"""

import re
from typing import Dict, Any, List

from .models import DocumentInfo

# ---------------------------------------------------------------------------
# 各类模式定义
# ---------------------------------------------------------------------------

# 句子切分：中文句号/问号/感叹号/英文句点（后跟空格或结尾）
SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?])|(?<=\.)\s+")

# 标题模式：Markdown #、中文数字章节、阿拉伯数字章节、一、二、等
HEADING_PATTERNS = [
    re.compile(r"^\s*#{1,6}\s+\S"),                 # # 标题
    re.compile(r"^\s*第[一二三四五六七八九十百\d]+[章节部分篇]\s*\S"),  # 第一章 ...
    re.compile(r"^\s*[一二三四五六七八九十]+[、.．]\s*\S"),             # 一、标题
    re.compile(r"^\s*\d{1,2}(\.\d{1,2}){0,3}[、.．\s]\s*\S"),          # 1. / 1.1 标题
    re.compile(r"^\s*[（(][一二三四五六七八九十\d]+[）)]\s*\S"),        # （一）标题
]

# 列表模式：- / • / * / 数字. / Ø 等
LIST_PATTERNS = [
    re.compile(r"^\s*[-•*·]\s+\S"),
    re.compile(r"^\s*\d{1,2}[.．、)]\s+\S"),
    re.compile(r"^\s*[Ø○●▪]\s*\S"),
    re.compile(r"^\s*[a-zA-Z][.．)]\s+\S"),
]

# 过渡词（体现逻辑衔接）
TRANSITION_WORDS = [
    "因此", "所以", "然而", "但是", "不过", "此外", "另外", "同时", "其次", "再次",
    "首先", "最后", "总之", "综上", "由此可见", "换言之", "例如", "比如", "一方面",
    "另一方面", "相比之下", "与此同时", "于是", "从而", "进而", "值得注意的是",
    "however", "therefore", "thus", "moreover", "furthermore", "in addition",
    "meanwhile", "consequently", "for example", "in conclusion", "overall",
]

# 引言/总结标志词
INTRO_WORDS = ["引言", "概述", "背景", "前言", "随着", "目前", "近年来", "本文", "本研究", "introduction", "background"]
CONCLUSION_WORDS = ["总结", "结论", "综上", "结语", "展望", "总之", "最后", "综上所述", "conclusion", "summary", "in summary"]

# 深度思考关键词（分析、因果、对比、升华）
INSIGHT_WORDS = [
    "分析", "原因", "影响", "导致", "表明", "说明", "反映", "体现", "对比", "比较",
    "归结", "本质", "关键在于", "根本原因", "由此可见", "意义", "价值", "启示",
    "趋势", "机制", "逻辑", "进而", "推导", "论证", "探讨", "揭示", "取决于",
]

# 严谨性/限定词（不过度绝对化）
HEDGE_WORDS = [
    "可能", "一般", "通常", "往往", "相对", "较为", "一定程度", "在一定程度上",
    "大概率", "倾向于", "表明", "显示", "推测", "估计", "大约", "约", "左右",
    "may", "might", "generally", "usually", "likely", "approximately", "suggest",
]

# 引用/参考标志
CITATION_PATTERNS = [
    re.compile(r"\[\d{1,3}\]"),                    # [1]
    re.compile(r"（[^）]{1,20}，\s*\d{4}）"),       # （作者，2024）
    re.compile(r"\([^)]{1,20},\s*\d{4}\)"),        # (Author, 2024)
    re.compile(r"参考文献|参考资料|references|bibliography", re.I),
    re.compile(r"https?://\S+"),                   # URL
]

# 杂乱/异常字符（控制字符、替换符等）
MESSY_RE = re.compile(r"[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f]")

# 中文字符
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _count_pattern(lines: List[str], patterns) -> int:
    return sum(1 for line in lines if any(p.match(line) for p in patterns))


def _count_words(text: str, words: List[str]) -> int:
    """统计关键词出现次数（不区分大小写）。"""
    lower = text.lower()
    return sum(lower.count(w.lower()) for w in words)


def _type_token_ratio(text: str, window: int = 120) -> float:
    """计算分窗平均 type-token ratio（用字符作为 token，适合中文）。"""
    clean = re.sub(r"\s", "", text)
    if len(clean) < window:
        return len(set(clean)) / max(len(clean), 1)
    ratios = []
    for i in range(0, len(clean), window):
        seg = clean[i:i + window]
        if len(seg) < 10:
            continue
        ratios.append(len(set(seg)) / len(seg))
    return sum(ratios) / len(ratios) if ratios else 0.0


def _repeated_phrase_ratio(text: str, n: int = 8) -> float:
    """检测重复 n-gram 比例（近似衡量啰嗦/模板化）。"""
    clean = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text)
    if len(clean) < n * 2:
        return 0.0
    grams = [clean[i:i + n] for i in range(len(clean) - n + 1)]
    total = len(grams)
    repeat = total - len(set(grams))
    return repeat / total if total else 0.0


def analyze(doc: DocumentInfo) -> Dict[str, Any]:
    """提取文档特征指标。"""
    text = doc.text
    lines = [ln for ln in text.split("\n") if ln.strip()]

    # 句子统计
    sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(text) if s and s.strip()]
    sentence_count = len(sentences) or 1
    sent_lengths = [len(re.sub(r"\s", "", s)) for s in sentences]
    avg_sent_len = sum(sent_lengths) / len(sent_lengths)
    if len(sent_lengths) > 1:
        mean = avg_sent_len
        variance = sum((x - mean) ** 2 for x in sent_lengths) / len(sent_lengths)
        sent_len_std = variance ** 0.5
    else:
        sent_len_std = 0.0

    long_ratio = sum(1 for x in sent_lengths if x > 60) / len(sent_lengths)
    short_ratio = sum(1 for x in sent_lengths if x < 10) / len(sent_lengths)

    # 结构特征
    heading_count = _count_pattern(lines, HEADING_PATTERNS)
    list_count = _count_pattern(lines, LIST_PATTERNS)
    transition_count = _count_words(text, TRANSITION_WORDS)
    intro_hits = _count_words(text, INTRO_WORDS)
    conclusion_hits = _count_words(text, CONCLUSION_WORDS)

    # 内容特征
    numbers = re.findall(r"\d+(?:\.\d+)?%?", text)
    number_count = len(numbers)
    citation_count = sum(len(p.findall(text)) for p in CITATION_PATTERNS)

    # 语言特征
    ttr = _type_token_ratio(text)
    repeated_ratio = _repeated_phrase_ratio(text)
    punctuation_types = len(set(re.findall(r"[，。！？；：、,.!?;:（）()“”\"'《》【】—…]", text)))
    cjk_count = len(CJK_RE.findall(text))

    # 深度特征
    insight_count = _count_words(text, INSIGHT_WORDS)
    hedge_count = _count_words(text, HEDGE_WORDS)

    # 格式特征
    messy_count = len(MESSY_RE.findall(text))
    blank_lines = sum(1 for ln in text.split("\n") if not ln.strip())

    return {
        "sentence_count": sentence_count,
        "avg_sentence_len": round(avg_sent_len, 2),
        "sentence_len_std": round(sent_len_std, 2),
        "long_sentence_ratio": round(long_ratio, 3),
        "short_sentence_ratio": round(short_ratio, 3),
        "heading_count": heading_count,
        "list_count": list_count,
        "transition_count": transition_count,
        "intro_hits": intro_hits,
        "conclusion_hits": conclusion_hits,
        "number_count": number_count,
        "citation_count": citation_count,
        "vocab_diversity": round(ttr, 3),
        "repeated_phrase_ratio": round(repeated_ratio, 3),
        "punctuation_types": punctuation_types,
        "cjk_count": cjk_count,
        "insight_count": insight_count,
        "hedge_count": hedge_count,
        "messy_count": messy_count,
        "blank_lines": blank_lines,
        "nonspace_count": doc.nonspace_count,
        "paragraph_count": doc.paragraph_count,
        "line_count": doc.line_count,
    }
