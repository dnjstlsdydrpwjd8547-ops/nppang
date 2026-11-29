# 서브에이전트 리뷰와 조치

> 에이전트에게: "서브에이전트 세 개로 이 프로젝트를 리뷰해줘. 파일은 수정하지 마. ① 정확성 ② 보안 ③ 배포.
> 각 지적은 파일과 줄, 실패 시나리오, 수정 방법을 포함하고, 직접 확인하지 못한 것은 '미확인'으로 표시해줘."

리뷰 시점: 테스트 77개 모두 통과. 그래도 세 리뷰어가 실제로 재현한 결함이 나왔다.
받아들인 지적은 **실패하는 테스트(`test:`) → 수정(`fix:`)** 순서로 `feature/review-fixes` 브랜치에 커밋했다.
테스트로 고정할 수 없는 배포 설정은 `fix:` 커밋 하나로 묶었다.

## 정확성 (C)

| # | 지적 (재현 여부) | 판단 | 조치 / 테스트 |
|---|---|---|---|
| C1 | 4,400자리 숫자가 든 영수증 → `int()` 한도 초과로 **HTTP 500** (재현) | 수용 | 숫자 토큰 9자리 제한. `test_very_long_digit_run_does_not_crash` |
| C2 | 3명 방에서 먹은 사람 `[B, B, C]` → 개수 비교로 **전원 부담으로 저장** (재현) | 수용 | 중복 제거 + 집합 비교. `test_repeated_eater_is_not_treated_as_everyone`, `test_duplicate_consumers_are_counted_once` |
| C3 | 규칙 파서가 `소계`, `받은금액`, `TEL 02 555 1234`, `주문번호 0042`를 품목으로 읽음, 소계 이중 계산 (재현) | 수용 | 제외 단어 추가, 100원 미만 제외, `단가 x 수량` 처리. `test_rule_parser_skips_non_item_lines` 외 3개 |
| C4 | LLM 검증이 이름·금액을 **영수증 전체**에서 따로 찾음 → `{"name":"1","price":2026}`(날짜), `합계`를 품목으로 통과 (재현) | 수용 | 이름과 금액이 **같은 줄**에 있어야 함, 2자 미만 거부, 합계·결제 줄은 `not_an_item`. `test_llm_item_name_and_price_must_be_on_the_same_line` (6가지) |
| C5 | 가격 `"²"` → `isdigit()` 통과 후 `int()` 실패 → 응답 전체 폐기 (재현) | 수용 | `isdecimal()`로 해당 품목만 `bad_price`. `test_odd_unicode_price_discards_only_that_item` |
| C6 | 송금 목록이 진짜 최소는 아님 (`{A:-5,B:-4,C:-1,D:6,E:4}` → 4번, 최적 3번) | 부분 수용 | 최소화는 NP-hard. 테스트가 보장하는 "최대 n−1번"으로 문서 표현을 고침 |
| C7 | 할인(음수) 줄을 입력할 방법이 없음 | 보류 | 합계 차액 경고로 드러남. 다음 기능으로 남김 |
| C8 | 모든 사람 체크 해제 → 빈 목록 = 전원으로 저장 | 수용 | 오류(400)로 처리. `test_item_with_nobody_checked_is_rejected` |
| C9 | `split_bill`이 `True`를 가격 1로 받음 | 수용 | `test_bool_price_is_rejected` |

## 보안 (S)

| # | 지적 | 판단 | 조치 / 테스트 |
|---|---|---|---|
| S1 | 폼 크기 제한 없음: 20MB POST 한 번에 11초·339MB (재현) | 수용 | Content-Length 64KB 초과 시 413. `test_oversized_request_body_is_rejected_before_parsing` |
| S2 | 누구나 `/parse`를 반복해 유료 LLM 사용량 소진 가능 (재현) | 수용 | 하루 호출 한도(`LLM_DAILY_LIMIT`), 넘으면 규칙 파서. `test_llm_calls_are_capped_per_day` |
| S3 | self-hosted runner에서 `docker inspect`로 키가 보임, 포크 PR이 워크플로를 바꿔 접근 가능 (미확인) | 부분 수용 | 배포는 push에서만, README에 포크 PR 승인 설정 안내 |
| S4 | 롤백 단계의 `docker logs`에 `/r/<초대코드>` 접근 로그가 찍혀 CI 로그로 노출 (미확인) | 수용 | `--no-access-log`, 로그 출력에서 `/r/` 줄 제거 |
| S5 | 초대 코드 무차별 대입에 제한 없음 (31⁸ ≈ 8.5×10¹¹) | 보류 | 과제 규모에서는 약 100일 소요. 레이트 리밋은 다음 과제로 |
| S6 | 프롬프트 인젝션으로 합계 줄을 품목으로 넣거나 금액을 바꿀 수 있음 | 수용 | C4와 같은 수정(같은 줄, 합계 줄 거부), 버린 이름 40자로 자름 |
| S7 | `count`를 파일로 보내면 `TypeError` → 500 (재현) | 수용 | `test_count_sent_as_file_is_400_not_500` |
| S8 | CSRF 확인 없음, `/ops` 공개 | 보류 | 방 코드를 알아야만 가능, `/ops`에는 키·코드 없음 |
| — | XSS, SQL 인젝션, 다른 방 결제 삭제 | 문제 없음 | 자동 이스케이프, 파라미터 바인딩, `room_code` 조건 확인 |

## 배포 (D)

| # | 지적 | 판단 | 조치 |
|---|---|---|---|
| D1 | `docker pull` 실패 시에도 롤백 단계가 **살아 있는 컨테이너를 지움** | 수용 | 교체 단계가 실행된 경우에만 롤백 |
| D2 | 이전 이미지가 root로 만든 볼륨이면 uid 1000 앱이 DB에 못 써서 재시작 반복 (재현: readonly database) | 수용 | 엔트리포인트에서 `chown` 후 `setpriv`로 권한 낮춤 |
| D3 | 연속 push 시 배포 순서가 뒤바뀔 수 있음 | 수용 | `concurrency`, main HEAD가 아니면 배포 건너뜀 |
| D4 | 롤백 대상이 "직전 컨테이너"라 그것도 고장 났을 수 있음 | 수용 | health 통과 이미지에만 `nbbang:last-good` 태그, 롤백 후 health 확인 |
| D5 | 포트 충돌 | 수용 | 첫 배포에서 HW3 컨테이너가 8000을 쓰고 있어 실제로 실패 → 호스트 포트 8006으로 변경 |
| D6 | compose 볼륨 이름이 `프로젝트_nbbang-data`로 달라짐 | 수용 | `name: nbbang-data` |
| D7 | `.env`가 없으면 compose 실패 | 수용 | `required: false` |
| D8 | `curl` 타임아웃 없음 | 수용 | `--max-time 3` |
| D10 | runner OS와 셸이 맞지 않으면 배포 스크립트 실패 | 수용 | 실제 runner가 Windows라 deploy를 PowerShell로 작성 (첫 배포에서 `bash`가 WSL로 잡혀 실패한 것을 확인 후 수정) |
| D13 | `app/__pycache__`가 이미지에 들어감 | 수용 | `**/__pycache__`, `.venv` |
| D15 | AGENTS.md 실행 명령이 틀림 (`app.main:app` 없음) | 수용 | `--factory` 명령으로 수정 |
| D9, D12 | HEALTHCHECK 미사용, 버전 고정 미흡 | 보류 | 동작에는 문제 없음 |

## 숫자

- 리뷰 전 테스트 77개 → 리뷰 후 103개
- 받아들인 지적 22개, 부분 수용 2개, 문서화 1개, 보류 5개
