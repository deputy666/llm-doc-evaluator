# -*- coding: utf-8 -*-
"""桌面软件测试：模式切换、上传落盘、模型预设、API 内存管理、真实评估流程与结果页。"""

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

    import desktop_app  # noqa: E402
    from core import evaluate_heuristic  # noqa: E402


SAMPLE_DOC = os.path.join(ROOT, "sample", "样本文档_良好.txt")
TEST_KEY = "sk-test-key-123456"


@unittest.skipUnless(HAS_PYSIDE6, "PySide6 未安装，跳过桌面软件测试")
class TestDesktopApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = desktop_app.create_app([])

    def setUp(self):
        self.upload_dir = tempfile.mkdtemp(prefix="doc_eval_test_")
        self.window = desktop_app.MainWindow(upload_dir=self.upload_dir)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        if self.window._worker is not None:
            self.window._worker.wait(3000)
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        shutil.rmtree(self.upload_dir, ignore_errors=True)

    # -- helpers ------------------------------------------------------------
    def _add_api(self, key: str = TEST_KEY, provider_index: int = 0):
        page = self.window.open_settings()
        page.api_model_combo.setCurrentIndex(provider_index)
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
        self.assertEqual(len(bar.findChildren(desktop_app.WindowButton)), 2)

    def test_default_is_text_mode(self):
        self.assertEqual(self.window._mode, 0)
        self.assertEqual(self.window._view, "workspace")
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertEqual(self.window.body_stack.currentIndex(), 0)
        self.assertEqual(self.window.title_label.text(), "文本输入")
        self.assertEqual(self.window.badge.text(), "当前模型：DeepSeek Chat")
        self.assertTrue(self.window.settings_btn.isVisible())
        self.assertFalse(self.window.back_btn.isVisible())

    def test_mode_switch_changes_page_and_title(self):
        self.window.set_mode(1)
        self.assertEqual(self.window._mode, 1)
        self.assertEqual(self.window.stack.currentIndex(), 1)
        self.assertEqual(self.window.title_label.text(), "上传文件")
        self.assertEqual(self.window.tip_chip.text(), "当前：上传文件")
        self.window.set_mode(0)
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertEqual(self.window.title_label.text(), "文本输入")

    def test_default_models_only_deepseek_and_qwen(self):
        page = self.window.open_settings()
        models = [page.model_combo.itemText(i) for i in range(page.model_combo.count())]
        self.assertEqual(models, ["DeepSeek Chat", "千问 Chat"])
        api_models = [page.api_model_combo.itemText(i) for i in range(page.api_model_combo.count())]
        self.assertEqual(api_models, ["DeepSeek Chat", "千问 Chat"])

        page.model_combo.setCurrentIndex(1)
        self.assertEqual(page.selected_provider()["key"], "qwen")
        page.api_model_combo.setCurrentIndex(1)
        self.assertEqual(page.base_edit.text(), "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.window.show_workspace()
        self.assertEqual(self.window.badge.text(), "当前模型：千问 Chat")

    def test_text_input_count_and_missing_api_warning(self):
        editor = self.window.text_page.editor
        self.window.evaluate_btn.click()
        self.assertIn("请先输入", self.window.status_label.text())

        sample = "人工智能正在改变文档生产方式。"
        editor.setPlainText(sample)
        self.assertEqual(self.window.text_page.count_label.text(), f"{len(sample)} 字")

        self.window.evaluate_btn.click()
        self.app.processEvents()
        self.assertIn("请先在设置中接入", self.window.status_label.text())
        self.assertIn("DeepSeek Chat", self.window.status_label.text())
        self.assertEqual(self.window._view, "workspace")
        self.assertTrue(self.window.evaluate_btn.isEnabled())

    def test_settings_inline_add_delete_api_masks_key(self):
        page = self.window.open_settings()
        self.app.processEvents()
        self.assertEqual(self.window._view, "settings")
        self.assertEqual(self.window.body_stack.currentIndex(), 1)
        self.assertIs(page, self.window.settings_page)
        self.assertFalse(page.isWindow())
        self.assertFalse(self.window.badge.isVisible())
        self.assertTrue(self.window.back_btn.isVisible())
        self.assertTrue(self.window.settings_btn._active)
        self.assertEqual(len(page.api_rows), 0)
        self.assertTrue(page.empty_label.isVisible())

        # 缺字段校验
        page.add_btn.click()
        self.assertIn("请填写", page.form_hint.text())
        self.assertEqual(len(page.api_rows), 0)

        # 接入 DeepSeek API
        page.key_edit.setText(TEST_KEY)
        page.add_btn.click()
        self.app.processEvents()
        self.assertEqual(len(page.api_rows), 1)
        self.assertIn("已接入", page.form_hint.text())
        self.assertEqual(page.key_edit.text(), "")
        self.assertEqual(page.api_count_label.text(), "· 1 个")
        self.assertEqual(page.api_rows[0].label, "DeepSeek Chat")
        self.assertIn(desktop_app.MASKED_KEY, page.api_rows[0].findChild(QLabel, "apiMeta").text())
        self.assertNotIn(TEST_KEY, self._all_label_texts(page))
        self.assertEqual(page.api_rows[0]._api_key, TEST_KEY)

        cfg = page.get_llm_config()
        self.assertIsNotNone(cfg)
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["model"], "deepseek-chat")
        self.assertEqual(cfg["api_base"], "https://api.deepseek.com/v1")
        self.assertEqual(cfg["api_key"], TEST_KEY)
        self.assertEqual(cfg["label"], "DeepSeek Chat")

        # 切换到千问 Chat 后，未接入对应 API 时返回 None
        page.model_combo.setCurrentIndex(1)
        self.assertIsNone(page.get_llm_config())
        page.api_model_combo.setCurrentIndex(1)
        page.key_edit.setText("sk-qwen-test-999")
        page.add_btn.click()
        self.assertEqual(len(page.api_rows), 2)
        self.assertEqual(page.api_rows[1].label, "千问 Chat")
        self.assertEqual(page.get_llm_config()["model"], "qwen-plus")

        # 删除后回到空态
        page._remove_api_row(page.api_rows[0])
        page._remove_api_row(page.api_rows[0])
        self.assertEqual(len(page.api_rows), 0)
        self.assertTrue(page.empty_label.isVisible())
        self.assertEqual(page.api_count_label.text(), "· 0 个")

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

    def test_upload_saves_file_to_folder_and_clear_removes(self):
        self.window.set_mode(1)
        page = self.window.upload_page
        self.assertTrue(page.file_row.isHidden())

        self.window.evaluate_btn.click()
        self.assertIn("请先选择", self.window.status_label.text())

        page.set_file(SAMPLE_DOC)
        self.app.processEvents()
        self.assertFalse(page.file_row.isHidden())
        self.assertEqual(page.file_name.text(), "样本文档_良好.txt")
        self.assertIn("已保存至 uploads/", page.file_meta.text())
        self.assertIn("已保存至 uploads/", self.window.status_label.text())
        saved = page.current_file
        self.assertIsNotNone(saved)
        self.assertTrue(os.path.isfile(saved))
        self.assertTrue(os.path.abspath(saved).startswith(os.path.abspath(self.upload_dir)))
        self.assertTrue(os.path.isfile(SAMPLE_DOC))

        # 非法格式不落盘且提示
        bad = os.path.join(self.upload_dir, "unsupported.md")
        with open(bad, "w", encoding="utf-8") as handle:
            handle.write("demo")
        page.clear_file()
        page.set_file(bad)
        self.app.processEvents()
        self.assertIn("上传失败", self.window.status_label.text())
        self.assertIsNone(page.current_file)

        # 再次上传后清除，保存副本同时删除
        page.set_file(SAMPLE_DOC)
        saved2 = page.current_file
        self.assertTrue(os.path.isfile(saved2))
        page.clear_file()
        self.assertFalse(os.path.isfile(saved2))
        self.assertTrue(page.file_row.isHidden())
        self.assertIsNone(page.current_file)

    def test_text_evaluate_success_shows_result_and_back(self):
        self._add_api()
        self.window.set_mode(0)
        sample_text = (
            "# 引言\n随着人工智能技术发展，文档质量评估需求持续增长。\n\n"
            "## 分析\n研究表明，自动化评估可以提升 30% 的审校效率。因此需要结合结构、语言与事实指标综合分析。\n\n"
            "## 结论\n综上，该方案具有明确应用价值，未来可进一步优化。"
        )
        self.window.text_page.editor.setPlainText(sample_text)

        captured = {}

        def fake_evaluate(doc, llm_config):
            captured["doc"] = doc
            captured["cfg"] = llm_config
            res = evaluate_heuristic(doc)
            res.engine = "llm"
            return res

        with mock.patch.object(desktop_app, "evaluate", side_effect=fake_evaluate):
            self.window.evaluate_btn.click()
            self.assertTrue(self._wait_until(lambda: self.window._view == "result"))

        self.assertEqual(captured["doc"].source_type, "text")
        self.assertTrue(captured["cfg"]["enabled"])
        self.assertEqual(captured["cfg"]["model"], "deepseek-chat")
        self.assertEqual(captured["cfg"]["api_key"], TEST_KEY)
        self.assertEqual(captured["cfg"]["label"], "DeepSeek Chat")

        result = self.window.result_page.result
        self.assertIsNotNone(result)
        self.assertEqual(len(result.dimensions), 6)
        self.assertAlmostEqual(self.window.result_page.score_ring.value, result.total_score)
        self.assertEqual(self.window.body_stack.currentIndex(), 2)
        self.assertEqual(self.window.title_label.text(), "评估报告")
        self.assertTrue(self.window.back_btn.isVisible())
        self.assertEqual(self.window.back_btn.text(), "返回修改")
        self.assertIn("DeepSeek Chat", self.window.result_page.engine_label.text())
        self.assertEqual(self.window.badge.text(), "引擎：DeepSeek Chat")
        self.assertTrue(self.window.evaluate_btn.isEnabled())
        self.assertEqual(self.window.evaluate_btn.text(), "开始评估")

        self.window.back_btn.click()
        self.app.processEvents()
        self.assertEqual(self.window._view, "workspace")
        self.assertEqual(self.window.body_stack.currentIndex(), 0)
        self.assertEqual(self.window.text_page.editor.toPlainText(), sample_text)
        self.assertEqual(self.window.badge.text(), "当前模型：DeepSeek Chat")

    def test_upload_evaluate_uses_saved_file(self):
        self._add_api()
        self.window.set_mode(1)
        self.window.upload_page.set_file(SAMPLE_DOC)
        saved_name = os.path.basename(self.window.upload_page.current_file)

        captured = {}

        def fake_evaluate(doc, llm_config):
            captured["doc"] = doc
            captured["cfg"] = llm_config
            res = evaluate_heuristic(doc)
            res.engine = "llm"
            return res

        with mock.patch.object(desktop_app, "evaluate", side_effect=fake_evaluate):
            self.window.evaluate_btn.click()
            self.assertTrue(self._wait_until(lambda: self.window._view == "result"))

        self.assertEqual(captured["doc"].source_type, "txt")
        self.assertEqual(captured["doc"].filename, saved_name)
        self.assertEqual(captured["cfg"]["model"], "deepseek-chat")
        self.assertEqual(self.window.result_page.result.document.filename, saved_name)

    def test_evaluate_failure_restores_button(self):
        self._add_api()
        self.window.text_page.editor.setPlainText("用于触发异常测试的文档内容。")
        with mock.patch.object(desktop_app, "evaluate", side_effect=RuntimeError("boom")):
            self.window.evaluate_btn.click()
            self.assertTrue(self._wait_until(lambda: "评估失败" in self.window.status_label.text()))
        self.assertIn("boom", self.window.status_label.text())
        self.assertTrue(self.window.evaluate_btn.isEnabled())
        self.assertEqual(self.window.evaluate_btn.text(), "开始评估")
        self.assertEqual(self.window._view, "workspace")

    def test_evaluate_without_matching_api_warns_after_switch_model(self):
        self._add_api(provider_index=0)
        page = self.window.settings_page
        page.model_combo.setCurrentIndex(1)
        self.window.set_mode(0)
        self.window.text_page.editor.setPlainText("千问模型未配置 API 时的提示测试。")
        self.window.evaluate_btn.click()
        self.assertIn("千问 Chat", self.window.status_label.text())
        self.assertIn("API Key", self.window.status_label.text())
        self.assertEqual(self.window._view, "workspace")


if __name__ == "__main__":
    unittest.main()
