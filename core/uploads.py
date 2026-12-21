# -*- coding: utf-8 -*-
"""core/uploads.py
上传文件落盘功能：校验 TXT/DOCX/PDF 与大小限制，复制保存到 uploads/ 目录。
"""

from __future__ import annotations

import os
import shutil

from . import config


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def save_upload_file(src_path: str, dest_dir: str | None = None) -> str:
    """把用户选择的文件复制到 uploads 目录，返回保存后的路径。

    - 仅允许 txt / docx / pdf，超出 config.MAX_CONTENT_LENGTH 拒绝；
    - 同名文件自动追加序号，避免覆盖历史文件；
    - 上传目录由 dest_dir 指定（默认 config.UPLOAD_FOLDER）。
    """
    if not src_path or not os.path.isfile(src_path):
        raise ValueError("所选文件不存在或无法读取。")
    filename = os.path.basename(src_path)
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if ext not in config.ALLOWED_EXTENSIONS:
        raise ValueError("仅支持 .txt / .docx / .pdf 格式文件。")
    if os.path.getsize(src_path) > config.MAX_CONTENT_LENGTH:
        raise ValueError(f"文件超过 {format_size(config.MAX_CONTENT_LENGTH)} 限制。")

    target_dir = dest_dir or config.UPLOAD_FOLDER
    os.makedirs(target_dir, exist_ok=True)
    stem = os.path.splitext(filename)[0]
    dest = os.path.join(target_dir, filename)
    index = 1
    while os.path.exists(dest):
        dest = os.path.join(target_dir, f"{stem}_{index}{os.path.splitext(filename)[1]}")
        index += 1
    shutil.copy2(src_path, dest)
    return dest
