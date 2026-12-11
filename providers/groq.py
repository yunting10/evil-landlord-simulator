"""Groq provider：透過官方 OpenAI 相容端點呼叫，只用標準庫，不需額外套件。

只有在使用者設定 MODEL_PROVIDER=groq 並提供 GROQ_API_KEY 時才會被建立。
日誌只記錄請求次數、token 用量與耗時，絕不記錄密鑰或標頭。
"""
import json
import logging
import threading
import time
import urllib.error
import urllib.request

from .base import LLMProvider, ProviderError, RateLimitError

logger = logging.getLogger(__name__)

API_URL = "https://api.groq.com/openai/v1/chat/completions"
USER_AGENT = "landlord-simulator/0.2"


def _error_detail(err):
    """從 HTTPError 取出簡短錯誤說明（不含請求內容）。"""
    try:
        data = json.loads(err.read().decode("utf-8"))
        message = data.get("error", {}).get("message", "")
    except Exception:
        message = ""
    return (message or err.reason or "未知錯誤")[:200]


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self, api_key, model, timeout=20.0, max_requests=100, max_tokens=300,
                 temperature=0.7, retries=1, backoff=2.0, url=API_URL, reasoning_effort=None):
        if not api_key:
            raise ValueError("GROQ_API_KEY 未設定")
        if not model:
            raise ValueError("GROQ_MODEL 未設定")
        self._api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_requests = max_requests
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.retries = retries
        self.backoff = backoff
        self.url = url
        self.reasoning_effort = reasoning_effort  # 推理模型（如 gpt-oss）用：low / medium / high
        self.request_count = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self._lock = threading.Lock()

    def __repr__(self):
        return f"GroqProvider(model={self.model!r})"  # 不顯示密鑰

    def _reserve_request(self):
        with self._lock:
            if self.request_count >= self.max_requests:
                raise RateLimitError(
                    f"已達本次啟動的 Groq 請求上限（{self.max_requests} 次），"
                    "可調整 GROQ_MAX_REQUESTS 後重新啟動")
            self.request_count += 1
            return self.request_count

    def _post(self, body):
        request = urllib.request.Request(
            self.url, data=body, method="POST",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            })
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def generate(self, messages):
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_completion_tokens": self.max_tokens,
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        body = json.dumps(payload).encode("utf-8")

        data = None
        for attempt in range(self.retries + 1):
            number = self._reserve_request()
            start = time.monotonic()
            try:
                data = self._post(body)
                break
            except urllib.error.HTTPError as err:
                status = err.code
                if status == 429:
                    wait = err.headers.get("retry-after") if err.headers else None
                    hint = f"，約 {wait} 秒後可再試" if wait else ""
                    logger.warning("Groq 請求 #%d 被限流（429）", number)
                    raise RateLimitError(f"Groq 請求過於頻繁（429）{hint}") from None
                if status in (401, 403):
                    raise ProviderError(f"Groq 拒絕請求（HTTP {status}），請檢查 API Key 或帳戶權限") from None
                if status >= 500 and attempt < self.retries:
                    logger.warning("Groq 請求 #%d 伺服器錯誤（%d），稍後重試", number, status)
                    time.sleep(self.backoff * (attempt + 1))
                    continue
                raise ProviderError(f"Groq 請求失敗（HTTP {status}）：{_error_detail(err)}") from None
            except (urllib.error.URLError, TimeoutError, OSError) as err:
                reason = getattr(err, "reason", err)
                if attempt < self.retries:
                    logger.warning("Groq 請求 #%d 連線失敗（%s），稍後重試", number, reason)
                    time.sleep(self.backoff * (attempt + 1))
                    continue
                raise ProviderError(f"無法連線到 Groq（{reason}）") from None
            except json.JSONDecodeError:
                raise ProviderError("Groq 回應不是有效的 JSON") from None

        try:
            choice = data["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("Groq 回應格式不符預期") from None

        usage = data.get("usage") or {}
        with self._lock:
            self.prompt_tokens += usage.get("prompt_tokens", 0) or 0
            self.completion_tokens += usage.get("completion_tokens", 0) or 0
        logger.info("Groq 請求 #%d 完成：%.1f 秒，prompt_tokens=%s，completion_tokens=%s，累計 tokens=%d",
                    number, time.monotonic() - start, usage.get("prompt_tokens"),
                    usage.get("completion_tokens"), self.prompt_tokens + self.completion_tokens)
        if not text.strip() and choice.get("finish_reason") == "length":
            raise ProviderError(
                f"模型輸出達到 token 上限（{self.max_tokens}）而沒有產生回答，"
                "推理模型可調高 GROQ_MAX_TOKENS 或設 GROQ_REASONING_EFFORT=low")
        return text
