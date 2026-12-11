"""Claude provider 離線測試：以假的 SDK 模組取代 anthropic，絕不連網，也不需要安裝 anthropic。"""
import logging
import unittest
from types import SimpleNamespace

from providers import ClaudeProvider, ProviderError, RateLimitError, create_provider
from providers import _create_claude
from providers.claude import FALLBACK_BETA, OPENING_USER_TURN, to_claude_format

FAKE_KEY = "sk-ant-test-FAKE_KEY_123"
MESSAGES = [{"role": "system", "content": "sys"},
            {"role": "assistant", "content": "很搶手喔"},
            {"role": "user", "content": "電費怎麼算"}]


class FakeAPIStatusError(Exception):
    status_code = 0

    def __init__(self, status_code=None):
        super().__init__("api error")
        if status_code is not None:
            self.status_code = status_code


class FakeRateLimitError(FakeAPIStatusError):
    status_code = 429


class FakeAuthenticationError(FakeAPIStatusError):
    status_code = 401


class FakePermissionDeniedError(FakeAPIStatusError):
    status_code = 403


class FakeNotFoundError(FakeAPIStatusError):
    status_code = 404


class FakeAPIConnectionError(Exception):
    pass


class FakeAPITimeoutError(FakeAPIConnectionError):
    pass


def make_response(text="電費一度六塊啦。", stop_reason="end_turn", input_tokens=50, output_tokens=20):
    content = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(content=content, stop_reason=stop_reason,
                           usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens))


class FakeMessages:
    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeClient:
    instances = []

    def __init__(self, **kwargs):
        self.init_kwargs = kwargs
        self.messages = FakeMessages([make_response()])
        self.beta = SimpleNamespace(messages=FakeMessages([make_response()]))
        FakeClient.instances.append(self)


FAKE_SDK = SimpleNamespace(
    Anthropic=FakeClient,
    RateLimitError=FakeRateLimitError,
    AuthenticationError=FakeAuthenticationError,
    PermissionDeniedError=FakePermissionDeniedError,
    NotFoundError=FakeNotFoundError,
    APIStatusError=FakeAPIStatusError,
    APIConnectionError=FakeAPIConnectionError,
)


def make_provider(model="claude-opus-5-5", outcomes=None, **kw):
    provider = ClaudeProvider(api_key=FAKE_KEY, model=model, sdk=FAKE_SDK, **kw)
    if outcomes is not None:
        endpoint = provider._client.beta.messages if provider.use_fallbacks else provider._client.messages
        endpoint.outcomes = list(outcomes)
    return provider


def setUpModule():
    logging.getLogger("providers.claude").setLevel(logging.CRITICAL)


def tearDownModule():
    logging.getLogger("providers.claude").setLevel(logging.NOTSET)


class TestToClaudeFormat(unittest.TestCase):
    def test_system_extracted_and_user_first(self):
        system, chat = to_claude_format(MESSAGES)
        self.assertEqual(system, "sys")
        self.assertEqual(chat[0], {"role": "user", "content": OPENING_USER_TURN})
        self.assertEqual([m["role"] for m in chat], ["user", "assistant", "user"])

    def test_already_user_first(self):
        _, chat = to_claude_format([{"role": "user", "content": "hi"}])
        self.assertEqual(chat, [{"role": "user", "content": "hi"}])


class TestClaudeProvider(unittest.TestCase):
    def test_success_request_shape_with_fallbacks(self):
        provider = make_provider(timeout=5, max_tokens=2000, effort="low")
        self.assertEqual(provider.generate(MESSAGES), "電費一度六塊啦。")
        client = provider._client
        self.assertEqual(client.init_kwargs, {"api_key": FAKE_KEY, "timeout": 5, "max_retries": 1})
        call = client.beta.messages.calls[0]
        self.assertEqual(call["model"], "claude-opus-5-5")
        self.assertEqual(call["max_tokens"], 2000)
        self.assertEqual(call["system"], "sys")
        self.assertEqual(call["output_config"], {"effort": "low"})
        self.assertEqual(call["betas"], [FALLBACK_BETA])
        self.assertEqual(call["fallbacks"], "default")
        self.assertNotIn("temperature", call)   # 新模型不接受 temperature
        self.assertNotIn("thinking", call)      # 不送 thinking，交給 effort 控制
        self.assertEqual(client.messages.calls, [])
        self.assertEqual((provider.input_tokens, provider.output_tokens), (50, 20))

    def test_model_without_fallback_uses_plain_endpoint(self):
        provider = make_provider(model="claude-haiku-5-5")
        provider.generate(MESSAGES)
        call = provider._client.messages.calls[0]
        self.assertNotIn("fallbacks", call)
        self.assertNotIn("betas", call)

    def test_logs_usage_without_key(self):
        provider = make_provider()
        with self.assertLogs("providers.claude", level="INFO") as logs:
            provider.generate(MESSAGES)
        joined = "\n".join(logs.output)
        self.assertIn("input_tokens=50", joined)
        self.assertNotIn(FAKE_KEY, joined)

    def test_repr_hides_key(self):
        self.assertNotIn(FAKE_KEY, repr(make_provider()))

    def test_rate_limit(self):
        provider = make_provider(outcomes=[FakeRateLimitError()])
        with self.assertRaises(RateLimitError):
            provider.generate(MESSAGES)

    def test_auth_error_has_no_key(self):
        provider = make_provider(outcomes=[FakeAuthenticationError()])
        with self.assertRaises(ProviderError) as ctx:
            provider.generate(MESSAGES)
        self.assertIn("ANTHROPIC_API_KEY", str(ctx.exception))
        self.assertNotIn(FAKE_KEY, str(ctx.exception))

    def test_not_found_model(self):
        provider = make_provider(outcomes=[FakeNotFoundError()])
        with self.assertRaises(ProviderError) as ctx:
            provider.generate(MESSAGES)
        self.assertIn("claude-opus-5-5", str(ctx.exception))

    def test_server_error(self):
        provider = make_provider(outcomes=[FakeAPIStatusError(529)])
        with self.assertRaises(ProviderError) as ctx:
            provider.generate(MESSAGES)
        self.assertIn("529", str(ctx.exception))

    def test_timeout(self):
        provider = make_provider(outcomes=[FakeAPITimeoutError()])
        with self.assertRaises(ProviderError) as ctx:
            provider.generate(MESSAGES)
        self.assertIn("無法連線", str(ctx.exception))

    def test_refusal(self):
        provider = make_provider(outcomes=[make_response(text="", stop_reason="refusal")])
        with self.assertRaises(ProviderError):
            provider.generate(MESSAGES)

    def test_empty_due_to_max_tokens(self):
        provider = make_provider(outcomes=[make_response(text="", stop_reason="max_tokens")])
        with self.assertRaises(ProviderError) as ctx:
            provider.generate(MESSAGES)
        self.assertIn("CLAUDE_MAX_TOKENS", str(ctx.exception))

    def test_local_request_cap(self):
        provider = make_provider(max_requests=2)
        provider.generate(MESSAGES)
        provider.generate(MESSAGES)
        with self.assertRaises(RateLimitError):
            provider.generate(MESSAGES)
        self.assertEqual(len(provider._client.beta.messages.calls), 2)

    def test_requires_key(self):
        with self.assertRaises(ValueError):
            ClaudeProvider(api_key="", sdk=FAKE_SDK)


class TestCreateClaude(unittest.TestCase):
    def test_without_key_falls_back(self):
        provider, mode = create_provider({"MODEL": "claude:claude-opus-5-5"})
        self.assertIsNone(provider)
        self.assertIn("ANTHROPIC_API_KEY", mode)

    def test_configured_with_fake_sdk(self):
        provider, mode = _create_claude({"ANTHROPIC_API_KEY": FAKE_KEY, "CLAUDE_EFFORT": "Medium",
                                         "CLAUDE_MAX_REQUESTS": "3"}, "", sdk=FAKE_SDK)
        self.assertIsInstance(provider, ClaudeProvider)
        self.assertEqual((provider.model, provider.effort, provider.max_requests),
                         ("claude-opus-5-5", "medium", 3))
        self.assertNotIn(FAKE_KEY, mode)

    def test_model_from_spec(self):
        provider, _ = _create_claude({"ANTHROPIC_API_KEY": FAKE_KEY}, "claude-sonnet-5-5", sdk=FAKE_SDK)
        self.assertEqual(provider.model, "claude-sonnet-5-5")

    def test_bad_effort_falls_back(self):
        provider, mode = _create_claude({"ANTHROPIC_API_KEY": FAKE_KEY, "CLAUDE_EFFORT": "huge"},
                                        "", sdk=FAKE_SDK)
        self.assertIsNone(provider)
        self.assertIn("CLAUDE_EFFORT", mode)

    def test_bad_number_falls_back(self):
        provider, _ = _create_claude({"ANTHROPIC_API_KEY": FAKE_KEY, "CLAUDE_MAX_TOKENS": "x"},
                                     "", sdk=FAKE_SDK)
        self.assertIsNone(provider)

    def test_missing_sdk_falls_back(self):
        from unittest import mock
        missing = ProviderError("尚未安裝 anthropic 套件")
        with mock.patch("providers.claude.load_sdk", side_effect=missing):
            provider, mode = create_provider({"MODEL": "claude", "ANTHROPIC_API_KEY": FAKE_KEY})
        self.assertIsNone(provider)
        self.assertIn("anthropic", mode)


if __name__ == "__main__":
    unittest.main()
