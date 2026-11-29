import pytest

from app.receipt import ParsedItem, parse_with_rules, validate_llm_items

RECEIPT = """\
[청년다방 경희대점]
2026-11-27 19:42
떡볶이 (중)          14,000
모둠튀김              6,000
아메리카노  2  4,500  9,000
----------------------------
합계                 29,000
부가세                2,636
카드승인         29,000
"""


# ---------- LLM 응답 검증 ----------

def test_valid_llm_items_are_kept():
    data = {
        "items": [
            {"name": "떡볶이 (중)", "price": 14000},
            {"name": "모둠튀김", "price": 6000},
            {"name": "아메리카노", "price": 9000},
        ],
        "total": 29000,
    }
    result = validate_llm_items(data, RECEIPT)
    assert result.items == [
        ParsedItem("떡볶이 (중)", 14000),
        ParsedItem("모둠튀김", 6000),
        ParsedItem("아메리카노", 9000),
    ]
    assert result.discarded == []
    assert result.stated_total == 29000
    assert result.mismatch == 0


def test_item_name_not_in_receipt_is_discarded():
    # R6: LLM이 지어낸 품목
    data = {"items": [{"name": "치즈볼", "price": 6000}, {"name": "모둠튀김", "price": 6000}]}
    result = validate_llm_items(data, RECEIPT)
    assert [i.name for i in result.items] == ["모둠튀김"]
    assert result.discarded == [("치즈볼", "not_in_receipt")]


def test_name_match_ignores_spaces():
    data = {"items": [{"name": "떡볶이(중)", "price": 14000}]}
    assert validate_llm_items(data, RECEIPT).items == [ParsedItem("떡볶이(중)", 14000)]


@pytest.mark.parametrize("price", [14500, 0, -6000, "abc", None, 6000.5, True])
def test_price_not_in_receipt_or_not_positive_integer_is_discarded(price):
    # R7
    data = {"items": [{"name": "모둠튀김", "price": price}]}
    result = validate_llm_items(data, RECEIPT)
    assert result.items == []
    assert result.discarded == [("모둠튀김", "bad_price")]


def test_price_given_as_string_with_commas_is_accepted():
    data = {"items": [{"name": "떡볶이", "price": "14,000"}]}
    assert validate_llm_items(data, RECEIPT).items == [ParsedItem("떡볶이", 14000)]


def test_mismatch_with_receipt_total_is_reported_not_hidden():
    # R8: 아메리카노가 빠지면 9,000원 모자란다는 것을 보여줘야 한다
    data = {
        "items": [{"name": "떡볶이", "price": 14000}, {"name": "모둠튀김", "price": 6000}],
        "total": 29000,
    }
    result = validate_llm_items(data, RECEIPT)
    assert result.mismatch == -9000


def test_total_not_in_receipt_is_ignored():
    data = {"items": [{"name": "떡볶이", "price": 14000}], "total": 99999}
    result = validate_llm_items(data, RECEIPT)
    assert result.stated_total is None
    assert result.mismatch == 0


@pytest.mark.parametrize("data", [None, [], "text", {"items": "x"}, {"no_items": []}])
def test_wrong_shape_raises(data):
    with pytest.raises(ValueError):
        validate_llm_items(data, RECEIPT)


def test_malformed_item_entries_are_discarded_not_crashing():
    data = {"items": ["떡볶이", {"price": 6000}, {"name": "", "price": 6000}]}
    result = validate_llm_items(data, RECEIPT)
    assert result.items == []
    assert len(result.discarded) == 3


# ---------- 규칙 기반 대체 파서 ----------

def test_rule_parser_reads_item_lines_and_total():
    result = parse_with_rules(RECEIPT)
    assert result.items == [
        ParsedItem("떡볶이 (중)", 14000),
        ParsedItem("모둠튀김", 6000),
        ParsedItem("아메리카노", 9000),  # 수량·단가가 있으면 마지막 숫자(금액)를 쓴다
    ]
    assert result.stated_total == 29000
    assert result.mismatch == 0


def test_rule_parser_skips_tax_card_and_date_lines():
    names = [i.name for i in parse_with_rules(RECEIPT).items]
    assert not any(k in n for n in names for k in ("부가세", "카드", "합계", "2026"))


def test_rule_parser_handles_won_suffix():
    result = parse_with_rules("김밥 3500원\n라면 4,000 원\n")
    assert result.items == [ParsedItem("김밥", 3500), ParsedItem("라면", 4000)]


def test_rule_parser_on_text_without_items_returns_nothing():
    result = parse_with_rules("오늘 즐거웠어요!\n")
    assert result.items == []
    assert result.stated_total is None


# ---------- 리뷰에서 나온 결함 (docs/REVIEW.md) ----------

def test_very_long_digit_run_does_not_crash():
    # C1: 4,300자리가 넘는 숫자를 int로 바꾸면 ValueError → 500
    text = "x " + "1" * 4400
    assert parse_with_rules(text).items == []
    assert validate_llm_items({"items": [{"name": "x", "price": 1}]}, text).items == []


def test_odd_unicode_price_discards_only_that_item():
    # C5: "²".isdigit()는 True지만 int("²")는 실패한다
    data = {"items": [{"name": "모둠튀김", "price": "²"}, {"name": "떡볶이", "price": 14000}]}
    result = validate_llm_items(data, RECEIPT)
    assert result.items == [ParsedItem("떡볶이", 14000)]
    assert result.discarded == [("모둠튀김", "bad_price")]


@pytest.mark.parametrize("line", [
    "소계 7,000", "받은금액 10,000", "할인 1,000", "TEL 02 555 1234",
    "테이블 3", "주문번호 0042", "사업자번호 123 45 67890",
])
def test_rule_parser_skips_non_item_lines(line):
    # C3: 머리말·꼬리말 줄이 품목이 되면 안 된다
    assert parse_with_rules(f"김밥 3,000\n{line}\n").items == [ParsedItem("김밥", 3000)]


def test_rule_parser_does_not_double_count_subtotal():
    result = parse_with_rules("김밥 3,000\n라면 4,000\n소계 7,000\n합계 7,000\n")
    assert sum(i.price for i in result.items) == 7000
    assert result.mismatch == 0


def test_rule_parser_reads_unit_price_times_quantity():
    assert parse_with_rules("콜라 1,000 x 2\n").items == [ParsedItem("콜라", 2000)]
    assert parse_with_rules("사이다 1,500×3\n").items == [ParsedItem("사이다", 4500)]


def test_rule_parser_ignores_tiny_amounts():
    # 100원 미만은 수량·번호일 가능성이 높다
    assert parse_with_rules("떡볶이 2\n").items == []


@pytest.mark.parametrize("item, reason", [
    ({"name": "1", "price": 2026}, "not_in_receipt"),        # 한 글자 이름 + 날짜 숫자
    ({"name": "모둠튀김", "price": 14000}, "bad_price"),      # 다른 줄의 금액
    ({"name": "아메리카노", "price": 2}, "bad_price"),        # 수량을 금액으로
    ({"name": "모둠튀김아메리카노", "price": 6000}, "not_in_receipt"),  # 줄을 넘나드는 이름
    ({"name": "합계", "price": 29000}, "not_an_item"),       # 합계 줄을 품목으로
    ({"name": "카드승인", "price": 29000}, "not_an_item"),
])
def test_llm_item_name_and_price_must_be_on_the_same_line(item, reason):
    # C4 / S6: 이름과 금액이 영수증의 같은 줄에 있어야 하고, 합계·결제 줄은 품목이 아니다
    result = validate_llm_items({"items": [item]}, RECEIPT)
    assert result.items == []
    assert result.discarded[0][1] == reason


def test_discarded_names_are_truncated():
    result = validate_llm_items({"items": [{"name": "가" * 500, "price": 1}]}, RECEIPT)
    assert len(result.discarded[0][0]) <= 40


def test_llm_line_total_of_unit_price_times_quantity_is_accepted():
    # 실제 모델 실행에서 발견: "삼각김밥 1,500 x 2"를 LLM이 3,000원으로 맞게 읽었는데
    # 줄에 3,000이라는 숫자가 없어서 bad_price로 버려졌다.
    text = "삼각김밥 1,500 x 2\n컵라면 1,800 x 3\n콜라 500ml 2,000\n합계 10,400\n"
    data = {"items": [{"name": "삼각김밥", "price": 3000}, {"name": "컵라면", "price": 5400},
                      {"name": "콜라 500ml", "price": 2000}], "total": 10400}
    result = validate_llm_items(data, text)
    assert result.discarded == []
    assert result.mismatch == 0


def test_product_of_unrelated_numbers_is_still_rejected():
    # 수량은 99 이하만 인정한다: 1,500 × 1,800 같은 곱은 금액이 아니다
    text = "삼각김밥 1,500 1,800\n"
    result = validate_llm_items({"items": [{"name": "삼각김밥", "price": 2_700_000}]}, text)
    assert result.discarded == [("삼각김밥", "bad_price")]
