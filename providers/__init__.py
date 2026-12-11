"""模型 provider：rules（預設，不用模型）／mock／groq／claude。"""
from .base import LLMProvider, ProviderError, RateLimitError
from .claude import DEFAULT_MODEL as CLAUDE_DEFAULT_MODEL
from .claude import EFFORTS as CLAUDE_EFFORTS
from .claude import ClaudeProvider
from .groq import GroqProvider
from .mock import MockProvider

__all__ = ["LLMProvider", "ProviderError", "RateLimitError", "GroqProvider", "MockProvider",
           "ClaudeProvider", "create_provider", "parse_model_spec"]

REASONING_EFFORTS = ("low", "medium", "high")


def parse_model_spec(spec):
    """把 "groq:openai/gpt-oss-120b" 拆成 ("groq", "openai/gpt-oss-120b")；沒有冒號則模型為空字串。"""
    provider, _, model = (spec or "").strip().partition(":")
    return provider.strip().lower(), model.strip()


def is_reasoning_model(model):
    return model.lower().startswith("openai/gpt-oss")


def create_provider(env):
    """依環境變數建立 provider。

    設定方式（擇一）：
      - MODEL=groq:openai/gpt-oss-120b 或 MODEL=claude:claude-opus-5-5（優先）
      - MODEL_PROVIDER=groq 搭配 GROQ_MODEL=...

    回傳 (provider, 模式說明)。provider 為 None 代表使用規則模式。
    設定不完整時不會丟例外，而是退回規則模式並說明原因。
    """
    spec = (env.get("MODEL") or "").strip()
    if spec:
        name, spec_model = parse_model_spec(spec)
    else:
        name, spec_model = (env.get("MODEL_PROVIDER") or "rules").strip().lower(), ""

    if name in ("", "rules", "rule"):
        return None, "規則模式（不使用模型）"
    if name == "mock":
        return MockProvider(), "mock 模式（固定假回應，不連網）"
    if name == "groq":
        api_key = (env.get("GROQ_API_KEY") or "").strip()
        model = spec_model or (env.get("GROQ_MODEL") or "").strip()
        if not api_key:
            return None, "未設定 GROQ_API_KEY，改用規則模式"
        if not model:
            return None, "未設定模型名稱（MODEL=groq:模型 或 GROQ_MODEL），改用規則模式"
        reasoning = is_reasoning_model(model)
        effort = (env.get("GROQ_REASONING_EFFORT") or ("low" if reasoning else "")).strip().lower()
        if effort and effort not in REASONING_EFFORTS:
            return None, "GROQ_REASONING_EFFORT 只能是 low、medium 或 high，改用規則模式"
        try:
            timeout = float(env.get("GROQ_TIMEOUT") or 20)
            max_requests = int(env.get("GROQ_MAX_REQUESTS") or 100)
            # 推理模型的思考過程也算輸出 token，上限需放寬
            max_tokens = int(env.get("GROQ_MAX_TOKENS") or (1024 if reasoning else 300))
        except ValueError:
            return None, "GROQ_TIMEOUT／GROQ_MAX_REQUESTS／GROQ_MAX_TOKENS 格式錯誤，改用規則模式"
        provider = GroqProvider(api_key=api_key, model=model, timeout=timeout,
                                max_requests=max_requests, max_tokens=max_tokens,
                                reasoning_effort=effort or None)
        extra = f"，推理強度 {effort}" if effort else ""
        return provider, f"Groq 模式（模型：{model}{extra}，本次啟動上限 {max_requests} 次請求）"
    if name in ("claude", "anthropic"):
        return _create_claude(env, spec_model)
    return None, "模型設定只能是 rules、mock、groq 或 claude，改用規則模式"


def _create_claude(env, spec_model, sdk=None):
    """MODEL=claude:模型名稱；未寫模型時用 CLAUDE_MODEL，再沒有則用預設模型。"""
    api_key = (env.get("ANTHROPIC_API_KEY") or "").strip()
    model = spec_model or (env.get("CLAUDE_MODEL") or "").strip() or CLAUDE_DEFAULT_MODEL
    if not api_key:
        return None, "未設定 ANTHROPIC_API_KEY，改用規則模式"
    effort = (env.get("CLAUDE_EFFORT") or "low").strip().lower()
    if effort not in CLAUDE_EFFORTS:
        return None, "CLAUDE_EFFORT 只能是 " + "、".join(CLAUDE_EFFORTS) + "，改用規則模式"
    try:
        timeout = float(env.get("CLAUDE_TIMEOUT") or 60)
        max_requests = int(env.get("CLAUDE_MAX_REQUESTS") or 100)
        max_tokens = int(env.get("CLAUDE_MAX_TOKENS") or 16000)
    except ValueError:
        return None, "CLAUDE_TIMEOUT／CLAUDE_MAX_REQUESTS／CLAUDE_MAX_TOKENS 格式錯誤，改用規則模式"
    try:
        provider = ClaudeProvider(api_key=api_key, model=model, timeout=timeout,
                                  max_requests=max_requests, max_tokens=max_tokens,
                                  effort=effort, sdk=sdk)
    except ProviderError as err:  # 例如沒安裝 anthropic 套件
        return None, f"{err}，改用規則模式"
    return provider, f"Claude 模式（模型：{model}，effort {effort}，本次啟動上限 {max_requests} 次請求）"
