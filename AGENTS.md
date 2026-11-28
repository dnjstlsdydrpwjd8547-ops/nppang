# AGENTS.md — N빵 정산기

이 파일은 코딩 에이전트(Codex / Claude Code)가 매 세션 시작 시 읽는 규칙이다.

## 서비스 한 줄 설명

영수증 텍스트를 붙여넣으면 LLM이 품목과 금액을 뽑고, 누가 무엇을 먹었는지 고르면
1원도 틀리지 않게 각자 몫을 계산해 송금 횟수를 줄인 목록(최대 n−1번)을 보여주는 정산 서비스.

## 개발 순서 (TDD)

1. 구현 전에 실패하는 테스트를 먼저 쓴다.
2. `python -m pytest -q`로 **기대한 이유로** 실패하는지 확인한다.
3. 테스트만 먼저 커밋한다: `test: ...`
4. 테스트를 통과시키는 최소한의 구현을 쓴다.
5. 전체 테스트가 통과하면 커밋한다: `feat: ...` 또는 `fix: ...`
6. 정리가 필요하면 테스트가 통과하는 상태에서만 고치고 `refactor: ...`로 커밋한다.

## 반드시 지킬 것

- 테스트는 실제 LLM이나 네트워크를 부르지 않는다. `LLMClient`에 가짜 `post`를 주입한다.
- 금액은 항상 정수(원)로 다룬다. 나눗셈은 `fractions.Fraction`으로 하고 마지막에만 반올림한다. `float` 금지.
- 현재 시각이 필요한 함수는 시각을 인자로 받는다. 순수 로직 안에서 `datetime.now()`를 부르지 않는다.
- API 키는 환경 변수 `FACTCHAT_API_KEY`로만 읽는다. 코드, 테스트, 문서 예시, 로그에 실제 키를 쓰지 않는다.
- LLM 응답은 그대로 믿지 않는다. `app/receipt.py`의 검증을 통과한 품목만 쓴다.
- 순수 로직(`split.py`, `settle.py`, `receipt.py`, `codes.py`)은 DB·네트워크·FastAPI를 import하지 않는다.
- `data/`, `.env`는 커밋하지 않는다.

## 구조

| 파일 | 역할 | 순수 로직 |
|---|---|---|
| `app/split.py` | 품목별 몫 계산, 10원 단위 처리 | O |
| `app/settle.py` | 잔액 → 송금 목록(최대 n−1번) | O |
| `app/receipt.py` | LLM 응답 검증, 정규식 대체 파서 | O |
| `app/codes.py` | 정산방 초대 코드 생성·정규화 | O |
| `app/llm.py` | ChatKHU 호출, 재시도, 대체 동작 | 네트워크 주입 |
| `app/db.py` | SQLite 저장소 | X |
| `app/main.py` | FastAPI 페이지·API·`/health` | X |

## 실행

```bash
pip install -r requirements-dev.txt
python -m pytest -q            # 오프라인에서도 통과해야 한다
uvicorn app.main:create_default_app --factory --reload
```
