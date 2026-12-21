# -*- coding: utf-8 -*-
"""
test_core.py
核心模块单元测试：解析、分析、评分、报告生成。
运行： python -m pytest tests/ -q   （或直接 python tests/test_core.py）
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import parse_text_input, evaluate, evaluate_heuristic
from core.report import render_standalone_html, _radar_svg
from core.document_parser import parse_upload


class TestParser(unittest.TestCase):
    def test_text_input(self):
        doc = parse_text_input("这是一段测试文本。\n\n包含两个段落。")
        self.assertEqual(doc.source_type, "text")
        self.assertEqual(doc.paragraph_count, 2)
        self.assertGreater(doc.nonspace_count, 0)

    def test_txt_upload(self):
        raw = "第一行内容\r\n第二行内容".encode("utf-8")
        doc = parse_upload("test.txt", raw)
        self.assertEqual(doc.source_type, "txt")
        self.assertIn("第一行", doc.text)

    def test_gbk_upload(self):
        raw = "中文测试内容".encode("gbk")
        doc = parse_upload("gbk.txt", raw)
        self.assertIn("中文测试", doc.text)

    def test_unsupported_format(self):
        with self.assertRaises(ValueError):
            parse_upload("test.md", b"hello")

    def test_empty_text(self):
        with self.assertRaises(ValueError):
            parse_text_input("   \n  ")


class TestEvaluation(unittest.TestCase):
    def setUp(self):
        self.good = parse_text_input(
            "# 标题\n\n## 一、引言\n随着技术发展，人工智能应用广泛。近年来相关研究增长迅速。\n\n"
            "## 二、分析\n研究表明准确率达到92%。例如某项研究使用1000张图片，取得94%的准确率。"
            "因此需要分析其影响机制。另一方面，数据隐私问题值得关注。\n\n"
            "## 三、结论\n综上，该技术意义重大，价值显著，未来可期。\n"
        )
        self.poor = parse_text_input(
            "人工智能很好。人工智能很棒。人工智能能看病。人工智能很快。"
            "人工智能很好。人工智能很棒。人工智能能看病。人工智能很快。"
        )

    def test_score_range(self):
        result = evaluate_heuristic(self.good)
        self.assertTrue(0 <= result.total_score <= 100)
        for d in result.dimensions:
            self.assertTrue(0 <= d.score <= 10)

    def test_weight_sum(self):
        result = evaluate_heuristic(self.good)
        total_weight = sum(d.weight for d in result.dimensions)
        self.assertAlmostEqual(total_weight, 1.0, places=5)

    def test_good_beats_poor(self):
        good_score = evaluate_heuristic(self.good).total_score
        poor_score = evaluate_heuristic(self.poor).total_score
        self.assertGreater(good_score, poor_score)

    def test_grade_assignment(self):
        result = evaluate_heuristic(self.good)
        self.assertIn(result.grade, ["优秀", "良好", "中等", "及格", "待改进"])

    def test_to_dict(self):
        data = evaluate_heuristic(self.good).to_dict()
        self.assertIn("total_score", data)
        self.assertIn("dimensions", data)
        self.assertEqual(len(data["dimensions"]), 6)
        self.assertNotIn("text", data["document"])


class TestReport(unittest.TestCase):
    def test_standalone_html(self):
        result = evaluate_heuristic(parse_text_input("# 测试\n\n这是一段用于测试的文档内容。" * 20))
        html = render_standalone_html(result)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("评估报告", html)
        self.assertIn("<svg", html)

    def test_radar_svg(self):
        result = evaluate_heuristic(parse_text_input("# 测试\n\n这是一段用于测试的文档内容。" * 20))
        svg = _radar_svg(result.dimensions)
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
