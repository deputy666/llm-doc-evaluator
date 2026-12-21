# -*- coding: utf-8 -*-
"""
test_core.py
核心模块单元测试：解析、仅大模型评估、报告生成。
运行： python -m unittest discover -s tests -v
"""

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import config
from core import (
    LLMEvaluationError,
    build_llm_prompt,
    evaluate,
    parse_text_input,
    result_from_llm_response,
)
from core.report import render_standalone_html, _radar_svg
from core.document_parser import parse_upload, _reflow_pdf_text


def llm_content(scores=None):
    scores = scores or {}
    return json.dumps(
        {
            "dimensions": [
                {
                    "key": d["key"],
                    "score": scores.get(d["key"], 8.0),
                    "comment": f"{d['name']}的大模型评语示例，内容完整清晰。",
                }
                for d in config.DIMENSIONS
            ]
        },
        ensure_ascii=False,
    )


class _FakeResponse:
    def __init__(self, payload):
        self._data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _ok_response(content, usage=None):
    payload = {"choices": [{"message": {"content": content}}]}
    if usage is not None:
        payload["usage"] = usage
    return _FakeResponse(payload)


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

    def test_pdf_reflow_joins_broken_lines_and_drops_private_chars(self):
        raw = (
            "This sentence is espe-\n"
            "cially long and wraps without\n"
            "ending until here. Next sentence.\n"
            "氮气吹扫浓缩仪通过加热与吹扫协同作用，\n"
            "加快样品中溶剂的蒸发速率，实现浓缩。"
        )
        out = _reflow_pdf_text(raw)
        self.assertIn("especially long and wraps without ending until here.", out)
        self.assertNotIn("espe-", out)
        self.assertIn("加快样品中溶剂的蒸发速率", out)

        # 私有区字符（PDF 字体映射残留）在标准化时移除
        doc = parse_text_input("正常文本\U001001b0继续")
        self.assertNotIn("\U001001b0", doc.text)
        self.assertIn("正常文本", doc.text)


class TestLLMEvaluation(unittest.TestCase):
    def setUp(self):
        self.good = parse_text_input(
            "# 标题\n\n## 一、引言\n随着技术发展，人工智能应用广泛。近年来相关研究增长迅速。\n\n"
            "## 二、分析\n研究表明准确率达到92%。例如某项研究使用1000张图片，取得94%的准确率。"
            "因此需要分析其影响机制。另一方面，数据隐私问题值得关注。\n\n"
            "## 三、结论\n综上，该技术意义重大，价值显著，未来可期。\n"
        )
        self.config = {
            "enabled": True,
            "api_base": "https://example.test/v1",
            "api_key": "sk-test-dummy-key",
            "model": "custom-model",
            "timeout": 5,
            "temperature": 0.2,
        }

    def test_score_range_and_clamp(self):
        content = llm_content({
            "content_completeness": 12,
            "logical_structure": -2,
        })
        with mock.patch("core.evaluator.urllib.request.urlopen", return_value=_ok_response(content)):
            result = evaluate(self.good, self.config)
        self.assertTrue(0 <= result.total_score <= 100)
        self.assertEqual(result.engine, "llm")
        for dim in result.dimensions:
            self.assertTrue(0 <= dim.score <= 10)
        score_map = {d.key: d.score for d in result.dimensions}
        self.assertEqual(score_map["content_completeness"], 10.0)
        self.assertEqual(score_map["logical_structure"], 0.0)

    def test_weight_sum(self):
        with mock.patch("core.evaluator.urllib.request.urlopen", return_value=_ok_response(llm_content())):
            result = evaluate(self.good, self.config)
        self.assertAlmostEqual(sum(d.weight for d in result.dimensions), 1.0, places=5)

    def test_weighted_total_and_grade(self):
        scores = {
            "content_completeness": 8,
            "logical_structure": 6,
            "language_expression": 7,
            "factual_accuracy": 5,
            "originality_depth": 9,
            "format_compliance": 10,
        }
        with mock.patch(
            "core.evaluator.urllib.request.urlopen", return_value=_ok_response(llm_content(scores))
        ):
            result = evaluate(self.good, self.config)
        # 原始加权 75.6，经总分标定 75.6×0.9+18.6=86.6，等级「良好」
        self.assertAlmostEqual(result.total_score, 86.6, places=1)
        self.assertEqual(result.grade, "良好")

        with mock.patch(
            "core.evaluator.urllib.request.urlopen",
            return_value=_ok_response(llm_content({d["key"]: 9 for d in config.DIMENSIONS})),
        ):
            result2 = evaluate(self.good, self.config)
        # 原始 90 经标定 90×0.9+18.6=99.6，等级「优秀」
        self.assertAlmostEqual(result2.total_score, 99.6, places=1)
        self.assertEqual(result2.grade, "优秀")

    def test_request_payload_and_to_dict(self):
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["headers"] = {k.lower(): v for k, v in req.header_items()}
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            return _ok_response(llm_content())

        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            result = evaluate(self.good, self.config)

        self.assertEqual(captured["url"], "https://example.test/v1/chat/completions")
        self.assertEqual(captured["headers"]["authorization"], "Bearer sk-test-dummy-key")
        self.assertEqual(captured["body"]["model"], "custom-model")
        self.assertEqual(len(captured["body"]["messages"]), 2)
        self.assertIn(self.good.text[:20], captured["body"]["messages"][1]["content"])
        self.assertEqual(captured["timeout"], 5)

        data = result.to_dict()
        self.assertIn("total_score", data)
        self.assertIn("dimensions", data)
        self.assertEqual(len(data["dimensions"]), 6)
        self.assertEqual(data["engine"], "llm")
        self.assertNotIn("text", data["document"])
        self.assertEqual(data["chunk_count"], 1)
        self.assertFalse(data["truncated"])

    def test_static_system_prompt_is_shared_and_marks_pdf_extraction(self):
        from core.models import DocumentInfo

        pdf_doc = DocumentInfo(
            filename="paper.pdf",
            source_type="pdf",
            text="PDF 正文内容。" * 10,
            char_count=80,
            paragraph_count=1,
        )
        sys1, user1 = build_llm_prompt(self.good)
        sys2, user2 = build_llm_prompt(pdf_doc)
        # 不同文档共用同一段静态 system 提示词（可命中前缀缓存）
        self.assertEqual(sys1, sys2)
        self.assertGreater(len(sys1), 800)
        self.assertIn("提取痕迹", sys1)
        self.assertNotIn(self.good.text[:20], sys1)
        self.assertIn("直接输入文本", user1)
        self.assertIn("PDF 自动提取文本", user2)

    def test_long_document_is_chunked_and_covers_full_text(self):
        markers = ("ALPHA_MARK", "BETA_MARK", "GAMMA_MARK")
        paragraphs = [
            f"第{i}部分 {marker}\n" + "甲" * 700
            for i, marker in enumerate(markers, 1)
        ]
        doc = parse_text_input("\n\n".join(paragraphs))
        calls = []
        progress = []
        usage = {
            "prompt_tokens": 2000,
            "prompt_cache_hit_tokens": 1536,
            "prompt_cache_miss_tokens": 464,
        }

        def fake_urlopen(req, timeout=None):
            calls.append(json.loads(req.data.decode("utf-8")))
            return _ok_response(llm_content(), usage)

        with mock.patch.object(config, "PROMPT_CHUNK_CHARS", 1000), mock.patch.object(
            config, "MAX_PROMPT_CHUNKS", 24
        ), mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            result = evaluate(doc, self.config, progress=progress.append)

        self.assertEqual(len(calls), 4)  # 3 个片段 + 1 次全文汇总
        self.assertEqual(result.chunk_count, 3)
        self.assertFalse(result.truncated)
        self.assertEqual(result.covered_chars, len(doc.text))
        self.assertIn("无截断", result.coverage_note)
        self.assertIn("3 段", result.coverage_note)

        # 所有片段都送入了模型（不是只送开头）
        sent_chunks = "\n".join(c["messages"][1]["content"] for c in calls[:-1])
        for marker in markers:
            self.assertIn(marker, sent_chunks)
        # 汇总提示词包含各片段评估结果
        self.assertIn("各片段评估结果", calls[-1]["messages"][1]["content"])
        # 所有请求共用相同 system 提示词，缓存命中 token 累加
        self.assertEqual(len({c["messages"][0]["content"] for c in calls}), 1)
        self.assertEqual(result.cache_hit_tokens, 1536 * 4)
        self.assertEqual(result.cache_miss_tokens, 464 * 4)
        self.assertTrue(any("第 1/3 段" in p for p in progress))
        self.assertTrue(any("汇总" in p for p in progress))

    def test_long_document_truncation_is_explicit(self):
        paragraphs = [
            f"第{i}段 " + "乙" * 700
            for i in range(1, 5)
        ]
        doc = parse_text_input("\n\n".join(paragraphs))
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(json.loads(req.data.decode("utf-8")))
            return _ok_response(llm_content())

        with mock.patch.object(config, "PROMPT_CHUNK_CHARS", 1000), mock.patch.object(
            config, "MAX_PROMPT_CHUNKS", 2
        ), mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            result = evaluate(doc, self.config)

        self.assertEqual(len(calls), 3)  # 2 段 + 1 次汇总
        self.assertTrue(result.truncated)
        self.assertEqual(result.chunk_count, 2)
        self.assertLess(result.covered_chars, len(doc.text))
        self.assertIn("已截断", result.coverage_note)
        self.assertIn("仅评估前", result.coverage_note)
        self.assertIn("最多评估 2 段", result.coverage_note)
        self.assertIn("已截断", calls[-1]["messages"][1]["content"])

    def test_chunk_failure_reports_segment_index(self):
        paragraphs = [
            f"第{i}段 " + "丙" * 700
            for i in range(1, 3)
        ]
        doc = parse_text_input("\n\n".join(paragraphs))
        calls = {"n": 0}

        def fake_urlopen(req, timeout=None):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("network down")
            return _ok_response(llm_content())

        with mock.patch.object(config, "PROMPT_CHUNK_CHARS", 1000), mock.patch.object(
            config, "MAX_PROMPT_CHUNKS", 24
        ), mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(LLMEvaluationError) as ctx:
                evaluate(doc, self.config)
        self.assertIn("长文第 2/2 段评估失败", str(ctx.exception))

    def test_prompt_cache_usage_supports_openai_cached_tokens(self):
        payload = {
            "choices": [{"message": {"content": llm_content()}}],
            "usage": {
                "prompt_tokens": 1000,
                "prompt_tokens_details": {"cached_tokens": 768},
            },
        }
        with mock.patch(
            "core.evaluator.urllib.request.urlopen",
            return_value=_FakeResponse(payload),
        ):
            result = evaluate(self.good, self.config)
        self.assertEqual(result.cache_hit_tokens, 768)
        self.assertEqual(result.cache_miss_tokens, 232)

    def test_missing_config_raises(self):
        with self.assertRaises(LLMEvaluationError):
            evaluate(self.good, None)
        with self.assertRaises(LLMEvaluationError):
            evaluate(self.good, {"enabled": False})
        with self.assertRaises(LLMEvaluationError):
            evaluate(self.good, {"enabled": True, "api_key": "", "api_base": "https://x/v1", "model": "m"})

    def test_network_failure_raises_without_local_fallback(self):
        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=OSError("network down")):
            with self.assertRaises(LLMEvaluationError) as ctx:
                evaluate(self.good, self.config)
        self.assertIn("大模型调用失败", str(ctx.exception))

    def test_invalid_model_response_raises(self):
        with mock.patch("core.evaluator.urllib.request.urlopen", return_value=_ok_response("not-json")):
            with self.assertRaises(LLMEvaluationError):
                evaluate(self.good, self.config)
        with mock.patch(
            "core.evaluator.urllib.request.urlopen",
            return_value=_FakeResponse({"choices": []}),
        ):
            with self.assertRaises(LLMEvaluationError):
                evaluate(self.good, self.config)


class TestReport(unittest.TestCase):
    def _result(self):
        doc = parse_text_input("# 测试\n\n这是一段用于测试的文档内容。" * 20)
        return result_from_llm_response(doc, llm_content())

    def test_standalone_html(self):
        html = render_standalone_html(self._result())
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("评估报告", html)
        self.assertIn("<svg", html)
        self.assertIn("大模型评估引擎", html)

    def test_radar_svg(self):
        svg = _radar_svg(self._result().dimensions)
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
