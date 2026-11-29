"""FastAPI 앱: 페이지, JSON API, /health, /ops."""
import os
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.codes import new_code, normalize_code
from app.db import Store
from app.llm import LLMClient, Metrics, client_from_env, parse_receipt
from app.settle import balances_from, min_transfers
from app.split import Item, split_bill

KST = timezone(timedelta(hours=9))
MAX_RECEIPT = 5000
MAX_MEMBERS = 20
MAX_NAME = 20
MAX_TITLE = 40
MAX_ITEMS = 50
MAX_PRICE = 10_000_000
MAX_BODY = 64 * 1024  # 영수증 5,000자(UTF-8 최대 15KB) + 품목 폼을 넉넉히 담는 크기

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.filters["won"] = lambda v: f"{v:,}원"


class BadInput(Exception):
    pass


def parse_members(text: str) -> list[str]:
    names = [n.strip() for n in re.split(r"[,\n]", text) if n.strip()]
    if not 2 <= len(names) <= MAX_MEMBERS:
        raise BadInput(f"멤버는 2~{MAX_MEMBERS}명이어야 합니다.")
    if len(set(names)) != len(names):
        raise BadInput("같은 이름이 두 번 있습니다.")
    if any(len(n) > MAX_NAME for n in names):
        raise BadInput(f"이름은 {MAX_NAME}자 이하여야 합니다.")
    return names


def room_summary(room: dict, bills: list[dict]) -> dict:
    members = room["members"]
    paid = {m: 0 for m in members}
    owed = {m: 0 for m in members}
    for bill in bills:
        items = [Item(i["name"], i["price"], i["consumers"]) for i in bill["items"]]
        shares = split_bill(items, members, bill["payer"])
        bill["shares"] = shares
        bill["total"] = sum(i.price for i in items)
        paid[bill["payer"]] += bill["total"]
        for m, v in shares.items():
            owed[m] += v
    balances = balances_from(paid, owed)
    transfers = [t.__dict__ for t in min_transfers(balances)]
    return {"paid": paid, "owed": owed, "balances": balances, "transfers": transfers}


def create_app(db_path=None, llm: LLMClient | None = None, version: str | None = None,
               clock=None, rng: random.Random | None = None,
               llm_daily_limit: int | None = None) -> FastAPI:
    db_path = db_path or os.environ.get("DB_PATH", "data/nbbang.db")
    version = version or os.environ.get("APP_VERSION", "dev")
    clock = clock or (lambda: datetime.now(KST))
    rng = rng or random.SystemRandom()
    if llm_daily_limit is None:
        llm_daily_limit = int(os.environ.get("LLM_DAILY_LIMIT", "200"))
    store = Store(db_path)

    app = FastAPI(title="N빵 정산기")

    @app.middleware("http")
    async def limit_body(request: Request, call_next):
        # 폼을 다 읽기 전에 크기부터 본다 (거대한 폼으로 메모리·CPU를 쓰게 하는 공격 차단)
        length = request.headers.get("content-length")
        if request.method == "POST" and (length is None or not length.isdigit() or int(length) > MAX_BODY):
            return JSONResponse({"detail": "request too large"}, status_code=413)
        return await call_next(request)

    def page(request: Request, name: str, status: int = 200, **ctx):
        return TEMPLATES.TemplateResponse(request, name, ctx, status_code=status)

    def error(request: Request, message: str, status: int = 400):
        return page(request, "error.html", status=status, message=message)

    def load_room(code: str) -> dict:
        room = store.get_room(code)
        if room is None:
            raise HTTPException(404, "정산방을 찾을 수 없습니다.")
        return room

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        return error(request, str(exc.detail), exc.status_code)

    # ---------- 페이지 ----------
    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return page(request, "home.html")

    @app.post("/rooms")
    async def create_room(request: Request):
        form = await request.form()
        name = str(form.get("name", "")).strip()[:MAX_TITLE] or "정산방"
        try:
            members = parse_members(str(form.get("members", "")))
        except BadInput as exc:
            return error(request, str(exc))
        code = new_code(rng)
        while store.code_exists(code):
            code = new_code(rng)
        store.create_room(code, name, members, clock().isoformat())
        return RedirectResponse(f"/r/{code}", status_code=303)

    @app.get("/join")
    def join(code: str = ""):
        normalized = normalize_code(code)
        if normalized is None or not store.code_exists(normalized):
            raise HTTPException(404, "그런 초대 코드는 없습니다.")
        return RedirectResponse(f"/r/{normalized}", status_code=303)

    @app.get("/r/{code}", response_class=HTMLResponse)
    def room_page(request: Request, code: str):
        room = load_room(code)
        bills = store.list_bills(code)
        return page(request, "room.html", room=room, bills=bills, s=room_summary(room, bills))

    @app.post("/r/{code}/parse", response_class=HTMLResponse)
    async def parse(request: Request, code: str):
        room = load_room(code)
        form = await request.form()
        payer = str(form.get("payer", ""))
        title = str(form.get("title", "")).strip()[:MAX_TITLE] or "결제"
        receipt = str(form.get("receipt", ""))
        if payer not in room["members"]:
            return error(request, "결제자를 골라 주세요.")
        if len(receipt) > MAX_RECEIPT:
            return error(request, f"영수증 텍스트는 {MAX_RECEIPT}자 이하여야 합니다.")
        metrics = Metrics()
        day_key = f"llm_calls:{clock().date().isoformat()}"
        under_cap = store.counts().get(day_key, 0) < llm_daily_limit
        outcome = parse_receipt(receipt, llm if under_cap else None, metrics) if receipt.strip() else None
        if llm is not None and not under_cap and outcome:
            metrics.incr("llm_daily_cap_hits")
        metrics.incr(day_key, metrics.counts.get("llm_calls", 0))
        store.add_counts(metrics.counts)
        rows = [{"name": i.name, "price": i.price} for i in outcome.result.items] if outcome else []
        rows += [{"name": "", "price": ""}] * 3
        return page(request, "review.html", room=room, payer=payer, title=title, rows=rows,
                    outcome=outcome)

    @app.post("/r/{code}/bills")
    async def save_bill(request: Request, code: str):
        room = load_room(code)
        form = await request.form()
        members = room["members"]
        payer = str(form.get("payer", ""))
        title = str(form.get("title", "")).strip()[:MAX_TITLE] or "결제"
        source = str(form.get("source")) if form.get("source") in ("llm", "rules") else "manual"
        try:
            if payer not in members:
                raise BadInput("결제자를 골라 주세요.")
            count = int(str(form.get("count", "0")))
            if not 0 < count <= MAX_ITEMS + 3:
                raise BadInput("품목 수가 올바르지 않습니다.")
            items = []
            for i in range(count):
                name = str(form.get(f"name_{i}", "")).strip()
                price_text = str(form.get(f"price_{i}", "")).replace(",", "").strip()
                if not name and not price_text:
                    continue
                if not name or len(name) > MAX_TITLE:
                    raise BadInput(f"{i + 1}번째 품목 이름을 확인해 주세요.")
                if not price_text.isdigit() or not 0 < int(price_text) <= MAX_PRICE:
                    raise BadInput(f"'{name}'의 금액은 1원 이상 정수여야 합니다.")
                eaters = list(dict.fromkeys(str(e) for e in form.getlist(f"eat_{i}")))
                if any(e not in members for e in eaters):
                    raise BadInput("정산방에 없는 사람이 있습니다.")
                if not eaters:
                    raise BadInput(f"'{name}'을(를) 먹은 사람을 한 명 이상 골라 주세요.")
                if set(eaters) == set(members):
                    eaters = []  # 전원 = 빈 목록으로 저장
                items.append((name, int(price_text), eaters))
            if not items:
                raise BadInput("품목을 하나 이상 입력해 주세요.")
            split_bill([Item(n, p, e) for n, p, e in items], members, payer)  # 최종 검증
        except (BadInput, ValueError) as exc:
            message = str(exc) if isinstance(exc, BadInput) else "입력값을 확인해 주세요."
            return error(request, message)
        store.add_bill(code, payer, title, source, items, clock().isoformat())
        return RedirectResponse(f"/r/{code}", status_code=303)

    @app.post("/r/{code}/bills/{bill_id}/delete")
    def delete_bill(code: str, bill_id: int):
        load_room(code)
        if not store.delete_bill(code, bill_id):
            raise HTTPException(404, "결제를 찾을 수 없습니다.")
        return RedirectResponse(f"/r/{code}", status_code=303)

    # ---------- JSON / 운영 ----------
    @app.get("/api/rooms/{code}/summary")
    def api_summary(code: str):
        room = load_room(code)
        bills = store.list_bills(code)
        s = room_summary(room, bills)
        return {"room": room, "bills": bills, **s}

    @app.get("/ops", response_class=HTMLResponse)
    def ops(request: Request):
        return page(request, "ops.html", counts=store.counts(), llm_enabled=llm is not None,
                    version=version)

    @app.get("/health")
    def health():
        try:
            schema = store.schema_version()
            db = "ok"
        except Exception:
            schema, db = None, "error"
        body = {
            "status": "ok" if db == "ok" else "error",
            "db": db,
            "llm": "enabled" if llm is not None else "disabled",
            "schema": schema,
            "version": version,
        }
        return JSONResponse(body, status_code=200 if db == "ok" else 503)

    return app


def create_default_app() -> FastAPI:
    """uvicorn app.main:create_default_app --factory 로 실행한다. 키는 환경 변수에서만 읽는다."""
    return create_app(llm=client_from_env())
