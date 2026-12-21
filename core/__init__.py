# -*- coding: utf-8 -*-
"""core 包：文档解析、仅大模型评估引擎与报告生成。"""

from .models import DocumentInfo, DimensionScore, EvaluationResult
from .document_parser import parse_upload, parse_text_input, build_document
from .evaluator import (
    LLMEvaluationError,
    build_llm_prompt,
    call_llm,
    evaluate,
    result_from_llm_response,
)

__all__ = [
    "DocumentInfo", "DimensionScore", "EvaluationResult",
    "parse_upload", "parse_text_input", "build_document",
    "LLMEvaluationError", "evaluate", "call_llm",
    "build_llm_prompt", "result_from_llm_response",
]
