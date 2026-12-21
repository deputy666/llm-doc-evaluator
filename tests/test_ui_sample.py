# -*- coding: utf-8 -*-
"""PySide6 UI 样板测试：模式切换、输入状态、文件行、设置弹窗（不联网、不接评估内核）。"""

import importlib.util
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HAS_PYSIDE6 = importlib.util.find_spec("PySide6") is not None

if HAS_PYSIDE6:
    from PySide6.QtWidgets import QLabel  # noqa: E402

    import ui_sample  # noqa: E402


@unittest.skipUnless(HAS_PYSIDE6, "PySide6 未安装，跳过 UI 样板测试")
class TestUISample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui_sample.create_app([])

    def setUp(self):
        self.window = ui_sample.MainWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        if self.window._settings is not None:
            self.window._settings.close()
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_default_is_text_mode(self):
        self.assertEqual(self.window._mode, 0)
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertEqual(self.window.title_label.text(), "文本输入")
        self.assertEqual(self.window.mode_switch.mode(), 0)
        self.assertTrue(self.window.settings_btn.isVisible())

    def test_mode_switch_changes_page_and_title(self):
        self.window.set_mode(1)
        self.assertEqual(self.window._mode, 1)
        self.assertEqual(self.window.stack.currentIndex(), 1)
        self.assertEqual(self.window.title_label.text(), "上传文件")
        self.assertEqual(self.window.tip_chip.text(), "当前：上传文件")
        self.window.set_mode(0)
        self.assertEqual(self.window.stack.currentIndex(), 0)
        self.assertEqual(self.window.title_label.text(), "文本输入")

    def test_text_input_count_and_evaluate_feedback(self):
        editor = self.window.text_page.editor
        self.window.evaluate_btn.click()
        self.assertIn("请先输入", self.window.status_label.text())

        sample = "人工智能正在改变文档生产方式。"
        editor.setPlainText(sample)
        self.assertEqual(self.window.text_page.count_label.text(), f"{len(sample)} 字")

        self.window.evaluate_btn.click()
        self.assertIn("尚未接入", self.window.status_label.text())
        self.assertIn(str(len(sample)), self.window.status_label.text())

    def test_upload_mode_file_row(self):
        self.window.set_mode(1)
        page = self.window.upload_page
        self.assertTrue(page.file_row.isHidden())
        self.window.evaluate_btn.click()
        self.assertIn("请先选择", self.window.status_label.text())

        sample = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sample", "样本文档_良好.txt")
        page.set_file(sample)
        self.assertFalse(page.file_row.isHidden())
        self.assertEqual(page.file_name.text(), "样本文档_良好.txt")
        self.assertIn("TXT", page.file_meta.text())

        self.window.evaluate_btn.click()
        self.assertIn("尚未接入", self.window.status_label.text())

        page.clear_file()
        self.assertTrue(page.file_row.isHidden())
        self.assertIsNone(page.current_file)

    def test_settings_api_add_remove_mock(self):
        dialog = self.window.open_settings()
        self.app.processEvents()
        self.assertEqual(len(dialog.api_rows), 2)
        first_name = dialog.api_rows[0].findChild(QLabel, "apiName")
        self.assertEqual(first_name.text(), "OpenAI 默认")

        # 缺字段时提示
        dialog.add_btn.click()
        self.assertIn("请填写", dialog.form_hint.text())
        self.assertEqual(len(dialog.api_rows), 2)

        dialog.name_edit.setText("测试 API")
        dialog.base_edit.setText("https://api.example.com/v1")
        dialog.key_edit.setText("YOUR_API_KEY")
        dialog.add_btn.click()
        self.assertEqual(len(dialog.api_rows), 3)
        self.assertIn("已添加", dialog.form_hint.text())
        self.assertEqual(dialog.key_edit.text(), "")
        self.assertEqual(dialog.api_count_label.text(), "· 3 个")
        # 列表中只展示掩码，不回显输入
        added_meta = dialog.api_rows[-1].findChild(QLabel, "apiMeta")
        self.assertNotIn("YOUR_API_KEY", added_meta.text())

        dialog._remove_api_row(dialog.api_rows[0])
        self.assertEqual(len(dialog.api_rows), 2)
        self.assertIn("已移除", dialog.form_hint.text())

        dialog._remove_api_row(dialog.api_rows[0])
        dialog._remove_api_row(dialog.api_rows[0])
        self.assertEqual(len(dialog.api_rows), 0)
        self.assertTrue(dialog.empty_label.isVisible())
        self.assertEqual(dialog.api_count_label.text(), "· 0 个")


if __name__ == "__main__":
    unittest.main()
