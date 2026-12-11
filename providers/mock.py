"""Mock provider：固定回應、不連網，供測試與 UI 流程驗證。"""
from copy import deepcopy

from .base import LLMProvider


class MockProvider(LLMProvider):
    name = "mock"

    def __init__(self, responses=None, error=None):
        """responses：依序回傳的字串（最後一個會重複使用）；error：每次呼叫都丟出的例外。"""
        self.responses = list(responses) if responses else []
        self.error = error
        self.calls = []

    def generate(self, messages):
        self.calls.append(deepcopy(messages))
        if self.error is not None:
            raise self.error
        if self.responses:
            return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        return f"（mock 房東）你問「{last_user}」喔？這個嘛，房間真的很不錯啦。"
