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
import unicodedata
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


def _extract_pdf_pages(raw: bytes) -> Tuple[list, bool]:
    """逐页提取 PDF 文本；大文件触发 pypdf 安全预算时放宽限额重试一次。"""
    from pypdf import PdfReader

    def extract(reader: PdfReader) -> list:
        parts = []
        for page in reader.pages:
            content = page.extract_text() or ""
            if content.strip():
                parts.append(content.strip())
        return parts

    try:
        return extract(PdfReader(io.BytesIO(raw))), False
    except Exception as exc:
        # pypdf 7.x 默认限制单内容流解析 token 数，部分大体积但正常的 PDF 会误触发；
        # 对本地可信文档放宽预算重试一次，仍失败再向上报错。
        if "maximum number of tokens" not in str(exc).lower():
            raise
        try:
            from pypdf._configuration import apply_configuration
        except Exception:
            raise exc
        with apply_configuration(stream_parsing_work_maximum_count=50_000_000):
            return extract(PdfReader(io.BytesIO(raw))), True


# 句末标点（允许跟引号/括号）与常见章节/图表标题起始
_PDF_SENTENCE_END_RE = re.compile(r"[.!?。！？…][\"'”’)\]]*$")
_PDF_HEADING_RE = re.compile(
    r"^(?:[0-9０-９]+(?:\.[0-9０-９]+)*[\s　]+|"
    r"第[一二三四五六七八九十0-9０-９]+[章节部分]|"
    r"图\s*[0-9０-９]|表\s*[0-9０-９]|"
    r"Fig(?:ure)?\.?\s*[0-9０-９]|Table\s*[0-9０-９]|"
    r"References?$|Abstract$|Keywords?\s*[:：])"
)


def _reflow_pdf_text(text: str) -> str:
    """整理 PDF 提取文本，减轻断行/断词对评分的影响。

    - 去掉软连字符，合并英文行末连字符断词（espe-\\ncialy -> especially）；
    - 合并被版面宽度拆开的句子行；遇到句末标点、标题或明显新段落时换行；
    - 中文与中文拼接时不加空格，英文单词之间补一个空格。
    """
    text = text.replace("\u00ad", "")
    out: list[str] = []
    buf = ""
    last_line = ""

    def flush() -> None:
        nonlocal buf
        if buf.strip():
            out.append(buf.strip())
        buf = ""

    for raw_line in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", raw_line).strip()
        if not line:
            flush()
            out.append("")
            last_line = ""
            continue
        if not buf:
            buf = line
            last_line = line
            continue
        # 英文单词被行末连字符拆开：去掉连字符直接拼接
        if re.search(r"[A-Za-z]-$", buf) and re.match(r"[a-z]", line):
            buf = buf[:-1] + line
            last_line = line
            continue
        prev_ends_sentence = bool(_PDF_SENTENCE_END_RE.search(buf))
        prev_heading = bool(_PDF_HEADING_RE.match(buf)) and len(buf) <= 60
        next_heading = bool(_PDF_HEADING_RE.match(line)) and len(line) <= 60
        # 英文短行（标题/作者行）之后若下一行以大写字母开头，通常另起一段
        short_break = (
            len(last_line) < 50
            and bool(re.search(r"[A-Za-z]", last_line))
            and line[:1].isupper()
        )
        if buf and buf[-1].isdigit() and line[:1].isupper():
            short_break = True
        # 中文作者行（含全角空格分隔的姓名）通常另起一段
        if "\u3000" in line and len(line) < 80:
            short_break = True
        break_here = prev_ends_sentence or prev_heading or next_heading or short_break
        if buf.endswith((",", "，", "、", ";", "；", ":")):
            break_here = False
        if break_here:
            flush()
            buf = line
            last_line = line
            continue
        if re.search(r"[\u4e00-\u9fff]$", buf) and re.match(r"[\u4e00-\u9fff（(]", line):
            buf += line
        else:
            buf += " " + line
        last_line = line
    flush()
    return "\n".join(out)


def _parse_pdf(raw: bytes) -> str:
    """使用 pypdf 解析 pdf，提取各页文本并做断行整理。"""
    try:
        from pypdf import PdfReader  # noqa: F401
    except ImportError as exc:
        raise ValueError("缺少 pypdf 依赖，无法解析 pdf 文件。") from exc

    try:
        parts, _ = _extract_pdf_pages(raw)
    except Exception as exc:
        raise ValueError(f"pdf 文件解析失败：{exc}") from exc

    text = "\n\n".join(parts)
    if not text.strip():
        raise ValueError("pdf 文件中未提取到文本（可能是扫描件图片，需先做 OCR）。")
    return _reflow_pdf_text(text)


def _normalize(text: str) -> str:
    """统一换行符、去除多余空白行，保留段落结构。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", "").replace("\u00ad", "")
    # 去掉 PDF 字体映射产生的私有区字符（无实际语义，只会干扰阅读与评分）
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Co")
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
