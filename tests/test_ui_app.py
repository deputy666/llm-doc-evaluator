# -*- coding: utf-8 -*-
"""UI 层测试（ui/app.py）：模式切换、上传校验（不落盘）、模型预设 API、本机加密存储、评估流程与结果页。"""

import importlib.util
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

HAS_PYSIDE6 = importlib.util.find_spec("PySide6") is not None

if HAS_PYSIDE6:
    from PySide6.QtCore import Qt  # noqa: E402
    from PySide6.QtWidgets import QLabel  # noqa: E402

    from core import config  # noqa: E402
    from ui import app as ui_app  # noqa: E402
    from core import result_from_llm_response  # noqa: E402
    from core.model_store import ModelStore  # noqa: E402


SAMPLE_DOC = os.path.join(ROOT, "sample", "样本文档_良好.txt")
TEST_KEY = "sk-test-key-123456"
DEMO_LLM_JSON = (
    '{"dimensions": ['
    '{"key": "content_completeness", "score": 8.0, "comment": "内容完整，论述充分。"},'
    '{"key": "logical_structure", "score": 8.0, "comment": "结构清晰，层次分明。"},'
    '{"key": "language_expression", "score": 8.0, "comment": "语言流畅，表达自然。"},'
    '{"key": "factual_accuracy", "score": 8.0, "comment": "数据充分，表述严谨。"},'
    '{"key": "originality_depth", "score": 8.0, "comment": "分析深入，观点明确。"},'
    '{"key": "format_compliance", "score": 8.0, "comment": "格式规范，排版整洁。"}]}'
)


@unittest.skipUnless(HAS_PYSIDE6, "PySide6 未安装，跳过桌面软件测试")
class TestDesktopApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui_app.create_app([])

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="doc_eval_test_")
        self.config_path = os.path.join(self.temp_dir, "config.json")
        self.window = ui_app.MainWindow(config_path=self.config_path)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        if self.window._worker is not None:
            self.window._worker.wait(3000)
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    # -- helpers ------------------------------------------------------------
    def _add_api(
        self,
        preset_key: str = "deepseek-flash",
        key: str = TEST_KEY,
    ):
        page = self.window.open_settings()
        index = page.model_select.findData(preset_key)
        self.assertGreaterEqual(index, 0, f"未找到模型预设 {preset_key}")
        page.model_select.setCurrentIndex(index)
        page.key_edit.setText(key)
        page.add_btn.click()
        self.app.processEvents()
        self.window.show_workspace()
        return page

    def _wait_until(self, predicate, timeout: float = 3.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.app.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        self.app.processEvents()
        return predicate()

    def _all_label_texts(self, root) -> str:
        return "\n".join(label.text() for label in root.findChildren(QLabel))

    # -- tests --------------------------------------------------------------
    def test_frameless_custom_titlebar_only_min_and_close(self):
        flags = self.window.windowFlags()
        self.assertTrue(flags & Qt.WindowType.FramelessWindowHint)
        bar = self.window.title_bar
        self.assertEqual(bar.height(), 42)
        self.assertEqual(bar.title_label.text(), "文档评估系统")
        self.assertTrue(bar.min_btn.isVisible())
        self.assertTrue(bar.close_btn.isVisible())
        self.assertEqual(bar.min_btn.toolTip(), "最小化")
        self.assertEqual(bar.close_btn.toolTip(), "关闭")
        self.assertFalse(hasattr(bar, "max_btn"))
        self.assertEqual(len(bar.findChildren(ui_app.WindowButton)), 2)

    def test_default_is_text_mode(self):
        self.assertEqual(self.window._mode, 0)
        self.assertEqual(self.window._view, "workspace")
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertEqual(self.window.body_stack.currentIndex(), 0)
        self.assertEqual(self.window.title_label.text(), "文本输入")
        self.assertEqual(self.window.badge.text(), "当前模型：未接入")
        self.assertTrue(self.window.settings_btn.isVisible())
        self.assertFalse(self.window.back_btn.isVisible())
        self.assertTrue(self.window.dimension_card.isHidden())

    def test_mode_switch_changes_page_and_title(self):
        self.window.set_mode(1)
        self.assertEqual(self.window._mode, 1)
        self.assertEqual(self.window.stack.currentIndex(), 1)
        self.assertEqual(self.window.title_label.text(), "上传文件")
        self.assertEqual(self.window.tip_chip.text(), "当前：上传文件")
        self.window.set_mode(0)
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertEqual(self.window.title_label.text(), "文本输入")

    def test_model_presets_and_only_key_placeholder(self):
        page = self.window.open_settings()
        self.assertFalse(hasattr(page, "model_combo"))
        self.assertFalse(hasattr(page, "model_edit"))
        self.assertFalse(hasattr(page, "base_edit"))
        self.assertNotIn("默认评估模型", self._all_label_texts(page))
        self.assertIsNone(page.selected_entry())
        self.assertEqual(page.current_model_label(), "")

        labels = [page.model_select.itemText(i) for i in range(page.model_select.count())]
        self.assertEqual(len(labels), len(config.MODEL_PRESETS))
        for expected in (
            "DeepSeek 4.1 Flash", "DeepSeek V4 Pro", "通义千问 Plus", "通义千问 Max",
            "通义千问 Flash", "Kimi K3.1 Pro", "Kimi K3.1 Pro 高速版", "GLM-5.3",
            "GLM-4.7", "豆包 Seed 2.2 Turbo", "GPT-6.2 Sol",
        ):
            self.assertIn(expected, labels)
        for preset in config.MODEL_PRESETS:
            self.assertTrue(preset["api_base"].startswith("https://"))
            self.assertTrue(preset["model"])
            self.assertTrue(preset["label"])

        page.model_select.setCurrentIndex(page.model_select.findData("deepseek-flash"))
        self.assertEqual(page.api_base_label.text(), "接口地址：https://api.deepseek.com（自动匹配）")
        page.model_select.setCurrentIndex(page.model_select.findData("qwen-plus"))
        self.assertIn("dashscope.aliyuncs.com/compatible-mode/v1", page.api_base_label.text())
        page.model_select.setCurrentIndex(page.model_select.findData("glm-5.3"))
        self.assertIn("open.bigmodel.cn/api/paas/v4", page.api_base_label.text())

        self.assertEqual(page.key_edit.text(), "")
        self.assertEqual(page.key_edit.placeholderText(), "YOUR_API_KEY")
        self.assertTrue(page.empty_label.isVisible())
        self.assertIsNone(page.get_llm_config())

    def test_text_input_count_and_missing_api_warning(self):
        editor = self.window.text_page.editor
        self.window.evaluate_btn.click()
        self.assertIn("请先输入", self.window.status_label.text())

        sample = "人工智能正在改变文档生产方式。"
        editor.setPlainText(sample)
        self.assertEqual(self.window.text_page.count_label.text(), f"{len(sample)} 字")

        self.window.evaluate_btn.click()
        self.app.processEvents()
        self.assertIn("请先在设置中选择模型并填写 API Key", self.window.status_label.text())
        self.assertEqual(self.window._view, "workspace")
        self.assertTrue(self.window.evaluate_btn.isEnabled())

    def test_settings_add_delete_preset_api_and_persist_encrypted(self):
        page = self.window.open_settings()
        self.app.processEvents()
        self.assertEqual(self.window._view, "settings")
        self.assertEqual(self.window.body_stack.currentIndex(), 1)
        self.assertIs(page, self.window.settings_page)
        self.assertFalse(page.isWindow())
        self.assertFalse(self.window.badge.isVisible())
        self.assertTrue(self.window.back_btn.isVisible())
        self.assertTrue(self.window.settings_btn._active)

        # 只需填写 API Key
        page.add_btn.click()
        self.assertIn("请填写所选模型的 API Key", page.form_hint.text())
        self.assertEqual(len(page.api_rows), 0)

        # 接入 DeepSeek 4.1 Flash（下拉选择 → 地址自动匹配）
        page.model_select.setCurrentIndex(page.model_select.findData("deepseek-flash"))
        page.key_edit.setText(TEST_KEY)
        page.add_btn.click()
        self.app.processEvents()
        self.assertEqual(len(page.api_rows), 1)
        self.assertIn("已接入", page.form_hint.text())
        self.assertEqual(page.key_edit.text(), "")
        self.assertEqual(page.api_count_label.text(), "· 1 个")
        row = page.api_rows[0]
        self.assertEqual(row.label, "DeepSeek 4.1 Flash")
        self.assertEqual(row.model, "deepseek-flash")
        self.assertEqual(row.api_base, "https://api.deepseek.com")
        self.assertEqual(row._api_key, TEST_KEY)
        self.assertIn(ui_app.MASKED_KEY, row.findChild(QLabel, "apiMeta").text())
        self.assertNotIn(TEST_KEY, self._all_label_texts(page))
        self.assertEqual(page.current_model_label(), "DeepSeek 4.1 Flash")
        self.assertIs(page.selected_entry(), row)
        self.assertEqual(row.status_label.text(), "使用中")

        cfg = page.get_llm_config()
        self.assertEqual(cfg["model"], "deepseek-flash")
        self.assertEqual(cfg["label"], "DeepSeek 4.1 Flash")
        self.assertEqual(cfg["api_base"], "https://api.deepseek.com")
        self.assertEqual(cfg["api_key"], TEST_KEY)
        self.assertTrue(cfg["enabled"])

        # 配置已保存到本机且 Key 为加密字段，不含明文
        self.assertTrue(os.path.isfile(self.config_path))
        with open(self.config_path, "r", encoding="utf-8") as handle:
            raw_config = handle.read()
        self.assertNotIn(TEST_KEY, raw_config)
        self.assertIn("api_key_enc", raw_config)
        stored_entries, stored_selected = ModelStore(self.config_path).load()
        self.assertEqual(stored_entries[0]["model"], "deepseek-flash")
        self.assertEqual(stored_entries[0]["api_base"], "https://api.deepseek.com")
        self.assertEqual(stored_entries[0]["api_key"], TEST_KEY)
        self.assertEqual(stored_selected, row.entry_id)

        # 添加第二个模型（通义千问 Plus）后，最新接入的模型直接用于评估
        page.model_select.setCurrentIndex(page.model_select.findData("qwen-plus"))
        self.assertIn("dashscope.aliyuncs.com/compatible-mode/v1", page.api_base_label.text())
        page.key_edit.setText("sk-second-999")
        page.add_btn.click()
        self.assertEqual(len(page.api_rows), 2)
        self.assertEqual(page.current_model_label(), "通义千问 Plus")
        second_cfg = page.get_llm_config()
        self.assertEqual(second_cfg["model"], "qwen-plus")
        self.assertEqual(second_cfg["api_base"], "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.assertNotIn("sk-second-999", self._all_label_texts(page))
        self.assertEqual(page.api_rows[0].status_label.text(), "已接入")
        self.assertEqual(page.api_rows[1].status_label.text(), "使用中")

        # 删除最新模型后自动回退到前一个模型并持久化
        page._remove_api_row(page.api_rows[-1])
        self.assertEqual(len(page.api_rows), 1)
        self.assertEqual(page.current_model_label(), "DeepSeek 4.1 Flash")
        self.assertEqual(page.get_llm_config()["model"], "deepseek-flash")
        self.assertEqual(page.api_rows[0].status_label.text(), "使用中")
        self.assertEqual(page.api_count_label.text(), "· 1 个")
        self.assertEqual(ModelStore(self.config_path).load()[1], page.api_rows[0].entry_id)

        # 删除全部后回到空态
        page._remove_api_row(page.api_rows[0])
        self.assertEqual(len(page.api_rows), 0)
        self.assertIsNone(page.selected_entry())
        self.assertEqual(page.current_model_label(), "")
        self.assertTrue(page.empty_label.isVisible())
        self.assertEqual(page.api_count_label.text(), "· 0 个")
        self.assertIsNone(page.get_llm_config())
        entries, selected = ModelStore(self.config_path).load()
        self.assertEqual(entries, [])
        self.assertIsNone(selected)

    def test_restart_restores_models_and_key_from_local_store(self):
        self._add_api(preset_key="glm-5.3", key=TEST_KEY)
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

        self.window = ui_app.MainWindow(config_path=self.config_path)
        self.window.show()
        self.app.processEvents()
        self.assertEqual(self.window.badge.text(), "当前模型：GLM-5.3")
        page = self.window.open_settings()
        self.assertEqual(len(page.api_rows), 1)
        self.assertEqual(page.api_rows[0].model, "glm-5.3")
        self.assertEqual(page.api_rows[0].label, "GLM-5.3")
        self.assertEqual(page.api_rows[0].api_base, "https://open.bigmodel.cn/api/paas/v4")
        self.assertEqual(page.api_rows[0]._api_key, TEST_KEY)
        self.assertEqual(page.current_model_label(), "GLM-5.3")
        self.assertIs(page.selected_entry(), page.api_rows[0])
        self.assertIn(ui_app.MASKED_KEY, page.api_rows[0].findChild(QLabel, "apiMeta").text())
        self.assertNotIn(TEST_KEY, self._all_label_texts(page))

    def test_legacy_model_display_name_migrates_to_preset(self):
        """旧配置里模型为展示名 DeepSeek 4.1Flash 时，自动迁移为 deepseek-flash 预设。"""
        ModelStore(self.config_path).save(
            [
                {
                    "id": "legacy1",
                    "model": "DeepSeek 4.1Flash",
                    "api_base": "https://old.example/v1",
                    "api_key": "sk-legacy-key-777",
                }
            ],
            "legacy1",
        )
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.window = ui_app.MainWindow(config_path=self.config_path)
        self.window.show()
        self.app.processEvents()
        self.assertEqual(self.window.badge.text(), "当前模型：DeepSeek 4.1 Flash")
        page = self.window.open_settings()
        self.assertEqual(len(page.api_rows), 1)
        self.assertEqual(page.api_rows[0].model, "deepseek-flash")
        self.assertEqual(page.api_rows[0].label, "DeepSeek 4.1 Flash")
        self.assertEqual(page.api_rows[0].api_base, "https://api.deepseek.com")
        self.assertEqual(page.api_rows[0]._api_key, "sk-legacy-key-777")
        entries, selected = ModelStore(self.config_path).load()
        self.assertEqual(entries[0]["model"], "deepseek-flash")
        self.assertEqual(entries[0]["api_base"], "https://api.deepseek.com")
        self.assertEqual(selected, "legacy1")

    def test_gear_toggles_and_keeps_input(self):
        self.window.set_mode(0)
        self.window.text_page.editor.setPlainText("保留的输入内容")
        self.window.settings_btn.clicked.emit()
        self.app.processEvents()
        self.assertEqual(self.window._view, "settings")
        self.window.settings_btn.clicked.emit()
        self.app.processEvents()
        self.assertEqual(self.window._view, "workspace")
        self.assertEqual(self.window.body_stack.currentIndex(), 0)
        self.assertEqual(self.window.text_page.editor.toPlainText(), "保留的输入内容")
        self.assertFalse(self.window.settings_btn._active)

    def test_upload_validates_in_place_without_copying(self):
        self.window.set_mode(1)
        page = self.window.upload_page
        self.assertTrue(page.file_row.isHidden())

        self.window.evaluate_btn.click()
        self.assertIn("请先选择", self.window.status_label.text())

        before = set(os.listdir(self.temp_dir))
        page.set_file(SAMPLE_DOC)
        self.app.processEvents()
        self.assertFalse(page.file_row.isHidden())
        self.assertEqual(page.file_name.text(), "样本文档_良好.txt")
        self.assertIn("已就绪", page.file_meta.text())
        self.assertNotIn("uploads", page.file_meta.text())
        self.assertIn("已选择：样本文档_良好.txt", self.window.status_label.text())
        # 直接使用原文件路径，不复制副本、不改动源文件
        self.assertEqual(page.current_file, SAMPLE_DOC)
        self.assertEqual(set(os.listdir(self.temp_dir)), before)
        self.assertTrue(os.path.isfile(SAMPLE_DOC))

        # 非法格式不通过且不改变当前选择
        bad = os.path.join(self.temp_dir, "unsupported.md")
        with open(bad, "w", encoding="utf-8") as handle:
            handle.write("demo")
        page.clear_file()
        page.set_file(bad)
        self.app.processEvents()
        self.assertIn("上传失败", self.window.status_label.text())
        self.assertIsNone(page.current_file)

        # 移除选择仅清空界面状态，不删除原文件
        page.set_file(SAMPLE_DOC)
        page.clear_file()
        self.assertTrue(page.file_row.isHidden())
        self.assertIsNone(page.current_file)
        self.assertTrue(os.path.isfile(SAMPLE_DOC))

    def test_text_evaluate_success_shows_result_and_back(self):
        self._add_api(preset_key="deepseek-flash")
        self.window.set_mode(0)
        sample_text = (
            "# 引言\n随着人工智能技术发展，文档质量评估需求持续增长。\n\n"
            "## 分析\n研究表明，自动化评估可以提升 30% 的审校效率。因此需要结合结构、语言与事实指标综合分析。\n\n"
            "## 结论\n综上，该方案具有明确应用价值，未来可进一步优化。"
        )
        self.window.text_page.editor.setPlainText(sample_text)
        self.assertTrue(self.window.dimension_card.isHidden())  # 未评估前不显示评估维度卡

        captured = {}

        def fake_evaluate(doc, llm_config, progress=None):
            captured["doc"] = doc
            captured["cfg"] = llm_config
            return result_from_llm_response(doc, DEMO_LLM_JSON)

        with mock.patch.object(ui_app, "evaluate", side_effect=fake_evaluate):
            self.window.evaluate_btn.click()
            self.assertTrue(self._wait_until(lambda: self.window._view == "result"))

        self.assertEqual(captured["doc"].source_type, "text")
        self.assertTrue(captured["cfg"]["enabled"])
        self.assertEqual(captured["cfg"]["model"], "deepseek-flash")
        self.assertEqual(captured["cfg"]["api_base"], "https://api.deepseek.com")
        self.assertEqual(captured["cfg"]["api_key"], TEST_KEY)
        self.assertEqual(captured["cfg"]["label"], "DeepSeek 4.1 Flash")

        result = self.window.result_page.result
        self.assertIsNotNone(result)
        self.assertEqual(len(result.dimensions), 6)
        self.assertAlmostEqual(self.window.result_page.score_ring.value, result.total_score)
        self.assertEqual(self.window.body_stack.currentIndex(), 2)
        self.assertEqual(self.window.title_label.text(), "评估报告")
        self.assertTrue(self.window.back_btn.isVisible())
        self.assertEqual(self.window.back_btn.text(), "返回修改")
        self.assertIn("DeepSeek 4.1 Flash", self.window.result_page.engine_label.text())
        self.assertEqual(self.window.badge.text(), "引擎：DeepSeek 4.1 Flash")
        self.assertTrue(self.window.evaluate_btn.isEnabled())
        self.assertEqual(self.window.evaluate_btn.text(), "开始评估")
        self.assertFalse(self.window.dimension_card.isHidden())  # 评估后才出现评估维度卡

        self.window.back_btn.click()
        self.app.processEvents()
        self.assertEqual(self.window._view, "workspace")
        self.assertEqual(self.window.body_stack.currentIndex(), 0)
        self.assertEqual(self.window.text_page.editor.toPlainText(), sample_text)
        self.assertEqual(self.window.badge.text(), "当前模型：DeepSeek 4.1 Flash")

    def test_upload_evaluate_uses_selected_file(self):
        self._add_api()
        self.window.set_mode(1)
        self.window.upload_page.set_file(SAMPLE_DOC)
        selected_name = os.path.basename(SAMPLE_DOC)

        captured = {}

        def fake_evaluate(doc, llm_config, progress=None):
            captured["doc"] = doc
            captured["cfg"] = llm_config
            return result_from_llm_response(doc, DEMO_LLM_JSON)

        with mock.patch.object(ui_app, "evaluate", side_effect=fake_evaluate):
            self.window.evaluate_btn.click()
            self.assertTrue(self._wait_until(lambda: self.window._view == "result"))

        self.assertEqual(captured["doc"].source_type, "txt")
        self.assertEqual(captured["doc"].filename, selected_name)
        self.assertEqual(captured["cfg"]["model"], "deepseek-flash")
        self.assertEqual(self.window.result_page.result.document.filename, selected_name)

    def test_result_page_shows_truncation_warning_and_cache_stats(self):
        doc = ui_app.parse_text_input("用于测试结果页提示的文档内容。")
        result = result_from_llm_response(doc, DEMO_LLM_JSON)
        result.truncated = True
        result.chunk_count = 2
        result.covered_chars = 100
        result.coverage_note = "内容过长已截断：仅评估前 100 字（约 50%，全文 200 字）"
        result.cache_hit_tokens = 812
        result.cache_miss_tokens = 188
        self.window.result_page.set_result(result, "DeepSeek 4.1 Flash")
        self.app.processEvents()
        notice = self.window.result_page.coverage_label
        self.assertIsNotNone(notice)
        self.assertEqual(notice.property("level"), "warn")
        self.assertIn("已截断", notice.text())
        cache = self.window.result_page.cache_label
        self.assertIsNotNone(cache)
        self.assertIn("81%", cache.text())
        self.assertIn("812 / 1,000", cache.text())

        # 长文完整分段（无截断）使用 info 提示，不再显示截断警示
        result.truncated = False
        result.covered_chars = 24000
        result.coverage_note = "长文已分段完整评估：全文 24,000 字分为 4 段，逐段评估后综合汇总，无截断。"
        self.window.result_page.set_result(result, "DeepSeek 4.1 Flash")
        self.app.processEvents()
        notice = self.window.result_page.coverage_label
        self.assertIsNotNone(notice)
        self.assertEqual(notice.property("level"), "info")
        self.assertIn("无截断", notice.text())

        # 普通短文档不显示覆盖提示与缓存信息（无 usage 时）
        short_result = result_from_llm_response(doc, DEMO_LLM_JSON)
        self.window.result_page.set_result(short_result, "DeepSeek 4.1 Flash")
        self.app.processEvents()
        self.assertIsNone(self.window.result_page.coverage_label)
        self.assertIsNone(self.window.result_page.cache_label)

    def test_evaluate_failure_restores_button(self):
        self._add_api()
        self.window.text_page.editor.setPlainText("用于触发异常测试的文档内容。")
        with mock.patch.object(ui_app, "evaluate", side_effect=RuntimeError("boom")):
            self.window.evaluate_btn.click()
            self.assertTrue(self._wait_until(lambda: "评估失败" in self.window.status_label.text()))
        self.assertIn("boom", self.window.status_label.text())
        self.assertTrue(self.window.evaluate_btn.isEnabled())
        self.assertEqual(self.window.evaluate_btn.text(), "开始评估")
        self.assertEqual(self.window._view, "workspace")


if __name__ == "__main__":
    unittest.main()
