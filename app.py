# -*- coding: utf-8 -*-
"""
app.py
大模型生成文档评估系统 —— Flask Web 应用入口。

启动方式：
    python app.py
然后浏览器访问 http://127.0.0.1:5000

主要功能：
    /              首页：文件上传 / 直接输入文本 / 可选大模型配置
    /evaluate      提交评估请求，返回评估报告页
    /report/<id>   查看历史评估报告（本次运行期间）
    /export/<id>   导出可离线打开的 HTML 评估报告
    /api/evaluate  JSON API（便于集成与自动化测试）
"""

import os
import sys
import uuid
import json
import io
from flask import (
    Flask, render_template, request, redirect, url_for,
    jsonify, flash, send_file, abort,
)

import config
from core import parse_upload, parse_text_input, evaluate, EvaluationResult


# ---------------------------------------------------------------------------
# 路径解析：兼容「源码运行」与「PyInstaller 打包后运行」两种模式
# ---------------------------------------------------------------------------
def resource_base() -> str:
    """返回资源根目录。

    开发模式：返回源码所在目录；
    打包模式：返回 PyInstaller 解压后的临时目录（sys._MEIPASS），
             模板与静态资源都从该目录读取。
    """
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


BASE_PATH = resource_base()


def writable_upload_dir() -> str:
    """返回可写的上传目录。

    打包后 _MEIPASS 是临时只读目录，不适合写入；
    因此改用 exe 所在目录下的 _uploads 子目录。
    """
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "_uploads")
    return config.UPLOAD_FOLDER


# ---------------------------------------------------------------------------
# Flask 应用初始化
# ---------------------------------------------------------------------------
app = Flask(
    __name__,
    template_folder=os.path.join(BASE_PATH, "templates"),
    static_folder=os.path.join(BASE_PATH, "static"),
)
app.secret_key = os.environ.get("SECRET_KEY", "doc-evaluator-secret-key-2026")
app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
UPLOAD_DIR = writable_upload_dir()
app.config["UPLOAD_FOLDER"] = UPLOAD_DIR
os.makedirs(UPLOAD_DIR, exist_ok=True)

# 本次运行期间的评估报告缓存（内存存储，重启后清空）
RESULT_STORE: dict[str, EvaluationResult] = {}


def _allowed(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in config.ALLOWED_EXTENSIONS


def _llm_config_from_form() -> dict:
    """从表单读取大模型配置；未勾选启用时返回空配置。"""
    enabled = request.form.get("llm_enabled") == "on"
    return {
        "enabled": enabled,
        "api_base": request.form.get("api_base") or config.LLM_CONFIG["api_base"],
        "api_key": request.form.get("api_key") or config.LLM_CONFIG["api_key"],
        "model": request.form.get("model") or config.LLM_CONFIG["model"],
        "timeout": config.LLM_CONFIG["timeout"],
        "temperature": config.LLM_CONFIG["temperature"],
    }


def _get_document():
    """从请求中解析文档，返回 (DocumentInfo, error_message)。"""
    input_mode = request.form.get("input_mode", "upload")

    if input_mode == "text":
        text = request.form.get("text_content", "")
        if len(text) > config.MAX_TEXT_LENGTH:
            return None, f"输入文本过长，请控制在 {config.MAX_TEXT_LENGTH} 字符以内。"
        try:
            return parse_text_input(text), None
        except ValueError as exc:
            return None, str(exc)

    # 上传文件模式
    file = request.files.get("file")
    if not file or not file.filename:
        return None, "请选择要评估的文件。"
    if not _allowed(file.filename):
        return None, "仅支持 .txt / .docx / .pdf 格式文件。"
    try:
        raw = file.read()
        return parse_upload(file.filename, raw), None
    except ValueError as exc:
        return None, str(exc)
    except Exception as exc:
        return None, f"文件读取失败：{exc}"


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html", dimensions=config.DIMENSIONS)


@app.route("/evaluate", methods=["POST"])
def evaluate_route():
    doc, error = _get_document()
    if error:
        flash(error, "error")
        return redirect(url_for("index"))

    try:
        llm_cfg = _llm_config_from_form()
        result = evaluate(doc, llm_cfg)
    except Exception as exc:
        flash(f"评估过程出错：{exc}", "error")
        return redirect(url_for("index"))

    report_id = uuid.uuid4().hex[:12]
    RESULT_STORE[report_id] = result
    return redirect(url_for("report", report_id=report_id))


@app.route("/report/<report_id>")
def report(report_id):
    result = RESULT_STORE.get(report_id)
    if not result:
        abort(404)
    from core.report import _radar_svg
    return render_template(
        "report.html",
        result=result,
        report_id=report_id,
        dimensions=config.DIMENSIONS,
        radar_svg=_radar_svg(result.dimensions),
    )


@app.route("/export/<report_id>")
def export_report(report_id):
    """导出独立 HTML 报告（内联 CSS，无外部依赖，可直接用浏览器打开/打印为 PDF）。"""
    result = RESULT_STORE.get(report_id)
    if not result:
        abort(404)
    from core.report import render_standalone_html
    html = render_standalone_html(result)  # noqa: F841 - 保留显式导入便于阅读
    buf = io.BytesIO(html.encode("utf-8"))
    filename = f"评估报告_{result.document.filename.rsplit('.', 1)[0]}_{report_id}.html"
    return send_file(
        buf, mimetype="text/html",
        as_attachment=True, download_name=filename,
    )


@app.route("/api/evaluate", methods=["POST"])
def api_evaluate():
    """JSON API：接受 base64 文件或纯文本，返回结构化评估结果。"""
    import base64
    data = request.get_json(silent=True) or {}

    try:
        if data.get("text"):
            doc = parse_text_input(data["text"])
        elif data.get("filename") and data.get("content_base64"):
            raw = base64.b64decode(data["content_base64"])
            doc = parse_upload(data["filename"], raw)
        else:
            return jsonify({"ok": False, "error": "需要提供 text 或 filename + content_base64"}), 400

        llm_cfg = {
            "enabled": bool(data.get("llm_enabled")),
            "api_base": data.get("api_base") or config.LLM_CONFIG["api_base"],
            "api_key": data.get("api_key") or config.LLM_CONFIG["api_key"],
            "model": data.get("model") or config.LLM_CONFIG["model"],
            "timeout": config.LLM_CONFIG["timeout"],
            "temperature": config.LLM_CONFIG["temperature"],
        }
        result = evaluate(doc, llm_cfg)
        return jsonify({"ok": True, "data": result.to_dict()})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/health")
def health():
    return jsonify({"status": "ok", "engine": "heuristic+optional-llm"})


# ---------------------------------------------------------------------------
# 启动
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("大模型生成文档评估系统 已启动")
    print("访问地址: http://127.0.0.1:5000")
    print("=" * 60)
    app.run(host="127.0.0.1", port=5000, debug=False)
