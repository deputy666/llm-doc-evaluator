# -*- coding: utf-8 -*-
"""core/uploads.py
上传文件校验：仅校验 TXT/DOCX/PDF 格式与大小限制，直接在原路径读取，不复制落盘。
"""

from __future__ import annotations

import os

from . import config


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def validate_upload_file(path: str) -> tuple[str, int]:
    """校验用户选择的文件并返回 (扩展名大写, 字节大小)。

    - 仅允许 txt / docx / pdf，超出 config.MAX_CONTENT_LENGTH 拒绝；
    - 不复制、不修改源文件，评估时直接读取原路径。
    """
    if not path or not os.path.isfile(path):
        raise ValueError("所选文件不存在或无法读取。")
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext not in config.ALLOWED_EXTENSIONS:
        raise ValueError("仅支持 .txt / .docx / .pdf 格式文件。")
    size = os.path.getsize(path)
    if size > config.MAX_CONTENT_LENGTH:
        raise ValueError(f"文件超过 {format_size(config.MAX_CONTENT_LENGTH)} 限制。")
    return ext.upper() or "文件", size
