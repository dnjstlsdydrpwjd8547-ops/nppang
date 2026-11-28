"""ChatKHU(OpenAI 호환) 호출. 네트워크 함수(post)를 주입받는다."""
from collections import Counter
from dataclasses import dataclass


class LLMError(Exception):
    pass


class Metrics:
    def __init__(self):
        self.counts: dict[str, int] = {}

    def incr(self, name: str, n: int = 1) -> None:
        raise NotImplementedError


class LLMClient:
    def __init__(self, api_key, post=None, base_url="", model="", timeout=20):
        raise NotImplementedError

    def chat(self, messages) -> str:
        raise NotImplementedError


def client_from_env(env):
    raise NotImplementedError


def parse_receipt(text, llm, metrics=None):
    raise NotImplementedError
