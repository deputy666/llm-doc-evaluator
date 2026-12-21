# -*- coding: utf-8 -*-
"""
models.py
系统核心数据结构定义（使用 dataclass，便于序列化与类型检查）。
"""

from dataclasses import dataclass, field, asdict
from typing import Dict, List, Any


@dataclass
class DocumentInfo:
    """解析后的文档信息。"""

    filename: str            # 原始文件名（直接输入时为 "直接输入文本"）
    source_type: str         # 来源类型：txt / docx / pdf / text
    text: str                # 提取出的纯文本
    char_count: int = 0      # 总字符数（含空白）
    nonspace_count: int = 0  # 非空白字符数
    paragraph_count: int = 0 # 段落数
    line_count: int = 0      # 行数
    parse_message: str = ""  # 解析过程提示信息

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        # 文本内容不写入报告数据，避免报告过大
        data.pop("text", None)
        return data


@dataclass
class DimensionScore:
    """单个维度的评分结果。"""

    key: str                 # 维度标识
    name: str                # 维度名称
    weight: float            # 权重
    score: float             # 得分（0~10）
    comment: str             # 评语
    evidence: Dict[str, Any] = field(default_factory=dict)  # 评分依据（指标）

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EvaluationResult:
    """完整评估结果。"""

    document: DocumentInfo
    dimensions: List[DimensionScore]
    total_score: float                       # 加权总分（0~100）
    grade: str                               # 等级：优秀/良好/中等/及格/待改进
    overall_comment: str                     # 总体评语
    strengths: List[str] = field(default_factory=list)   # 优势维度
    weaknesses: List[str] = field(default_factory=list)  # 待改进维度
    suggestions: List[str] = field(default_factory=list) # 改进建议
    engine: str = "llm"                      # 评估引擎：仅大模型 llm
    llm_raw_response: str = ""               # 大模型原始返回（便于审计）
    # 长文覆盖与提示词缓存信息（用于界面提示与评估透明度）
    chunk_count: int = 1                     # 实际评估的分段数（短文档为 1）
    covered_chars: int = 0                   # 送入模型评估的字符数
    truncated: bool = False                  # 是否因超限未完整评估
    coverage_note: str = ""                  # 分段/截断提示（界面展示）
    cache_hit_tokens: int = 0                # 提示词缓存命中 token 数
    cache_miss_tokens: int = 0               # 提示词缓存未命中 token 数

    def to_dict(self) -> Dict[str, Any]:
        return {
            "document": self.document.to_dict(),
            "dimensions": [d.to_dict() for d in self.dimensions],
            "total_score": round(self.total_score, 1),
            "grade": self.grade,
            "overall_comment": self.overall_comment,
            "strengths": self.strengths,
            "weaknesses": self.weaknesses,
            "suggestions": self.suggestions,
            "engine": self.engine,
            "chunk_count": self.chunk_count,
            "covered_chars": self.covered_chars,
            "truncated": self.truncated,
            "coverage_note": self.coverage_note,
            "cache_hit_tokens": self.cache_hit_tokens,
            "cache_miss_tokens": self.cache_miss_tokens,
        }
