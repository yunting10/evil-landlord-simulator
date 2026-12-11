"""providers 離線測試：Groq 以假的 urlopen 模擬，絕不連網。"""
import io
import json
import logging
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from config import load_dotenv
from providers import (GroqProvider, MockProvider, ProviderError, RateLimitError,
                       create_provider, parse_model_spec)

FAKE_KEY = "gsk_test_FAKE_KEY_123"
MESSAGES = [{"role": "system", "content": "sys"}, {"role": "user", "content": "電費怎麼算"}]


class FakeResponse:
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def ok_payload(text="電費一度六塊啦。"):
    return {"choices": [{"message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 20}}


def http_error(code, body=None, headers=None):
    fp = io.BytesIO(json.dumps(body or {"error": {"message": "bad"}}).encode("utf-8"))
    return urllib.error.HTTPError("https://api.groq.com", code, "err", headers or {}, fp)


def make_provider(**kw):
    kw.setdefault("backoff", 0)
    return GroqProvider(api_key=FAKE_KEY, model="test-model", **kw)


URLOPEN = "providers.groq.urllib.request.urlopen"


def setUpModule():
    # 模擬錯誤時的重試警告是預期行為，測試輸出不顯示（assertLogs 仍可攔截）
    logging.getLogger("providers.groq").setLevel(logging.CRITICAL)


def tearDownModule():
    logging.getLogger("providers.groq").setLevel(logging.NOTSET)


class TestGroqProvider(unittest.TestCase):
    def test_success_builds_correct_request(self):
        provider = make_provider(timeout=5)
        with mock.patch(URLOPEN, return_value=FakeResponse(ok_payload())) as urlopen:
            text = provider.generate(MESSAGES)
        self.assertEqual(text, "電費一度六塊啦。")
        request = urlopen.call_args.args[0]
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 5)
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {FAKE_KEY}")
        body = json.loads(request.data)
        self.assertEqual(body["model"], "test-model")
        self.assertEqual(body["messages"], MESSAGES)
        self.assertEqual(provider.request_count, 1)
        self.assertEqual(provider.prompt_tokens, 50)
        self.assertEqual(provider.completion_tokens, 20)

    def test_logs_usage_without_key(self):
        provider = make_provider()
        with mock.patch(URLOPEN, return_value=FakeResponse(ok_payload())), \
                self.assertLogs("providers.groq", level="INFO") as logs:
            provider.generate(MESSAGES)
        joined = "\n".join(logs.output)
        self.assertIn("prompt_tokens=50", joined)
        self.assertNotIn(FAKE_KEY, joined)

    def test_repr_hides_key(self):
        self.assertNotIn(FAKE_KEY, repr(make_provider()))

    def test_rate_limit_429_no_retry(self):
        provider = make_provider(retries=3)
        err = http_error(429, headers={"retry-after": "7"})
        with mock.patch(URLOPEN, side_effect=err) as urlopen:
            with self.assertRaises(RateLimitError) as ctx:
                provider.generate(MESSAGES)
        self.assertEqual(urlopen.call_count, 1)
        self.assertIn("7 秒", str(ctx.exception))

    def test_server_error_retries_then_succeeds(self):
        provider = make_provider(retries=1)
        with mock.patch(URLOPEN, side_effect=[http_error(503), FakeResponse(ok_payload("好"))]) as urlopen:
            self.assertEqual(provider.generate(MESSAGES), "好")
        self.assertEqual(urlopen.call_count, 2)
        self.assertEqual(provider.request_count, 2)

    def test_server_error_gives_up_after_retries(self):
        provider = make_provider(retries=1)
        with mock.patch(URLOPEN, side_effect=http_error(500)) as urlopen:
            with self.assertRaises(ProviderError):
                provider.generate(MESSAGES)
        self.assertEqual(urlopen.call_count, 2)

    def test_auth_error_message_has_no_key(self):
        provider = make_provider()
        with mock.patch(URLOPEN, side_effect=http_error(401)):
            with self.assertRaises(ProviderError) as ctx:
                provider.generate(MESSAGES)
        self.assertIn("API Key", str(ctx.exception))
        self.assertNotIn(FAKE_KEY, str(ctx.exception))

    def test_bad_request_includes_server_message(self):
        provider = make_provider()
        err = http_error(400, body={"error": {"message": "model not found"}})
        with mock.patch(URLOPEN, side_effect=err):
            with self.assertRaises(ProviderError) as ctx:
                provider.generate(MESSAGES)
        self.assertIn("model not found", str(ctx.exception))

    def test_timeout_retries_then_fails(self):
        provider = make_provider(retries=1)
        with mock.patch(URLOPEN, side_effect=TimeoutError("timed out")) as urlopen:
            with self.assertRaises(ProviderError) as ctx:
                provider.generate(MESSAGES)
        self.assertEqual(urlopen.call_count, 2)
        self.assertIn("無法連線", str(ctx.exception))

    def test_unexpected_payload(self):
        provider = make_provider()
        with mock.patch(URLOPEN, return_value=FakeResponse({"oops": 1})):
            with self.assertRaises(ProviderError):
                provider.generate(MESSAGES)

    def test_local_request_cap(self):
        provider = make_provider(max_requests=2)
        with mock.patch(URLOPEN, return_value=FakeResponse(ok_payload())) as urlopen:
            provider.generate(MESSAGES)
            provider.generate(MESSAGES)
            with self.assertRaises(RateLimitError):
                provider.generate(MESSAGES)
        self.assertEqual(urlopen.call_count, 2)

    def test_reasoning_effort_in_payload_only_when_set(self):
        for effort, expected in [("low", "low"), (None, None)]:
            with self.subTest(effort=effort):
                provider = make_provider(reasoning_effort=effort)
                with mock.patch(URLOPEN, return_value=FakeResponse(ok_payload())) as urlopen:
                    provider.generate(MESSAGES)
                body = json.loads(urlopen.call_args.args[0].data)
                self.assertEqual(body.get("reasoning_effort"), expected)

    def test_empty_content_due_to_token_limit(self):
        payload = {"choices": [{"message": {"content": "", "reasoning": "思考中…"},
                                "finish_reason": "length"}], "usage": {}}
        provider = make_provider(max_tokens=50)
        with mock.patch(URLOPEN, return_value=FakeResponse(payload)):
            with self.assertRaises(ProviderError) as ctx:
                provider.generate(MESSAGES)
        self.assertIn("GROQ_MAX_TOKENS", str(ctx.exception))

    def test_reasoning_field_is_not_returned(self):
        payload = {"choices": [{"message": {"content": "押金兩個月啦", "reasoning": "內部思考"},
                                "finish_reason": "stop"}], "usage": {}}
        with mock.patch(URLOPEN, return_value=FakeResponse(payload)):
            self.assertEqual(make_provider().generate(MESSAGES), "押金兩個月啦")

    def test_requires_key_and_model(self):
        with self.assertRaises(ValueError):
            GroqProvider(api_key="", model="m")
        with self.assertRaises(ValueError):
            GroqProvider(api_key="k", model="")


class TestMockProvider(unittest.TestCase):
    def test_default_echo(self):
        provider = MockProvider()
        self.assertIn("電費怎麼算", provider.generate(MESSAGES))
        self.assertEqual(len(provider.calls), 1)

    def test_sequence_then_repeat_last(self):
        provider = MockProvider(responses=["一", "二"])
        self.assertEqual([provider.generate(MESSAGES) for _ in range(3)], ["一", "二", "二"])

    def test_error(self):
        with self.assertRaises(RateLimitError):
            MockProvider(error=RateLimitError("x")).generate(MESSAGES)


class TestCreateProvider(unittest.TestCase):
    def test_default_is_rules(self):
        provider, mode = create_provider({})
        self.assertIsNone(provider)
        self.assertIn("規則", mode)

    def test_mock(self):
        provider, _ = create_provider({"MODEL_PROVIDER": "mock"})
        self.assertIsInstance(provider, MockProvider)

    def test_groq_without_key_falls_back(self):
        provider, mode = create_provider({"MODEL_PROVIDER": "groq", "GROQ_MODEL": "m"})
        self.assertIsNone(provider)
        self.assertIn("GROQ_API_KEY", mode)

    def test_groq_without_model_falls_back(self):
        provider, mode = create_provider({"MODEL_PROVIDER": "groq", "GROQ_API_KEY": FAKE_KEY})
        self.assertIsNone(provider)
        self.assertIn("GROQ_MODEL", mode)

    def test_groq_configured(self):
        provider, mode = create_provider({
            "MODEL_PROVIDER": "GROQ", "GROQ_API_KEY": FAKE_KEY, "GROQ_MODEL": "m",
            "GROQ_TIMEOUT": "5", "GROQ_MAX_REQUESTS": "3"})
        self.assertIsInstance(provider, GroqProvider)
        self.assertEqual((provider.timeout, provider.max_requests), (5.0, 3))
        self.assertNotIn(FAKE_KEY, mode)

    def test_groq_bad_number_falls_back(self):
        provider, _ = create_provider({"MODEL_PROVIDER": "groq", "GROQ_API_KEY": FAKE_KEY,
                                       "GROQ_MODEL": "m", "GROQ_MAX_REQUESTS": "abc"})
        self.assertIsNone(provider)

    def test_parse_model_spec(self):
        self.assertEqual(parse_model_spec("groq:openai/gpt-oss-120b"), ("groq", "openai/gpt-oss-120b"))
        self.assertEqual(parse_model_spec(" GROQ : m "), ("groq", "m"))
        self.assertEqual(parse_model_spec("rules"), ("rules", ""))

    def test_model_spec_gpt_oss_defaults(self):
        provider, mode = create_provider({"MODEL": "groq:openai/gpt-oss-120b",
                                          "GROQ_API_KEY": FAKE_KEY})
        self.assertIsInstance(provider, GroqProvider)
        self.assertEqual(provider.model, "openai/gpt-oss-120b")
        self.assertEqual(provider.reasoning_effort, "low")
        self.assertEqual(provider.max_tokens, 1024)
        self.assertIn("openai/gpt-oss-120b", mode)

    def test_model_spec_overrides_old_settings(self):
        provider, _ = create_provider({"MODEL": "groq:openai/gpt-oss-120b", "MODEL_PROVIDER": "rules",
                                       "GROQ_MODEL": "other", "GROQ_API_KEY": FAKE_KEY})
        self.assertEqual(provider.model, "openai/gpt-oss-120b")

    def test_model_spec_rules_and_mock(self):
        self.assertIsNone(create_provider({"MODEL": "rules"})[0])
        self.assertIsInstance(create_provider({"MODEL": "mock"})[0], MockProvider)

    def test_non_reasoning_model_defaults(self):
        provider, _ = create_provider({"MODEL": "groq:llama-3.1-8b-instant", "GROQ_API_KEY": FAKE_KEY})
        self.assertIsNone(provider.reasoning_effort)
        self.assertEqual(provider.max_tokens, 300)

    def test_explicit_effort_and_tokens(self):
        provider, _ = create_provider({"MODEL": "groq:openai/gpt-oss-120b", "GROQ_API_KEY": FAKE_KEY,
                                       "GROQ_REASONING_EFFORT": "Medium", "GROQ_MAX_TOKENS": "2048"})
        self.assertEqual((provider.reasoning_effort, provider.max_tokens), ("medium", 2048))

    def test_bad_effort_falls_back(self):
        provider, mode = create_provider({"MODEL": "groq:openai/gpt-oss-120b", "GROQ_API_KEY": FAKE_KEY,
                                          "GROQ_REASONING_EFFORT": "max"})
        self.assertIsNone(provider)
        self.assertIn("GROQ_REASONING_EFFORT", mode)

    def test_unknown_provider_falls_back(self):
        provider, mode = create_provider({"MODEL_PROVIDER": "openai"})
        self.assertIsNone(provider)
        self.assertIn("規則", mode)


class TestLoadDotenv(unittest.TestCase):
    def test_parse_and_no_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("# 註解\nMODEL_PROVIDER=groq\nGROQ_MODEL=\"abc\"\n"
                            "export GROQ_TIMEOUT=9\nEXISTING=new\nbadline\n", encoding="utf-8")
            env = {"EXISTING": "old"}
            self.assertTrue(load_dotenv(path, env))
        self.assertEqual(env, {"MODEL_PROVIDER": "groq", "GROQ_MODEL": "abc",
                               "GROQ_TIMEOUT": "9", "EXISTING": "old"})

    def test_missing_file(self):
        env = {}
        self.assertFalse(load_dotenv("does-not-exist.env", env))
        self.assertEqual(env, {})


if __name__ == "__main__":
    unittest.main()
