# 🧾 N빵 정산기

영수증 텍스트를 붙여넣으면 LLM이 품목과 금액을 뽑고, 누가 무엇을 먹었는지 체크하면
**1원도 틀리지 않게** 각자 몫을 계산해 **송금 횟수를 줄인 목록(n명이면 최대 n−1번)**을 보여주는 정산 서비스입니다.

![정산방 화면](docs/img/room.png)

## 무엇이 불편했나

모임에서 한 사람이 결제하면 영수증을 보며 누가 뭘 먹었는지 따져 계산하고, 단톡방에 송금 목록을 올리는 일이
매번 반복됩니다. 1/N은 불공평하고, 품목별로 나누면 끝전이 맞지 않거나 송금이 여러 번 오갑니다.

## 기능

- 정산방 만들기 → 8자리 초대 코드 (헷갈리는 글자 0·O·1·I·L 없음, `abcd-efgh`처럼 입력해도 됨)
- 영수증 텍스트 → **LLM(ChatKHU)이 품목·금액 추출** → 원문과 대조해 통과한 품목만 표시, 버린 개수 표시
- 품목마다 먹은 사람 체크 (모두 체크 = 전원이 나눔)
- 여러 결제를 합쳐 **송금 목록(최대 n−1번)** 계산 (n명이면 최대 n−1번)
- LLM 키가 없거나 LLM이 실패해도 **규칙 기반 파서**로 계속 동작
- `/ops`: LLM 호출·재시도·버린 품목·대체 횟수 / `/health`: DB, LLM 설정, 배포된 커밋

## 실행

### 로컬 (Python 3.12)

```bash
pip install -r requirements-dev.txt
python -m pytest -q                                   # 네트워크 없이 통과
cp .env.example .env                                  # FACTCHAT_API_KEY 입력 (없어도 동작)
export $(grep -v '^#' .env | xargs)
uvicorn app.main:create_default_app --factory --reload
# http://127.0.0.1:8000
```

### Docker

```bash
cp .env.example .env
docker compose up --build
```

데이터는 `nbbang-data` 볼륨의 `/app/data/nbbang.db`(SQLite)에 저장되어 컨테이너를 바꿔도 남습니다.

### 환경 변수

| 이름 | 설명 | 기본값 |
|---|---|---|
| `FACTCHAT_API_KEY` | ChatKHU API 키. 없으면 규칙 기반 파서만 사용 | (없음) |
| `FACTCHAT_BASE_URL` | OpenAI 호환 엔드포인트 | `https://factchat-cloud.mindlogic.ai/v1/gateway` |
| `FACTCHAT_MODEL` | 사용할 모델 ID (ChatKHU → API Gateway → 모델·요금 탭) | `gpt-5.4-mini` |
| `LLM_DAILY_LIMIT` | 하루 LLM 호출 한도. 넘으면 규칙 기반 파서 사용 | `200` |
| `DB_PATH` | SQLite 파일 경로 | `data/nbbang.db` |
| `APP_VERSION` | `/health`에 표시할 커밋 (빌드 시 자동) | `dev` |

## 규칙과 테스트

| # | 규칙 (X이면 Y) | 테스트 |
|---|---|---|
| R1 | 한 결제의 몫을 모두 더하면 결제 총액과 정확히 같다 | `test_split.py` |
| R2 | 결제자가 아닌 사람은 10원 단위 내림, 끝전은 결제자 부담 | `test_split.py` |
| R3 | 먹은 사람을 지정하지 않은 품목은 전원이 나눈다 | `test_split.py` |
| R4 | 송금을 모두 하면 모든 잔액이 0 | `test_settle.py` |
| R5 | n명이면 송금은 최대 n−1번, 보내는 사람은 받지 않는다 | `test_settle.py` |
| R6 | LLM이 준 품목 이름이 영수증에 없으면 버린다 | `test_receipt.py` |
| R7 | LLM이 준 금액이 영수증에 없거나 양의 정수가 아니면 버린다 | `test_receipt.py` |
| R8 | 품목 합계가 영수증 합계와 다르면 차액을 표시한다 | `test_receipt.py` |
| R9 | LLM 응답이 JSON이 아니면 딱 한 번 재시도 | `test_llm.py` |
| R10 | 키 없음·두 번 실패·타임아웃·0개 → 규칙 기반 파서 | `test_llm.py` |
| R11 | 초대 코드는 헷갈리는 글자를 쓰지 않고, 입력을 정규화한다 | `test_codes.py` |

## 구조

```
app/
  split.py     # 순수 로직: 몫 계산
  settle.py    # 순수 로직: 송금 목록 (최대 n−1번)
  receipt.py   # 순수 로직: LLM 응답 검증, 규칙 기반 파서
  codes.py     # 순수 로직: 초대 코드
  llm.py       # ChatKHU 호출 (post 주입), 재시도, 대체, 지표
  db.py        # SQLite
  main.py      # FastAPI 페이지, JSON API, /health, /ops
tests/         # pytest (네트워크·실제 LLM 사용 안 함)
.github/workflows/ci.yml   # test → build → deploy(self-hosted) + /health 확인, 실패 시 되돌리기
```

## CI/CD

`push → test → build → deploy`. test가 실패하면 build와 deploy는 건너뜁니다.
PR에서는 test만 돌고, `main`에 merge되면 이미지를 Docker Hub에 올리고 self-hosted runner가 컨테이너를 교체합니다.
배포 후 `/health`의 `status`가 `ok`이고 `version`이 새 커밋과 같을 때까지 기다리며, 통과한 이미지에만
`nbbang:last-good` 태그를 붙입니다. 실패하면 그 태그로 되돌리고 되돌린 컨테이너의 `/health`도 확인합니다.
배포는 `concurrency`로 한 번에 하나만 돌고, 이미 더 새 커밋이 main에 있으면 오래된 배포는 건너뜁니다.

### 운영 시 주의

- runner는 Windows 또는 Linux 모두 됩니다. 단계는 `bash`로 돌기 때문에 Windows에서는 Git for Windows(Git Bash)가 PATH에 있어야 하고, Docker Desktop이 Linux 컨테이너 모드로 켜져 있어야 합니다.
- 공개 저장소라면 *Settings → Actions → General → Fork pull request workflows*에서
  "Require approval for all outside collaborators"를 켜 두세요. 포크 PR이 워크플로를 고쳐 self-hosted runner에서
  `docker inspect`로 키를 읽는 것을 막기 위해서입니다.
- 배포 서버에서 `docker compose`를 같이 띄우지 마세요(같은 포트·볼륨을 씁니다).

필요한 GitHub Secrets: `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `FACTCHAT_API_KEY`(deploy에서만 사용).
선택 Variables: `FACTCHAT_MODEL`, `FACTCHAT_BASE_URL`.
