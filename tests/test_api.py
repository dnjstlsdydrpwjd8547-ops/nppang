"""웹 계층 테스트. 실제 LLM 대신 가짜 post를 넣고, DB는 임시 파일을 쓴다."""
import json
import random
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.llm import LLMClient
from app.main import create_app
from tests.test_llm import FakePost

KST = timezone(timedelta(hours=9))
NOW = datetime(2026, 11, 28, 19, 0, tzinfo=KST)
RECEIPT = "김치찌개 9,000\n제육볶음 10,000\n공깃밥 2,000\n합계 21,000\n"


def make_app(tmp_path, llm=None, seed=0):
    return create_app(
        db_path=tmp_path / "test.db",
        llm=llm,
        version="abc123",
        clock=lambda: NOW,
        rng=random.Random(seed),
    )


@pytest.fixture
def web(tmp_path):
    return TestClient(make_app(tmp_path))


def create_room(web, members="민수, 지영, 현우", name="금요일 저녁"):
    resp = web.post("/rooms", data={"name": name, "members": members}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    return resp.headers["location"].rsplit("/", 1)[-1]


def save_bill(web, code, payer, items, title="저녁"):
    """eaters가 []이면 화면의 기본값처럼 전원을 체크해서 보낸다."""
    everyone = web.get(f"/api/rooms/{code}/summary").json()["room"]["members"]
    data = {"payer": payer, "title": title, "count": str(len(items))}
    for i, (name, price, eaters) in enumerate(items):
        eaters = eaters or (everyone if name else [])
        data[f"name_{i}"] = name
        data[f"price_{i}"] = str(price)
        data[f"eat_{i}"] = eaters
    return web.post(f"/r/{code}/bills", data=data, follow_redirects=False)


def summary(web, code):
    resp = web.get(f"/api/rooms/{code}/summary")
    assert resp.status_code == 200
    return resp.json()


# ---------- 정산방 ----------

def test_create_room_and_open_it(web):
    code = create_room(web)
    page = web.get(f"/r/{code}")
    assert page.status_code == 200
    assert "금요일 저녁" in page.text and "현우" in page.text


@pytest.mark.parametrize("members", ["민수", "민수, 민수", "민수, " + "가" * 21, ", ,"])
def test_bad_member_lists_are_rejected(web, members):
    resp = web.post("/rooms", data={"name": "x", "members": members}, follow_redirects=False)
    assert resp.status_code == 400


def test_join_with_sloppy_code(web):
    code = create_room(web)
    sloppy = f" {code[:4].lower()}-{code[4:].lower()} "
    resp = web.get("/join", params={"code": sloppy}, follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == f"/r/{code}"


def test_unknown_room_is_404(web):
    assert web.get("/r/ABCDEFGH").status_code == 404
    assert web.get("/join", params={"code": "zzzz"}, follow_redirects=False).status_code == 404


# ---------- 영수증 → 품목 ----------

def test_parse_without_llm_uses_rules_and_says_so(web):
    code = create_room(web)
    page = web.post(f"/r/{code}/parse", data={"payer": "민수", "title": "저녁", "receipt": RECEIPT})
    assert page.status_code == 200
    assert "김치찌개" in page.text and "제육볶음" in page.text
    assert "규칙 기반" in page.text


def test_parse_with_llm_shows_how_many_items_were_discarded(tmp_path):
    reply = json.dumps(
        {"items": [{"name": "김치찌개", "price": 9000}, {"name": "탕수육", "price": 15000}]},
        ensure_ascii=False,
    )
    llm = LLMClient(api_key="fake", post=FakePost(reply), base_url="https://llm.example/v1", model="m")
    web = TestClient(make_app(tmp_path, llm=llm))
    code = create_room(web)
    page = web.post(f"/r/{code}/parse", data={"payer": "민수", "title": "저녁", "receipt": RECEIPT})
    assert "김치찌개" in page.text
    assert "탕수육" not in page.text.split("버린 품목")[0]
    assert "1개" in page.text  # 버린 품목 수
    ops = web.get("/ops").text
    assert "items_discarded" in ops


def test_receipt_too_long_is_rejected(web):
    code = create_room(web)
    resp = web.post(f"/r/{code}/parse", data={"payer": "민수", "title": "x", "receipt": "가" * 5001})
    assert resp.status_code == 400


# ---------- 저장과 정산 ----------

def test_saved_bill_produces_exact_shares_and_transfers(web):
    code = create_room(web)
    resp = save_bill(web, code, "민수", [
        ("김치찌개", 9000, ["민수"]),
        ("제육볶음", 10000, ["지영", "현우"]),
        ("공깃밥", 2000, []),  # 빈 칸이면 전원
    ])
    assert resp.status_code == 303
    s = summary(web, code)
    assert s["paid"] == {"민수": 21000, "지영": 0, "현우": 0}
    # 지영·현우: 5,000 + 666.67 → 5,660 (10원 내림), 민수: 21,000 - 11,320 = 9,680
    assert s["owed"] == {"민수": 9680, "지영": 5660, "현우": 5660}
    assert sorted((t["sender"], t["receiver"]) for t in s["transfers"]) == [("지영", "민수"), ("현우", "민수")]


def test_several_bills_are_netted_together(web):
    code = create_room(web, members="A, B")
    save_bill(web, code, "A", [("고기", 40000, [])])
    save_bill(web, code, "B", [("커피", 10000, [])])
    s = summary(web, code)
    assert s["transfers"] == [{"sender": "B", "receiver": "A", "amount": 15000}]


def test_blank_rows_are_skipped_but_at_least_one_item_is_required(web):
    code = create_room(web)
    assert save_bill(web, code, "민수", [("", "", [])]).status_code == 400
    assert save_bill(web, code, "민수", [("떡볶이", 14000, []), ("", "", [])]).status_code == 303


@pytest.mark.parametrize("items, payer", [
    ([("떡볶이", 14000, ["모르는사람"])], "민수"),
    ([("떡볶이", 14000, [])], "모르는사람"),
    ([("떡볶이", "만사천", [])], "민수"),
    ([("떡볶이", -1, [])], "민수"),
])
def test_invalid_bills_are_rejected(web, items, payer):
    code = create_room(web)
    assert save_bill(web, code, payer, items).status_code == 400
    assert summary(web, code)["bills"] == []


def test_bill_can_be_deleted_only_from_its_own_room(web):
    a = create_room(web, members="A, B")
    b = create_room(web, members="C, D")
    save_bill(web, a, "A", [("고기", 40000, [])])
    bill_id = summary(web, a)["bills"][0]["id"]
    assert web.post(f"/r/{b}/bills/{bill_id}/delete", follow_redirects=False).status_code == 404
    assert len(summary(web, a)["bills"]) == 1
    assert web.post(f"/r/{a}/bills/{bill_id}/delete", follow_redirects=False).status_code == 303
    assert summary(web, a)["bills"] == []


# ---------- 운영 ----------

def test_data_survives_restart(tmp_path):
    web1 = TestClient(make_app(tmp_path, seed=1))
    code = create_room(web1)
    save_bill(web1, code, "민수", [("떡볶이", 14000, [])])
    web2 = TestClient(make_app(tmp_path, seed=2))  # 재배포 = 같은 DB 파일로 새 앱
    assert len(summary(web2, code)["bills"]) == 1


def test_health_reports_db_llm_and_version(web):
    body = web.get("/health").json()
    assert body == {"status": "ok", "db": "ok", "llm": "disabled", "schema": 1, "version": "abc123"}


def test_health_says_llm_enabled_when_key_is_set(tmp_path):
    llm = LLMClient(api_key="fake", post=FakePost(), base_url="https://llm.example/v1", model="m")
    assert TestClient(make_app(tmp_path, llm=llm)).get("/health").json()["llm"] == "enabled"


# ---------- 리뷰에서 나온 결함 (docs/REVIEW.md) ----------

def test_repeated_eater_is_not_treated_as_everyone(web):
    # C2: 3명 방에서 [B, B, C]를 보내면 전원으로 저장되던 버그
    code = create_room(web, members="A, B, C")
    save_bill(web, code, "A", [("치킨", 900, ["B", "B", "C"])])
    assert summary(web, code)["owed"] == {"A": 0, "B": 450, "C": 450}


def test_item_with_nobody_checked_is_rejected(web):
    # C8: 전부 체크 해제하면 '전원'이 아니라 오류여야 한다
    code = create_room(web)
    data = {"payer": "민수", "title": "x", "count": "1", "name_0": "치킨", "price_0": "9000"}
    assert web.post(f"/r/{code}/bills", data=data, follow_redirects=False).status_code == 400


def test_count_sent_as_file_is_400_not_500(web):
    # S7
    code = create_room(web)
    resp = web.post(f"/r/{code}/bills", data={"payer": "민수"}, files={"count": ("c.txt", b"1")},
                    follow_redirects=False)
    assert resp.status_code == 400


def test_oversized_request_body_is_rejected_before_parsing(web):
    # S1: 20MB 폼도 끝까지 읽어 메모리를 쓰던 문제
    code = create_room(web)
    resp = web.post(f"/r/{code}/parse", data={"payer": "민수", "receipt": "가" * 200_000})
    assert resp.status_code == 413


def test_llm_calls_are_capped_per_day(tmp_path):
    # S2: 누구나 /parse를 반복해 유료 API를 소모할 수 있던 문제 → 하루 한도 후 규칙 파서
    reply = json.dumps({"items": [{"name": "김치찌개", "price": 9000}]}, ensure_ascii=False)
    post = FakePost(*[reply] * 5)
    llm = LLMClient(api_key="fake", post=post, base_url="https://llm.example/v1", model="m")
    web = TestClient(create_app(db_path=tmp_path / "t.db", llm=llm, version="v", clock=lambda: NOW,
                                rng=random.Random(0), llm_daily_limit=3))
    code = create_room(web)
    pages = [web.post(f"/r/{code}/parse", data={"payer": "민수", "receipt": RECEIPT}).text for _ in range(5)]
    assert len(post.calls) == 3
    assert "규칙 기반" in pages[-1]
