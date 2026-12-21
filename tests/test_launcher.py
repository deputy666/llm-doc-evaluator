# -*- coding: utf-8 -*-
"""launcher 产物检查：exe 必须是轻量原生启动器，不内嵌源码与运行时。"""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.join(ROOT, "文档评估系统.exe")
SRC = os.path.join(ROOT, "launcher.c")


class TestLauncher(unittest.TestCase):
    def test_exe_is_small_stub(self):
        self.assertTrue(os.path.isfile(EXE))
        size = os.path.getsize(EXE)
        self.assertLess(size, 100 * 1024, f"exe 过大（{size} 字节），疑似仍内嵌运行时")
        self.assertGreater(size, 1024)

    def test_exe_is_gui_subsystem_no_console(self):
        """PE OptionalHeader.Subsystem 必须为 2（WINDOWS_GUI），双击不弹控制台。"""
        import struct

        with open(EXE, "rb") as f:
            data = f.read()
        pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
        magic = struct.unpack_from("<H", data, pe_offset + 24)[0]
        self.assertEqual(magic, 0x20B)  # PE32+
        subsystem = struct.unpack_from("<H", data, pe_offset + 24 + 68)[0]
        self.assertEqual(subsystem, 2, "exe 应为 GUI 子系统，避免弹出黑色控制台窗口")

    def test_launcher_source_hides_console_child(self):
        with open(SRC, "r", encoding="utf-8") as f:
            code = f.read()
        self.assertIn("CREATE_NO_WINDOW", code)
        self.assertIn("pythonw.exe", code)
        self.assertIn("wWinMain", code)

    def test_exe_is_pe_binary(self):
        with open(EXE, "rb") as f:
            self.assertEqual(f.read(2), b"MZ")

    def test_launcher_source_delegates_to_folder_program(self):
        self.assertTrue(os.path.isfile(SRC))
        with open(SRC, "r", encoding="utf-8") as f:
            code = f.read()
        self.assertIn("launcher.py", code)
        self.assertIn("CreateProcessW", code)

    def test_launcher_entry_starts_ui_app_not_web(self):
        entry = os.path.join(ROOT, "launcher.py")
        with open(entry, "r", encoding="utf-8") as f:
            code = f.read()
        self.assertIn("ui.app", code)
        self.assertNotIn("webbrowser", code)
        self.assertNotIn("app.run", code)


if __name__ == "__main__":
    unittest.main()
