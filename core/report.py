# -*- coding: utf-8 -*-
"""
report.py
报告渲染模块：生成可离线打开、可直接打印为 PDF 的独立 HTML 评估报告。

雷达图使用内联 SVG 绘制，不依赖任何外部 JS/CSS，便于归档提交。
"""

import math
import html
from typing import List

from .models import EvaluationResult, DimensionScore


def _radar_svg(dimensions: List[DimensionScore], size: int = 360) -> str:
    """生成雷达图 SVG 字符串。"""
    cx = cy = size / 2
    radius = size * 0.36
    n = len(dimensions)

    def point(index: int, value: float):
        angle = -math.pi / 2 + 2 * math.pi * index / n
        r = radius * (value / 10.0)
        return cx + r * math.cos(angle), cy + r * math.sin(angle)

    parts = [f'<svg viewBox="0 0 {size} {size}" width="100%" height="{size}" '
             f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="维度雷达图">']

    # 同心网格（2/4/6/8/10 分）
    for level in (2, 4, 6, 8, 10):
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in
                       (point(i, level) for i in range(n)))
        parts.append(f'<polygon points="{pts}" fill="none" stroke="#cbd5e1" stroke-width="1"/>')

    # 轴线与标签
    for i, d in enumerate(dimensions):
        x, y = point(i, 10)
        parts.append(f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{x:.1f}" y2="{y:.1f}" '
                     f'stroke="#cbd5e1" stroke-width="1"/>')
        lx, ly = point(i, 11.8)
        anchor = "middle"
        if lx < cx - 10:
            anchor = "end"
        elif lx > cx + 10:
            anchor = "start"
        parts.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" '
                     f'dominant-baseline="middle" font-size="12" fill="#475569">'
                     f'{html.escape(d.name)}</text>')

    # 数据区域
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in
                   (point(i, d.score) for i, d in enumerate(dimensions)))
    parts.append(f'<polygon points="{pts}" fill="#3b82f6" fill-opacity="0.25" '
                 f'stroke="#2563eb" stroke-width="2"/>')
    for i, d in enumerate(dimensions):
        x, y = point(i, d.score)
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#2563eb"/>')
        parts.append(f'<text x="{x + 6:.1f}" y="{y - 6:.1f}" font-size="11" '
                     f'font-weight="bold" fill="#1d4ed8">{d.score:g}</text>')

    parts.append("</svg>")
    return "".join(parts)


def render_standalone_html(result: EvaluationResult) -> str:
    """渲染完整独立 HTML 报告。"""
    d = result.document
    dim_rows = "".join(
        f"<tr><td>{html.escape(x.name)}</td>"
        f"<td>{int(x.weight * 100)}%</td>"
        f"<td><b>{x.score:g}</b></td>"
        f"<td>{html.escape(x.comment)}</td></tr>"
        for x in result.dimensions
    )
    strengths = "、".join(html.escape(s) for s in result.strengths) or "暂无特别突出的维度"
    weaknesses = "、".join(html.escape(s) for s in result.weaknesses) or "各维度表现均衡"
    suggestions = "".join(f"<li>{html.escape(s)}</li>" for s in result.suggestions) or "<li>暂无</li>"

    engine_label = {
        "heuristic": "内置启发式引擎",
        "llm": "大模型评估引擎",
        "heuristic(fallback)": "内置引擎（大模型回退）",
    }.get(result.engine, result.engine)

    grade_color = {
        "优秀": "#16a34a", "良好": "#2563eb", "中等": "#d97706",
        "及格": "#ea580c", "待改进": "#dc2626",
    }.get(result.grade, "#334155")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>文档评估报告 - {html.escape(d.filename)}</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{font-family:"Microsoft YaHei","PingFang SC",sans-serif;color:#1e293b;background:#f1f5f9;padding:32px;line-height:1.7}}
  .page{{max-width:900px;margin:0 auto;background:#fff;border-radius:12px;box-shadow:0 4px 20px rgba(0,0,0,.06);padding:40px}}
  h1{{font-size:24px;color:#0f172a;text-align:center;margin-bottom:6px}}
  .subtitle{{text-align:center;color:#64748b;font-size:13px;margin-bottom:28px}}
  .meta{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:24px}}
  .meta div{{background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:12px;text-align:center}}
  .meta span{{display:block;color:#64748b;font-size:12px}}
  .meta b{{font-size:15px;color:#0f172a}}
  .score-box{{display:flex;align-items:center;gap:32px;background:linear-gradient(135deg,#eff6ff,#f8fafc);
    border:1px solid #dbeafe;border-radius:12px;padding:24px;margin-bottom:24px}}
  .score-num{{font-size:64px;font-weight:800;color:{grade_color};line-height:1}}
  .score-grade{{font-size:20px;font-weight:bold;color:{grade_color};margin-top:8px}}
  .score-comment{{flex:1;color:#475569;font-size:14px}}
  h2{{font-size:17px;color:#0f172a;margin:24px 0 12px;border-left:4px solid #2563eb;padding-left:10px}}
  table{{width:100%;border-collapse:collapse;font-size:13px}}
  th,td{{border:1px solid #e2e8f0;padding:9px 10px;text-align:left;vertical-align:top}}
  th{{background:#f8fafc;color:#334155}}
  .chart{{text-align:center;margin:16px 0}}
  ul{{padding-left:22px;color:#475569;font-size:14px}}
  li{{margin-bottom:6px}}
  .footer{{margin-top:32px;text-align:center;color:#94a3b8;font-size:12px;border-top:1px solid #e2e8f0;padding-top:16px}}
  .tag{{display:inline-block;background:#dbeafe;color:#1d4ed8;border-radius:20px;padding:2px 12px;font-size:12px}}
  @media print{{body{{background:#fff;padding:0}}.page{{box-shadow:none;border-radius:0}}}}
</style>
</head>
<body>
<div class="page">
  <h1>大模型生成文档评估报告</h1>
  <div class="subtitle">Document Evaluation Report · 生成时间：{result.engine} 引擎</div>

  <div class="meta">
    <div><span>文档名称</span><b>{html.escape(d.filename)}</b></div>
    <div><span>文档类型</span><b>{d.source_type.upper()}</b></div>
    <div><span>正文字数</span><b>{d.nonspace_count}</b></div>
    <div><span>段落数</span><b>{d.paragraph_count}</b></div>
  </div>

  <div class="score-box">
    <div style="text-align:center;min-width:140px">
      <div class="score-num">{result.total_score:.1f}</div>
      <div class="score-grade">{result.grade}</div>
    </div>
    <div class="score-comment">
      <span class="tag">评估引擎：{engine_label}</span>
      <p style="margin-top:10px">{html.escape(result.overall_comment)}</p>
      <p style="margin-top:8px;color:#64748b;font-size:13px">
        <b>优势维度：</b>{strengths}<br><b>待改进维度：</b>{weaknesses}</p>
    </div>
  </div>

  <h2>一、各维度评分明细</h2>
  <table>
    <thead><tr><th>评估维度</th><th>权重</th><th>得分(0-10)</th><th>评语</th></tr></thead>
    <tbody>{dim_rows}</tbody>
  </table>

  <h2>二、维度雷达图</h2>
  <div class="chart">{_radar_svg(result.dimensions)}</div>

  <h2>三、改进建议</h2>
  <ul>{suggestions}</ul>

  <div class="footer">本报告由「大模型生成文档评估系统」自动生成 · 软件开发课程设计 题目6</div>
</div>
</body>
</html>"""
