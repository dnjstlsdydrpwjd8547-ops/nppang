import json

import pytest

from app.llm import LLMClient, LLMError, Metrics, client_from_env, parse_receipt
from app.receipt import ParsedItem

RECEIPT = "김치찌개 9,000\n제육볶음 10,000\n합계 19,000\n"
GOOD = json.dumps(
    {"items": [{"name": "김치찌개", "price": 9000}, {"name": "제육볶음", "price": 10000}], "total": 19000},
    ensure_ascii=False,
)
FAKE_KEY = "test-key-not-real"


class FakeResponse:
    def __init__(self, content=None, status_code=200):
        self.status_code = status_code
        self._content = content

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


class FakePost:
    """네트워크 대신 준비한 응답을 돌려준다. 예외 객체를 넣으면 그 예외를 던진다."""

    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, FakeResponse):
            return reply
        return FakeResponse(reply)


def client(*replies):
    post = FakePost(*replies)
    return LLMClient(api_key=FAKE_KEY, post=post, base_url="https://llm.example/v1", model="m"), post


def test_valid_reply_is_used():
    llm, post = client(GOOD)
    out = parse_receipt(RECEIPT, llm)
    assert out.source == "llm"
    assert out.result.items == [ParsedItem("김치찌개", 9000), ParsedItem("제육볶음", 10000)]
    assert len(post.calls) == 1


def test_reply_wrapped_in_code_fence_is_accepted():
    llm, _ = client(f"```json\n{GOOD}\n```")
    assert parse_receipt(RECEIPT, llm).source == "llm"


def test_retries_exactly_once_when_reply_is_not_json():
    # R9
    llm, post = client("죄송하지만 영수증을 읽어볼게요", GOOD)
    out = parse_receipt(RECEIPT, llm)
    assert len(post.calls) == 2
    assert out.source == "llm"


def test_falls_back_to_rules_after_two_bad_replies():
    # R9 + R10
    llm, post = client("not JSON", "still not JSON")
    out = parse_receipt(RECEIPT, llm)
    assert len(post.calls) == 2
    assert out.used_fallback is True
    assert out.source == "rules"
    assert out.result.items == [ParsedItem("김치찌개", 9000), ParsedItem("제육볶음", 10000)]


def test_wrong_json_shape_counts_as_a_bad_reply():
    llm, post = client('{"menu": []}', GOOD)
    assert parse_receipt(RECEIPT, llm).source == "llm"
    assert len(post.calls) == 2


def test_timeout_falls_back_without_retrying():
    # R10
    llm, post = client(TimeoutError("read timed out"))
    out = parse_receipt(RECEIPT, llm)
    assert len(post.calls) == 1
    assert out.used_fallback is True


def test_http_error_falls_back():
    llm, _ = client(FakeResponse(status_code=500))
    assert parse_receipt(RECEIPT, llm).used_fallback is True


def test_no_api_key_means_no_call_and_rules_are_used():
    # R10
    out = parse_receipt(RECEIPT, None)
    assert out.used_fallback is True
    assert out.result.items


def test_reply_where_every_item_is_invented_falls_back():
    # R10: 검증 후 남은 품목이 0개면 대체 파서
    invented = json.dumps({"items": [{"name": "탕수육", "price": 9000}]}, ensure_ascii=False)
    llm, _ = client(invented)
    out = parse_receipt(RECEIPT, llm)
    assert out.used_fallback is True
    assert out.discarded == [("탕수육", "not_in_receipt")]


def test_request_is_openai_compatible_and_sends_the_receipt():
    llm, post = client(GOOD)
    parse_receipt(RECEIPT, llm)
    call = post.calls[0]
    assert call["url"] == "https://llm.example/v1/chat/completions"
    assert call["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"
    assert call["json"]["model"] == "m"
    assert "김치찌개 9,000" in call["json"]["messages"][-1]["content"]
    assert call["timeout"]


def test_error_messages_never_contain_the_key():
    llm, _ = client(FakeResponse(status_code=401))
    with pytest.raises(LLMError) as err:
        llm.chat([{"role": "user", "content": "hi"}])
    assert FAKE_KEY not in str(err.value)


def test_metrics_count_calls_retries_discards_and_fallbacks():
    metrics = Metrics()
    invented = json.dumps({"items": [{"name": "탕수육", "price": 9000}]}, ensure_ascii=False)
    llm, _ = client("nope", invented)
    parse_receipt(RECEIPT, llm, metrics)
    assert metrics.counts == {
        "llm_calls": 2,
        "llm_bad_replies": 1,
        "llm_retries": 1,
        "items_discarded": 1,
        "fallbacks": 1,
    }


def test_client_from_env():
    assert client_from_env({}) is None
    assert client_from_env({"FACTCHAT_API_KEY": "  "}) is None
    llm = client_from_env({"FACTCHAT_API_KEY": FAKE_KEY, "FACTCHAT_MODEL": "x"})
    assert isinstance(llm, LLMClient)
    assert llm.model == "x"
