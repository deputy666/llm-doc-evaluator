# -*- coding: utf-8 -*-
"""本地模型配置存储测试：DPAPI 加密、无明文 Key、原子读写、损坏容错。"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core.model_store import (  # noqa: E402
    ModelConfigError,
    ModelStore,
    default_config_path,
    protect_secret,
    unprotect_secret,
)


class TestModelStore(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="model_store_test_")
        self.path = os.path.join(self.tmp_dir, "config.json")
        self.store = ModelStore(self.path)

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_dpapi_roundtrip(self):
        secret = "sk-roundtrip-secret-测试"
        token = protect_secret(secret)
        self.assertNotIn(secret, token)
        self.assertEqual(unprotect_secret(token), secret)
        with self.assertRaises(ModelConfigError):
            protect_secret("")
        with self.assertRaises(ModelConfigError):
            unprotect_secret("not-base64!!!")

    def test_save_load_encrypts_key_and_keeps_plaintext_absent(self):
        entries = [
            {"id": "a", "model": "model-a", "api_base": "https://a.example/v1", "api_key": "sk-aaa-111"},
            {"id": "b", "model": "model-b", "api_base": "http://127.0.0.1:9000/v1", "api_key": "sk-bbb-222"},
        ]
        self.store.save(entries, "b")
        self.assertTrue(os.path.isfile(self.path))
        with open(self.path, "r", encoding="utf-8") as handle:
            raw = handle.read()
        self.assertNotIn("sk-aaa-111", raw)
        self.assertNotIn("sk-bbb-222", raw)
        self.assertIn("api_key_enc", raw)
        data = json.loads(raw)
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["selected_id"], "b")
        self.assertEqual(len(data["entries"]), 2)

        loaded, selected = self.store.load()
        self.assertEqual(selected, "b")
        self.assertEqual(loaded, entries)

    def test_missing_and_corrupt_file_return_empty(self):
        self.assertEqual(self.store.load(), ([], None))
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{not valid json")
        self.assertEqual(self.store.load(), ([], None))

    def test_tampered_entry_is_skipped(self):
        entries = [
            {"id": "a", "model": "model-a", "api_base": "https://a.example/v1", "api_key": "sk-aaa-111"},
            {"id": "b", "model": "model-b", "api_base": "https://b.example/v1", "api_key": "sk-bbb-222"},
        ]
        self.store.save(entries, "a")
        with open(self.path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        data["entries"][0]["api_key_enc"] = "QUJDREVGRw=="  # 无效密文
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        loaded, selected = self.store.load()
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["id"], "b")
        self.assertEqual(loaded[0]["api_key"], "sk-bbb-222")
        self.assertEqual(selected, "b")

    def test_default_path_honors_appdata_env_override(self):
        with mock.patch.dict(os.environ, {"DOC_EVAL_CONFIG_DIR": self.tmp_dir}):
            self.assertEqual(default_config_path(), os.path.join(self.tmp_dir, "config.json"))
            self.assertEqual(ModelStore().path, os.path.join(self.tmp_dir, "config.json"))


if __name__ == "__main__":
    unittest.main()
