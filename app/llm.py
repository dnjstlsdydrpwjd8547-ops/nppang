"""ChatKHU(OpenAI 호환) 호출과 대체 동작.

LLMClient는 네트워크 함수(post)를 주입받는다. 테스트는 가짜 post를 넣으므로 CI에 API 키가 필요 없다.
- R9  응답이 JSON이 아니거나 모양이 틀리면 딱 한 번만 재시도
- R10 키 없음 / 두 번 실패 / 네트워크 오류·타임아웃 / 검증 후 0개 → 규칙 기반 파서로 대체
"""
import json
import os
import re
from dataclasses import dataclass, field

from app.receipt import ParseResult, parse_with_rules, validate_llm_items

DEFAULT_BASE_URL = "https://factchat-cloud.mindlogic.ai/v1/gateway"
DEFAULT_MODEL = "gpt-5.4-mini"  # ChatKHU API Gateway 모델 목록에 있는 이름

SYSTEM_PROMPT = """너는 영수증 텍스트에서 품목을 뽑는 도구다. 아래 형식의 JSON만 출력한다. 설명은 쓰지 않는다.
{"items": [{"name": "<영수증에 적힌 품목명 그대로>", "price": <그 줄의 금액, 정수>}], "total": <합계 금액 정수 또는 null>}
규칙:
- name은 영수증에 적힌 글자를 그대로 복사한다. 번역하거나 고치지 않는다.
- 수량과 단가가 함께 있으면 price는 그 줄의 최종 금액(수량×단가)이다.
- 합계, 부가세, 카드 승인, 할인 안내 줄은 items에 넣지 않는다."""


class LLMError(Exception):
    """LLM 호출 실패. 메시지에 API 키를 넣지 않는다."""


class Metrics:
    """호출·실패·재시도·버린 품목·대체 횟수. 기본은 메모리, 앱에서는 DB에 저장한다."""

    def __init__(self):
        self.counts: dict[str, int] = {}

    def incr(self, name: str, n: int = 1) -> None:
        if n:
            self.counts[name] = self.counts.get(name, 0) + n


class LLMClient:
    def __init__(self, api_key: str, post=None, base_url: str = DEFAULT_BASE_URL,
                 model: str = DEFAULT_MODEL, timeout: float = 20):
        if post is None:
            import requests

            post = requests.post
        self._api_key = api_key
        self._post = post
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def chat(self, messages: list[dict]) -> str:
        try:
            resp = self._post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                json={"model": self.model, "messages": messages},  # gpt-5 계열은 temperature 변경을 받지 않는다
                timeout=self.timeout,
            )
        except Exception as exc:  # 타임아웃, 연결 오류 등
            raise LLMError(f"request failed: {type(exc).__name__}") from None
        if resp.status_code != 200:
            raise LLMError(f"HTTP {resp.status_code}")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except Exception:
            raise LLMError("unexpected response format") from None
        if not isinstance(content, str):
            raise LLMError("empty content")
        return content


def client_from_env(env=None) -> LLMClient | None:
    env = os.environ if env is None else env
    key = (env.get("FACTCHAT_API_KEY") or "").strip()
    if not key:
        return None
    return LLMClient(
        api_key=key,
        base_url=env.get("FACTCHAT_BASE_URL") or DEFAULT_BASE_URL,
        model=env.get("FACTCHAT_MODEL") or DEFAULT_MODEL,
    )


@dataclass
class ParseOutcome:
    result: ParseResult
    source: str  # "llm" | "rules"
    discarded: list[tuple[str, str]] = field(default_factory=list)

    @property
    def used_fallback(self) -> bool:
        return self.source == "rules"


def _loads(content: str):
    text = content.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
    if fenced:
        text = fenced.group(1)
    return json.loads(text)


def parse_receipt(text: str, llm: LLMClient | None, metrics: Metrics | None = None) -> ParseOutcome:
    metrics = metrics or Metrics()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"영수증:\n{text}"},
    ]
    discarded: list[tuple[str, str]] = []

    if llm is not None:
        for attempt in (1, 2):
            metrics.incr("llm_calls")
            try:
                content = llm.chat(messages)
            except LLMError:
                metrics.incr("llm_failures")
                break  # 네트워크 오류는 재시도하지 않고 바로 대체한다
            try:
                result = validate_llm_items(_loads(content), text)
            except ValueError:  # json.JSONDecodeError 포함
                metrics.incr("llm_bad_replies")
                if attempt == 1:
                    metrics.incr("llm_retries")
                    continue
                break
            discarded = result.discarded
            metrics.incr("items_discarded", len(discarded))
            if result.items:
                return ParseOutcome(result, "llm", discarded)
            break

    metrics.incr("fallbacks")
    return ParseOutcome(parse_with_rules(text), "rules", discarded)
