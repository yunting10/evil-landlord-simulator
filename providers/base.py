"""Provider 共用介面與錯誤類別。"""


class ProviderError(Exception):
    """可直接顯示給使用者的模型錯誤（訊息中不得包含密鑰）。"""


class RateLimitError(ProviderError):
    """達到服務端限流或本機設定的請求上限。"""


class LLMProvider:
    """所有模型 provider 的介面。

    generate() 接收 OpenAI 格式的 messages：[{"role": "system"|"user"|"assistant", "content": str}]，
    回傳模型產生的純文字；失敗時丟出 ProviderError。
    """

    name = "base"

    def generate(self, messages):
        raise NotImplementedError
