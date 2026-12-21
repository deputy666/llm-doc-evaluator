# -*- coding: utf-8 -*-
"""
document_parser.py
文档解析模块：支持 .txt / .docx / .pdf 以及直接输入的文本。

设计要点：
    - 统一输出 DocumentInfo 结构，供后续分析使用。
    - 解析失败时抛出 ValueError，由上层路由捕获并返回友好提示。
    - 对常见编码做兼容处理（UTF-8 / UTF-8 BOM / GBK）。
"""

import io
import re
from typing import Tuple

from .models import DocumentInfo


def _decode_txt(raw: bytes) -> str:
    """按常见编码依次尝试解码 txt 文件。"""
    encodings = ("utf-8-sig", "utf-8", "gbk", "gb18030")
    last_error = None
    for enc in encodings:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError as exc:
            last_error = exc
    raise ValueError("无法识别文本编码，请保存为 UTF-8 或 GBK 格式。") from last_error


def _parse_docx(raw: bytes) -> str:
    """使用 python-docx 解析 docx，提取段落与表格文本。"""
    try:
        from docx import Document
    except ImportError as exc:
        raise ValueError("缺少 python-docx 依赖，无法解析 docx 文件。") from exc

    try:
        document = Document(io.BytesIO(raw))
    except Exception as exc:
        raise ValueError(f"docx 文件解析失败：{exc}") from exc

    parts = []
    for para in document.paragraphs:
        if para.text and para.text.strip():
            parts.append(para.text.strip())

    # 表格内容也纳入评估范围
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append("\t".join(cells))

    # 用空行分隔段落，保证后续段落统计准确
    text = "\n\n".join(parts)
    if not text.strip():
        raise ValueError("docx 文件中未提取到可评估的文本内容。")
    return text


def _parse_pdf(raw: bytes) -> str:
    """使用 pypdf 解析 pdf，提取各页文本。"""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError("缺少 pypdf 依赖，无法解析 pdf 文件。") from exc

    try:
        reader = PdfReader(io.BytesIO(raw))
        parts = []
        for page in reader.pages:
            content = page.extract_text() or ""
            if content.strip():
                parts.append(content.strip())
    except Exception as exc:
        raise ValueError(f"pdf 文件解析失败：{exc}") from exc

    # 用空行分隔页面，保证段落统计准确
    text = "\n\n".join(parts)
    if not text.strip():
        raise ValueError("pdf 文件中未提取到文本（可能是扫描件图片，需先做 OCR）。")
    return text


def _normalize(text: str) -> str:
    """统一换行符、去除多余空白行，保留段落结构。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", "")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    # 折叠连续空行（最多保留一个空行，用于段落分隔）
    result, blank = [], False
    for line in lines:
        if line:
            result.append(line)
            blank = False
        elif not blank:
            result.append("")
            blank = True
    return "\n".join(result).strip()


def build_document(text: str, filename: str, source_type: str,
                   parse_message: str = "") -> DocumentInfo:
    """根据纯文本构建 DocumentInfo，统计基础指标。"""
    text = _normalize(text)
    if not text:
        raise ValueError("文档内容为空，无法进行评估。")

    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    return DocumentInfo(
        filename=filename,
        source_type=source_type,
        text=text,
        char_count=len(text),
        nonspace_count=len(re.sub(r"\s", "", text)),
        paragraph_count=len(paragraphs),
        line_count=len(text.split("\n")),
        parse_message=parse_message,
    )


def parse_upload(filename: str, raw: bytes) -> DocumentInfo:
    """根据文件扩展名解析上传文件。"""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext == "txt":
        text = _decode_txt(raw)
        return build_document(text, filename, "txt", "TXT 文件解析完成")
    if ext == "docx":
        text = _parse_docx(raw)
        return build_document(text, filename, "docx", "DOCX 文件解析完成")
    if ext == "pdf":
        text = _parse_pdf(raw)
        return build_document(text, filename, "pdf", "PDF 文件解析完成")
    raise ValueError(f"不支持的文件格式：.{ext}，仅支持 txt / docx / pdf。")


def parse_text_input(text: str) -> DocumentInfo:
    """解析用户直接输入的文本。"""
    return build_document(text, "直接输入文本", "text", "直接输入文本")
