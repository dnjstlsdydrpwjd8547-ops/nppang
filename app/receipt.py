"""LLM이 뽑은 품목 검증과 규칙 기반 대체 파서. (순수 로직)

LLM이 무엇을 말하는지는 테스트할 수 없지만, 우리 코드가 그것을 어떻게 다루는지는 테스트할 수 있다.
- R6 품목 이름이 영수증 원문에 없으면 버린다 (not_in_receipt)
- R7 금액이 원문에 없는 숫자이거나 양의 정수가 아니면 버린다 (bad_price)
- R8 남은 품목 합계와 영수증 합계의 차이를 숨기지 않고 mismatch로 돌려준다
"""
import re
from dataclasses import dataclass, field

MAX_PRICE = 10_000_000
MAX_ITEMS = 50
MAX_NAME = 40
MIN_LLM_PRICE = 10
NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+|\d+")
MAX_DIGITS = 9  # 이보다 긴 숫자는 금액이 아니다 (int 변환 한도 4,300자리 보호)
TOTAL_WORDS = ("합계", "총액", "총금액", "결제금액", "받을금액", "청구금액")
SKIP_WORDS = ("부가세", "과세", "면세", "공급가", "카드", "승인", "거스름", "현금", "포인트", "잔액",
              "소계", "받은금액", "받은돈", "할인", "tel", "전화", "번호", "테이블", "사업자", "주문", "거래")
MIN_RULE_PRICE = 100  # 규칙 파서에서 100원 미만은 수량·번호로 본다
TIMES = re.compile(r"^(?P<head>.*?)\s*(?P<unit>\d{1,3}(?:,\d{3})+|\d{1,9})\s*[x×X*]\s*(?P<qty>\d{1,3})\s*$")


@dataclass(frozen=True)
class ParsedItem:
    name: str
    price: int


@dataclass
class ParseResult:
    items: list[ParsedItem] = field(default_factory=list)
    discarded: list[tuple[str, str]] = field(default_factory=list)
    stated_total: int | None = None

    @property
    def mismatch(self) -> int:
        """품목 합계 - 영수증 합계. 영수증 합계를 모르면 0."""
        if self.stated_total is None:
            return 0
        return sum(i.price for i in self.items) - self.stated_total


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def _numbers_in(text: str) -> set[int]:
    digits = (m.replace(",", "") for m in NUMBER.findall(text))
    return {int(d) for d in digits if len(d) <= MAX_DIGITS}


MAX_QTY = 99


def _line_amounts(line: str) -> set[int]:
    """그 줄의 숫자들 + (단가 × 수량). 수량은 99 이하인 숫자만 인정한다."""
    numbers = _numbers_in(line)
    products = {a * q for a in numbers for q in numbers if 1 < q <= MAX_QTY and a != q}
    return numbers | {p for p in products if p <= MAX_PRICE}


def _to_price(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    if isinstance(value, str):
        cleaned = value.strip().replace(",", "").removesuffix("원").strip()
        if not cleaned.isdecimal() or len(cleaned) > MAX_DIGITS:
            return None
        return int(cleaned)
    return None


def validate_llm_items(data, source: str) -> ParseResult:
    """LLM이 준 JSON을 검증한다. 모양 자체가 틀리면 ValueError (호출자가 재시도한다)."""
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("reply must be an object with an 'items' list")

    lines = [(_squash(line), _line_amounts(line)) for line in source.splitlines()]
    result = ParseResult()

    for raw in data["items"]:
        if not isinstance(raw, dict):
            result.discarded.append((str(raw)[:MAX_NAME], "malformed"))
            continue
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            result.discarded.append(("", "malformed"))
            continue
        name = name.strip()
        key = _squash(name)
        if any(word in key for word in TOTAL_WORDS + SKIP_WORDS):
            result.discarded.append((name[:MAX_NAME], "not_an_item"))
            continue
        same_name = [nums for text, nums in lines if key in text]
        if len(key) < 2 or len(name) > MAX_NAME or not same_name:
            result.discarded.append((name[:MAX_NAME], "not_in_receipt"))
            continue
        price = _to_price(raw.get("price"))
        # 금액은 그 이름이 적힌 줄에 있어야 한다 (다른 줄의 금액·날짜·수량 차단)
        if price is None or not MIN_LLM_PRICE <= price <= MAX_PRICE or not any(price in nums for nums in same_name):
            result.discarded.append((name, "bad_price"))
            continue
        if len(result.items) >= MAX_ITEMS:
            result.discarded.append((name, "too_many"))
            continue
        result.items.append(ParsedItem(name, price))

    numbers = _numbers_in(source)
    total = _to_price(data.get("total"))
    if total is not None and total > 0 and total in numbers:
        result.stated_total = total
    return result


def _is_number_token(token: str) -> bool:
    token = token.removesuffix("원")
    return bool(re.fullmatch(r"\d{1,3}(?:,\d{3})+|\d+", token)) and len(token.replace(",", "")) <= MAX_DIGITS


def parse_with_rules(source: str) -> ParseResult:
    """LLM 없이 '품목명 ... 금액' 형태의 줄을 읽는다."""
    result = ParseResult()
    for line in source.splitlines():
        times = TIMES.match(line.strip())
        if times:  # "콜라 1,000 x 2" → 콜라 2,000
            amount = int(times["unit"].replace(",", "")) * int(times["qty"])
            line = f"{times['head']} {amount}"
        tokens = line.split()
        while tokens and tokens[-1] == "원":
            tokens.pop()
        numbers: list[int] = []
        while tokens and _is_number_token(tokens[-1]):
            numbers.insert(0, int(tokens.pop().removesuffix("원").replace(",", "")))
        name = " ".join(tokens).strip()
        if not numbers or not name or not re.search(r"[가-힣A-Za-z]", name):
            continue
        price = numbers[-1]
        if any(word in _squash(name) for word in TOTAL_WORDS):
            result.stated_total = price
            continue
        if any(word in _squash(name) for word in SKIP_WORDS):
            continue
        if MIN_RULE_PRICE <= price <= MAX_PRICE and len(result.items) < MAX_ITEMS:
            result.items.append(ParsedItem(name, price))
    return result
