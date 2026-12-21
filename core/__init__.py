# -*- coding: utf-8 -*-
"""core 包：文档解析、特征分析、评估引擎与报告生成。"""

from .models import DocumentInfo, DimensionScore, EvaluationResult
from .document_parser import parse_upload, parse_text_input, build_document
from .evaluator import evaluate, evaluate_heuristic, build_llm_prompt

__all__ = [
    "DocumentInfo", "DimensionScore", "EvaluationResult",
    "parse_upload", "parse_text_input", "build_document",
    "evaluate", "evaluate_heuristic", "build_llm_prompt",
]
