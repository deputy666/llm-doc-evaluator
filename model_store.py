# -*- coding: utf-8 -*-
"""
model_store.py
本地模型 API 配置存储（仅保存在本机）。

安全设计：
    - 配置文件默认写入 %APPDATA%\\DocEvaluator\\config.json，
      可用环境变量 DOC_EVAL_CONFIG_DIR 或显式 path 覆盖（测试用）；
    - API Key 使用 Windows DPAPI（CryptProtectData，绑定当前 Windows 用户）
      加密后以 Base64 写入，配置文件中不出现明文 Key；
    - 配置文件不联网上传、不写日志；读取时只在内存中解密；
    - 写入采用临时文件 + 原子替换，避免半写入损坏。
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple


class ModelConfigError(Exception):
    """本地模型配置存储异常。"""


_ENTROPY = b"DocEvaluator.ModelStore.v1"


def default_config_path() -> str:
    override = os.environ.get("DOC_EVAL_CONFIG_DIR", "").strip()
    if override:
        base_dir = override
    else:
        appdata = os.environ.get("APPDATA", "").strip()
        base_dir = os.path.join(appdata, "DocEvaluator") if appdata else os.path.join(
            os.path.expanduser("~"), ".doc_evaluator"
        )
    return os.path.join(base_dir, "config.json")


if sys.platform == "win32":
    from ctypes import wintypes

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _make_blob(data: bytes) -> Tuple[_DATA_BLOB, ctypes.Array]:
        buffer = ctypes.create_string_buffer(data, len(data))
        return _DATA_BLOB(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer

    def _blob_bytes(blob: "_DATA_BLOB") -> bytes:
        return ctypes.string_at(blob.pbData, blob.cbData)

    def _protect(plain: bytes) -> bytes:
        in_blob, _keep = _make_blob(plain)
        entropy, _entropy_keep = _make_blob(_ENTROPY)
        out_blob = _DATA_BLOB()
        ok = _crypt32.CryptProtectData(
            ctypes.byref(in_blob), "DocEvaluator API Key", ctypes.byref(entropy),
            None, None, 0x01, ctypes.byref(out_blob),
        )
        if not ok:
            raise ModelConfigError(f"API Key 本地加密失败（错误码 {ctypes.get_last_error()}）")
        try:
            return _blob_bytes(out_blob)
        finally:
            _kernel32.LocalFree(out_blob.pbData)

    def _unprotect(cipher: bytes) -> bytes:
        in_blob, _keep = _make_blob(cipher)
        entropy, _entropy_keep = _make_blob(_ENTROPY)
        out_blob = _DATA_BLOB()
        ok = _crypt32.CryptUnprotectData(
            ctypes.byref(in_blob), None, ctypes.byref(entropy),
            None, None, 0x01, ctypes.byref(out_blob),
        )
        if not ok:
            raise ModelConfigError(f"API Key 本地解密失败（错误码 {ctypes.get_last_error()}）")
        try:
            return _blob_bytes(out_blob)
        finally:
            _kernel32.LocalFree(out_blob.pbData)

else:  # pragma: no cover - 目标平台为 Windows
    def _protect(plain: bytes) -> bytes:
        raise ModelConfigError("当前系统不支持 Windows DPAPI 本地加密，无法保存 API Key")

    def _unprotect(cipher: bytes) -> bytes:
        raise ModelConfigError("当前系统不支持 Windows DPAPI 本地解密")


def protect_secret(secret: str) -> str:
    """把明文 API Key 用 DPAPI 加密并返回 Base64 文本。"""
    if not isinstance(secret, str) or not secret:
        raise ModelConfigError("API Key 不能为空")
    return base64.b64encode(_protect(secret.encode("utf-8"))).decode("ascii")


def unprotect_secret(token: str) -> str:
    """把 Base64 密文解密为明文 API Key（仅在内存中使用）。"""
    if not isinstance(token, str) or not token:
        raise ModelConfigError("加密 API Key 为空")
    try:
        raw = base64.b64decode(token.encode("ascii"), validate=True)
    except Exception as exc:
        raise ModelConfigError("加密 API Key 格式损坏") from exc
    try:
        return _unprotect(raw).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ModelConfigError("解密后的 API Key 编码异常") from exc


class ModelStore:
    """本地模型配置读写器：entries 列表（id/model/api_base/api_key）+ selected_id。"""

    VERSION = 1

    def __init__(self, path: Optional[str] = None):
        self.path = path or default_config_path()

    def load(self) -> Tuple[List[Dict[str, str]], Optional[str]]:
        """读取本地配置；文件缺失或损坏返回空配置；无法解密的条目跳过。"""
        if not os.path.isfile(self.path):
            return [], None
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return [], None
        if not isinstance(data, dict):
            return [], None
        entries: List[Dict[str, str]] = []
        seen_ids = set()
        for raw in data.get("entries", []):
            if not isinstance(raw, dict):
                continue
            entry_id = str(raw.get("id") or "")
            model = str(raw.get("model") or "").strip()
            api_base = str(raw.get("api_base") or "").strip()
            token = str(raw.get("api_key_enc") or "")
            if not entry_id or entry_id in seen_ids or not model or not api_base or not token:
                continue
            try:
                api_key = unprotect_secret(token)
            except ModelConfigError:
                continue
            seen_ids.add(entry_id)
            entries.append({
                "id": entry_id,
                "model": model,
                "api_base": api_base,
                "api_key": api_key,
            })
        selected = data.get("selected_id")
        selected = str(selected) if selected is not None else None
        if selected and selected not in seen_ids:
            selected = entries[0]["id"] if entries else None
        return entries, selected

    def save(self, entries: List[Dict[str, str]], selected_id: Optional[str]) -> None:
        """加密 API Key 并原子写入本地配置文件。"""
        payload_entries = []
        for entry in entries:
            payload_entries.append({
                "id": entry["id"],
                "model": entry["model"],
                "api_base": entry["api_base"],
                "api_key_enc": protect_secret(entry["api_key"]),
            })
        directory = os.path.dirname(os.path.abspath(self.path))
        try:
            os.makedirs(directory, exist_ok=True)
        except OSError as exc:
            raise ModelConfigError(f"无法创建本地配置目录：{exc}") from exc
        tmp_path = None
        try:
            fd, tmp_path = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=directory)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "version": self.VERSION,
                        "selected_id": selected_id,
                        "entries": payload_entries,
                    },
                    handle,
                    ensure_ascii=False,
                    indent=2,
                )
                handle.write("\n")
            os.replace(tmp_path, self.path)
        except OSError as exc:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise ModelConfigError(f"写入本地配置失败：{exc}") from exc
