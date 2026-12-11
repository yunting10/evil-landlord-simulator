"""Claude provider：透過官方 anthropic Python SDK 呼叫 Claude API（可選，預設不啟用）。

只有在 .env 設定 MODEL=claude:模型名稱 並提供 ANTHROPIC_API_KEY 時才會被建立。
anthropic 套件為選用相依：未安裝時 create_provider 會退回規則模式，不影響遊戲。
  安裝：python -m pip install -r requirements-claude.txt
日誌只記錄請求次數、token 用量與耗時，絕不記錄密鑰。
"""
import logging
import threading
import time

from .base import LLMProvider, ProviderError, RateLimitError

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# 這些模型支援伺服器端 refusal fallback（被安全分類器拒絕時，由 API 自動改用其他模型重跑）
FALLBACK_MODELS = ("claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5",
                   "claude-sonnet-5-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Claude API 第一則訊息必須是 user；房東開場白前面補一句情境敘述
OPENING_USER_TURN = "（租客走進房間，開始看屋）"


def load_sdk():
    """延遲匯入 anthropic；沒安裝時丟出可顯示的 ProviderError。"""
    try:
        import anthropic
    except ImportError:
        raise ProviderError(
            "尚未安裝 anthropic 套件，請執行 python -m pip install -r requirements-claude.txt") from None
    return anthropic


def to_claude_format(messages):
    """把 OpenAI 格式 messages 轉成 (system, messages)。

    system 訊息合併成頂層 system 字串；若對話以 assistant 開頭，前面補一則 user 情境敘述。
    """
    system_parts = [m["content"] for m in messages if m["role"] == "system"]
    chat = [{"role": m["role"], "content": m["content"]}
            for m in messages if m["role"] in ("user", "assistant")]
    if not chat or chat[0]["role"] != "user":
        chat.insert(0, {"role": "user", "content": OPENING_USER_TURN})
    return "\n\n".join(system_parts), chat


class ClaudeProvider(LLMProvider):
    name = "claude"

    def __init__(self, api_key, model=DEFAULT_MODEL, timeout=60.0, max_requests=100,
                 max_tokens=16000, effort="low", sdk=None):
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY 未設定")
        if not model:
            raise ValueError("Claude 模型名稱未設定")
        self.sdk = sdk or load_sdk()
        self.model = model
        self.timeout = timeout
        self.max_requests = max_requests
        self.max_tokens = max_tokens
        self.effort = effort
        self.use_fallbacks = model in FALLBACK_MODELS
        self.request_count = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self._lock = threading.Lock()
        # SDK 內建重試只留 1 次，避免 429 時連續消耗額度
        self._client = self.sdk.Anthropic(api_key=api_key, timeout=timeout, max_retries=1)

    def __repr__(self):
        return f"ClaudeProvider(model={self.model!r})"  # 不顯示密鑰

    def _reserve_request(self):
        with self._lock:
            if self.request_count >= self.max_requests:
                raise RateLimitError(
                    f"已達本次啟動的 Claude 請求上限（{self.max_requests} 次），"
                    "可調整 CLAUDE_MAX_REQUESTS 後重新啟動")
            self.request_count += 1
            return self.request_count

    def _request_kwargs(self, messages):
        system, chat = to_claude_format(messages)
        kwargs = {"model": self.model, "max_tokens": self.max_tokens, "messages": chat}
        if system:
            kwargs["system"] = system
        if self.effort:
            kwargs["output_config"] = {"effort": self.effort}
        return kwargs

    def generate(self, messages):
        kwargs = self._request_kwargs(messages)
        sdk = self.sdk
        number = self._reserve_request()
        start = time.monotonic()
        try:
            if self.use_fallbacks:
                response = self._client.beta.messages.create(
                    betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                response = self._client.messages.create(**kwargs)
        except sdk.RateLimitError:
            logger.warning("Claude 請求 #%d 被限流（429）", number)
            raise RateLimitError("Claude API 請求過於頻繁（429），請稍後再試") from None
        except (sdk.AuthenticationError, sdk.PermissionDeniedError) as err:
            raise ProviderError(
                f"Claude API 拒絕請求（HTTP {err.status_code}），請檢查 ANTHROPIC_API_KEY 或帳戶權限") from None
        except sdk.NotFoundError:
            raise ProviderError(f"找不到模型 {self.model}，請檢查 MODEL=claude:模型名稱") from None
        except sdk.APIStatusError as err:
            raise ProviderError(f"Claude API 請求失敗（HTTP {err.status_code}）") from None
        except sdk.APIConnectionError:  # 包含 APITimeoutError
            raise ProviderError("無法連線到 Claude API（連線失敗或逾時）") from None

        usage = getattr(response, "usage", None)
        with self._lock:
            self.input_tokens += getattr(usage, "input_tokens", 0) or 0
            self.output_tokens += getattr(usage, "output_tokens", 0) or 0
        logger.info("Claude 請求 #%d 完成：%.1f 秒，input_tokens=%s，output_tokens=%s，累計 tokens=%d",
                    number, time.monotonic() - start, getattr(usage, "input_tokens", None),
                    getattr(usage, "output_tokens", None), self.input_tokens + self.output_tokens)

        stop_reason = getattr(response, "stop_reason", None)
        if stop_reason == "refusal":
            raise ProviderError("Claude 拒絕回答這一句")
        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text")
        if not text.strip() and stop_reason == "max_tokens":
            raise ProviderError(
                f"模型輸出達到 token 上限（{self.max_tokens}）而沒有產生回答，可調高 CLAUDE_MAX_TOKENS")
        return text
