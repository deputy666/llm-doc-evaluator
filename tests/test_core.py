# -*- coding: utf-8 -*-
"""
test_core.py
核心模块单元测试：解析、仅大模型评估、报告生成。
运行： python -m unittest discover -s tests -v
"""

import io
import json
import os
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import config
from core import evaluator as core_evaluator
from core import (
    LLMEvaluationError,
    evaluate,
    parse_text_input,
    result_from_llm_response,
)
from core.report import render_standalone_html, _radar_svg
from core.document_parser import parse_upload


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


def _ok_response(content):
    return _FakeResponse({"choices": [{"message": {"content": content}}]})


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


class TestLLMEvaluation(unittest.TestCase):
    def setUp(self):
        core_evaluator._MODEL_ID_CACHE.clear()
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
        self.assertAlmostEqual(result.total_score, 76.0, places=1)
        self.assertEqual(result.grade, "中等")

        with mock.patch(
            "core.evaluator.urllib.request.urlopen",
            return_value=_ok_response(llm_content({d["key"]: 9 for d in config.DIMENSIONS})),
        ):
            result2 = evaluate(self.good, self.config)
        self.assertAlmostEqual(result2.total_score, 90.0, places=1)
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

    def test_full_chat_completions_endpoint_is_not_doubled(self):
        cfg = dict(self.config)
        cfg["api_base"] = "https://example.test/v1/chat/completions/"
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            return _ok_response(llm_content())

        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            evaluate(self.good, cfg)
        self.assertEqual(captured["url"], "https://example.test/v1/chat/completions")

    def test_bare_host_tries_v1_then_retries_on_405(self):
        cfg = dict(self.config)
        cfg["api_base"] = "https://gateway.test"
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(req.full_url)
            if len(calls) == 1:
                raise urllib.error.HTTPError(req.full_url, 405, "Method Not Allowed", {}, None)
            return _ok_response(llm_content())

        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            result = evaluate(self.good, cfg)
        self.assertEqual(result.engine, "llm")
        self.assertEqual(
            calls,
            [
                "https://gateway.test/v1/chat/completions",
                "https://gateway.test/chat/completions",
            ],
        )

    def test_http_400_retries_without_response_format_and_parses_fenced_json(self):
        calls = []

        def fake_urlopen(req, timeout=None):
            body = json.loads(req.data.decode("utf-8"))
            calls.append(body)
            if len(calls) == 1:
                payload = {"error": {"message": "response_format is not supported", "type": "invalid_request_error"}}
                raise urllib.error.HTTPError(
                    req.full_url, 400, "Bad Request", {}, io.BytesIO(json.dumps(payload).encode("utf-8"))
                )
            return _ok_response("```json\n" + llm_content() + "\n```")

        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            result = evaluate(self.good, self.config)
        self.assertEqual(result.engine, "llm")
        self.assertEqual(len(calls), 2)
        self.assertIn("response_format", calls[0])
        self.assertNotIn("response_format", calls[1])
        self.assertEqual(len(result.dimensions), 6)

    def test_400_supported_model_names_resolve_display_name_and_cache(self):
        cfg = dict(self.config)
        cfg["api_base"] = "https://api.deepseek.com"
        cfg["model"] = "DeepSeek 4.1Flash"
        calls = []

        def fake_urlopen(req, timeout=None):
            body = json.loads(req.data.decode("utf-8"))
            calls.append(body["model"])
            if body["model"] == "DeepSeek 4.1Flash":
                payload = {
                    "error": {
                        "message": (
                            "The supported API model names are deepseek-flash, deepseek-v4-pro, "
                            "but you passed DeepSeek 4.1Flash. (request_id: test-123)"
                        )
                    }
                }
                raise urllib.error.HTTPError(
                    req.full_url, 400, "Bad Request", {}, io.BytesIO(json.dumps(payload).encode("utf-8"))
                )
            return _ok_response(llm_content())

        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            result = evaluate(self.good, cfg)
        self.assertEqual(result.engine, "llm")
        self.assertEqual(calls, ["DeepSeek 4.1Flash", "deepseek-flash"])
        self.assertEqual(
            core_evaluator._MODEL_ID_CACHE[("https://api.deepseek.com", "DeepSeek 4.1Flash")],
            "deepseek-flash",
        )

        # 同一进程再次评估直接使用已解析的模型 ID，不再先触发 400
        calls.clear()
        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            evaluate(self.good, cfg)
        self.assertEqual(calls, ["deepseek-flash"])

    def test_pick_model_id_conservative(self):
        self.assertEqual(
            core_evaluator._pick_model_id("DeepSeek 4.1Flash", ["deepseek-flash", "deepseek-v4-pro"]),
            "deepseek-flash",
        )
        self.assertEqual(
            core_evaluator._pick_model_id("DeepSeek 4.1 Pro", ["deepseek-flash", "deepseek-v4-pro"]),
            "deepseek-v4-pro",
        )
        self.assertIsNone(core_evaluator._pick_model_id("totally-unknown", ["deepseek-flash", "deepseek-v4-pro"]))
        self.assertEqual(
            core_evaluator._extract_supported_models(
                "The supported API model names are deepseek-flash, deepseek-v4-pro, but you passed X."
            ),
            ["deepseek-flash", "deepseek-v4-pro"],
        )

    def test_http_400_shows_server_detail_and_redacts_key(self):
        error_text = f"Invalid API key {self.config['api_key']} for model custom-model"
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(json.loads(req.data.decode("utf-8")))
            payload = {"error": {"message": error_text}}
            raise urllib.error.HTTPError(
                req.full_url, 400, "Bad Request", {}, io.BytesIO(json.dumps(payload).encode("utf-8"))
            )

        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(LLMEvaluationError) as ctx:
                evaluate(self.good, self.config)
        message = str(ctx.exception)
        self.assertIn("HTTP 400", message)
        self.assertIn("Invalid API key", message)
        self.assertIn("***", message)
        self.assertIn("for model custom-model", message)
        self.assertNotIn(self.config["api_key"], message)
        # 依次尝试：完整参数 → 去 response_format → 去 temperature → 报错
        self.assertEqual(len(calls), 3)
        self.assertIn("response_format", calls[0])
        self.assertNotIn("response_format", calls[1])
        self.assertIn("temperature", calls[1])
        self.assertNotIn("temperature", calls[2])

    def test_http_400_context_length_retries_with_shorter_document(self):
        long_doc = parse_text_input("第一段分析内容。" * 1500 + "MARKER_TAIL")
        calls = []

        def fake_urlopen(req, timeout=None):
            body = json.loads(req.data.decode("utf-8"))
            user_content = body["messages"][1]["content"]
            calls.append(user_content)
            if "MARKER_TAIL" in user_content:
                payload = {"error": {"message": "This model's maximum context length is 8192 tokens"}}
                raise urllib.error.HTTPError(
                    req.full_url, 400, "Bad Request", {}, io.BytesIO(json.dumps(payload).encode("utf-8"))
                )
            return _ok_response(llm_content())

        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            result = evaluate(long_doc, self.config)
        self.assertEqual(result.engine, "llm")
        self.assertEqual(len(calls), 2)
        self.assertIn("MARKER_TAIL", calls[0])
        self.assertNotIn("MARKER_TAIL", calls[1])
        self.assertLess(len(calls[1]), len(calls[0]))

    def test_http_405_error_message_hints_api_address(self):
        def fake_urlopen(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 405, "Method Not Allowed", {}, None)

        with mock.patch("core.evaluator.urllib.request.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(LLMEvaluationError) as ctx:
                evaluate(self.good, self.config)
        message = str(ctx.exception)
        self.assertIn("405", message)
        self.assertIn("API 地址", message)

    def test_invalid_api_base_scheme_raises(self):
        cfg = dict(self.config)
        cfg["api_base"] = "api.example.com/v1"
        with self.assertRaises(LLMEvaluationError) as ctx:
            evaluate(self.good, cfg)
        self.assertIn("API 地址格式无效", str(ctx.exception))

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
