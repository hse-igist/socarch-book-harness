import io
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401
from shared.llm import LLMError, SettingsError, chat, load_settings

S = {"base_url": "http://example.test/v1", "api_key": "k", "model": "m-1"}
ENV_KEYS = ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL")


class FakeResponse:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    """Отдаёт заранее заданные ответы по очереди и запоминает запросы."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, request, timeout):
        self.calls.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)


def http_error(code):
    return urllib.error.HTTPError("http://example.test", code, "err", {}, io.BytesIO(b""))


OK = {"model": "m-1-2026", "choices": [{"message": {"content": "ответ"}}]}


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.env = Path(self._tmp.name) / ".env"
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in ENV_KEYS:
            os.environ.pop(key, None)

    def test_missing_settings(self):
        self.env.write_text("LLM_API_KEY=k\n", encoding="utf-8")
        with self.assertRaises(SettingsError) as c:
            load_settings(self.env)
        self.assertIn("LLM_BASE_URL", str(c.exception))
        self.assertIn("LLM_MODEL", str(c.exception))
        self.assertIn(".env.example", str(c.exception))

    def test_missing_file(self):
        with self.assertRaises(SettingsError):
            load_settings(self.env)

    def test_reads_file(self):
        self.env.write_text('# комментарий\nLLM_BASE_URL=http://x/v1/\nLLM_API_KEY="k"\nLLM_MODEL=m\n', encoding="utf-8")
        self.assertEqual(load_settings(self.env), {"base_url": "http://x/v1", "api_key": "k", "model": "m"})

    def test_key_may_be_empty(self):
        self.env.write_text("LLM_BASE_URL=http://x/v1\nLLM_API_KEY=\nLLM_MODEL=m\n", encoding="utf-8")
        self.assertEqual(load_settings(self.env)["api_key"], "")

    def test_env_overrides_file(self):
        self.env.write_text("LLM_BASE_URL=http://x/v1\nLLM_MODEL=m\n", encoding="utf-8")
        os.environ["LLM_MODEL"] = "other"
        self.assertEqual(load_settings(self.env)["model"], "other")

    def test_env_file_with_bom(self):
        self.env.write_bytes(b"\xef\xbb\xbf" + "LLM_BASE_URL=https://x/v1\nLLM_MODEL=m\n".encode("utf-8"))
        self.assertEqual(load_settings(self.env)["base_url"], "https://x/v1")

    def test_base_url_without_scheme(self):
        self.env.write_text("LLM_BASE_URL=service.invalid/v1\nLLM_MODEL=m\n", encoding="utf-8")
        with self.assertRaises(SettingsError) as c:
            load_settings(self.env)
        self.assertIn("https://", str(c.exception))


class ChatTest(unittest.TestCase):
    def test_chat_request_shape(self):
        opener = FakeOpener(OK)
        out = chat([{"role": "user", "content": "x"}], settings=S, opener=opener)
        self.assertEqual(out["text"], "ответ")
        self.assertEqual(out["model"], "m-1-2026")
        req = opener.calls[0]
        self.assertTrue(req.full_url.endswith("/v1/chat/completions"))
        body = json.loads(req.data)
        self.assertEqual(body["temperature"], 0.0)
        self.assertEqual(body["model"], "m-1")
        self.assertEqual(body["messages"], [{"role": "user", "content": "x"}])
        self.assertEqual(req.get_header("Authorization"), "Bearer k")

    def test_no_auth_header_without_key(self):
        opener = FakeOpener(OK)
        chat([{"role": "user", "content": "x"}], settings=dict(S, api_key=""), opener=opener)
        self.assertIsNone(opener.calls[0].get_header("Authorization"))

    def test_retry_then_ok(self):
        opener, sleeps = FakeOpener(http_error(429), OK), []
        out = chat([{"role": "user", "content": "x"}], settings=S, opener=opener, sleep=sleeps.append)
        self.assertEqual(out["text"], "ответ")
        self.assertEqual(len(opener.calls), 2)
        self.assertEqual(sleeps, [2])

    def test_gives_up_after_three_attempts(self):
        opener, sleeps = FakeOpener(http_error(500), http_error(500), http_error(500)), []
        with self.assertRaises(LLMError):
            chat([{"role": "user", "content": "x"}], settings=S, opener=opener, sleep=sleeps.append)
        self.assertEqual(len(opener.calls), 3)
        self.assertEqual(sleeps, [2, 4])

    def test_client_error_is_not_retried(self):
        opener = FakeOpener(http_error(401))
        with self.assertRaises(LLMError) as c:
            chat([{"role": "user", "content": "x"}], settings=S, opener=opener, sleep=lambda s: None)
        self.assertEqual(len(opener.calls), 1)
        self.assertIn("401", str(c.exception))

    def test_network_error_is_retried(self):
        opener = FakeOpener(urllib.error.URLError("нет сети"), OK)
        out = chat([{"role": "user", "content": "x"}], settings=S, opener=opener, sleep=lambda s: None)
        self.assertEqual(out["text"], "ответ")

    def test_unexpected_response_shape(self):
        opener = FakeOpener({"oops": 1})
        with self.assertRaises(LLMError):
            chat([{"role": "user", "content": "x"}], settings=S, opener=opener, sleep=lambda s: None)

    def test_bad_url_is_llm_error_not_traceback(self):
        with self.assertRaises(LLMError):
            chat([{"role": "user", "content": "x"}], settings=dict(S, base_url="service.invalid/v1"),
                 opener=FakeOpener(OK), sleep=lambda s: None)


if __name__ == "__main__":
    unittest.main()
