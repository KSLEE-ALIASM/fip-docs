# dm_product_association_01 계약 (멤버스 상품 연관성)

출처: `docs/기능 요구 사항/상품연관성/전달용_상품 연관성-LPOINT_vol01_261205/` (2026-12-05, 12-07 보강). 계획: `docs/기능 요구 사항/상품연관성/개발계획_상품연관성_261208.md`.

Redshift `data_mart.product_association_01` → MySQL `dm_product_association_01` (queue-daemon `redshift_to_mysql`). 농심·LPOINT 는 Redshift database 와 MySQL 이 따로이고 소스는 같다.

| 역할 | 파일 |
|---|---|
| 쓰기 | `queue-daemon/analysis/members/asm_product_association.py`, `include/migration.py` |
| 읽기 | webserver `src/report_view__product_association.php`·`report_xlsx__product_association.php`·`webroot/js/report_view__product_association.js`, fip-llm 깨우기 가공데이터 |

## 컬럼

기존 16개(`report_id` … `comp_all_qnty_pct`)는 이름·순서·뜻을 바꾸지 않는다. 뒤에 8개를 **이 순서대로** 더한다. Redshift 컬럼 순서 = `cols_list` 순서 (어긋나면 값이 밀린다).

| 순서 | 컬럼 | Redshift | MySQL | 뜻 |
|---|---|---|---|---|
| 17 | `target_cnt` | bigint | bigint | 관심그룹 고객/장바구니 수 |
| 18 | `comp_cnt` | bigint | bigint | 연관그룹 고객/장바구니 수 |
| 19 | `all_cnt` | bigint | bigint | 전체 고객/장바구니 수 |
| 20 | `assoc_index` | double precision | double | 연관성 점수. 100 = 우연 수준 |
| 21 | `excess_cnt` | double precision | double | 추가 동반 수(함께 산 수 − 우연 기대 수). 음수 가능 |
| 22 | `co_rate` | double precision | double | 함께 담긴(산) 비율. 함께 산 수 ÷ 관심그룹 수 (저장 단위는 집계 SQL 기준) |
| 23 | `low_sample` | integer | tinyint | 함께 산 수(`cnt`) 30 미만 = 1 |
| 24 | `base_scope` | varchar | varchar(64) | `전체 거래` 또는 `상위그룹 구매 고객 · 장바구니` |

- 상위그룹을 설정한 리포트: `target_cnt` = 상위그룹도 산 관심그룹 수, `all_cnt` = 상위그룹을 산 수. `co_rate` 의 분모도 이 `target_cnt` 이다.
- `class_1` = `장바구니` / `고객` 값, `class_2` = 분류 단계. 값은 바꾸지 않는다.
- `relate_score`·`cnt_pct` 는 계속 채우지만 화면·엑셀에서 읽지 않는다.

## 옛 리포트 · 결과 0행
- 집계 수정 전 리포트는 새 컬럼 8개가 NULL 이다. 0 으로 바꾸지 않는다.
- 판정(화면·깨우기 공통, `report_id` 전체 행 기준)

| 결과 | 화면 안내 | 깨우기 고정 문장 (SQL·LLM 없음) |
|---|---|---|
| 행 0개 | `결과 행이 없음 — 설정 조건에서 함께 산 기록이 있는 연관그룹이 없거나 집계 적재가 실패했을 수 있음 · 분석 기간 · 관심그룹 · 상위그룹 설정 확인, 설정이 맞으면 재생성 필요` | `상품 연관성 — 결과 행이 없음(설정 조건에서 함께 산 기록이 있는 연관그룹이 없거나 집계 적재가 실패했을 수 있음 — 분석 기간 · 관심그룹 · 상위그룹 설정 확인, 설정이 맞으면 재생성 필요)` |
| 행은 있고 `assoc_index IS NOT NULL` 행 0개 (옛 리포트) | `재생성하면 새 연관성 점수가 계산됨` | `이 리포트는 연관성 점수 계산 방식이 바뀌기 전에 만든 리포트라 A·Bot 해석이 없음 — 같은 설정으로 리포트를 다시 만들면 해석이 나옴` |

- MySQL 적재 실패(아래 '반영')로 0행이 된 리포트도 같은 안내가 나온다. 그래서 두 문장에 적재 실패 가능성과 재생성을 적는다(vol01.2).
- 화면의 분류체계 Level 처음 값: `class_1='장바구니'`(화면 처음 기준)에 `cnt >= 30` 행이 있는 가장 위 단계. 없으면 행이 있는 가장 위 단계, 행이 하나도 없으면 상위그룹 유형별 기본값.

## 읽는 쪽 공통
- 판정 기준: 지수 120 이상 / 80 이하(화면에 보이는 정수 값으로 비교), `cnt` 30 미만은 판단 보류(색 없음).
- 깨우기 가공데이터는 `comp_cnt < all_cnt` 행만 읽는다(vol01.1). 연관그룹 수 = 전체 수인 행(상위그룹 자신)은 지수가 늘 100 이다. 결과 테이블·화면·엑셀에는 그대로 둔다.
- 반올림: 0.5 는 0 에서 먼 쪽(소수 6자리로 바꾼 뒤). 화면의 `assoc_index`·`excess_cnt` 표시도 같게 한다.

## 반영
- ALTER 는 `1. 리포트 개발/ddl_vol01_261204.sql`. Redshift ALTER 와 새 집계 코드는 같은 작업 시간에 반영한다(한쪽만 반영되면 생성 실패).
- **MySQL ALTER 가 빠지면 실패로 드러나지 않는다.** `set_bulk_data`(`queue-daemon/channel/mysql/mysql_connect.py`)가 MySQL 오류를 로그만 남겨 0행인 채 `status=2` 가 된다. 큐 재개 전에 두 MySQL 의 컬럼을 확인하고 시험 리포트는 MySQL 행 수까지 본다.
- MySQL ALTER 만 먼저 하는 것은 기존 동작에 영향이 없다.
- 화면·엑셀 코드가 MySQL ALTER 보다 먼저 나가면 `Unknown column` 으로 옛 리포트까지 화면·엑셀이 열리지 않는다.
- fip-llm 깨우기가 MySQL ALTER 보다 먼저 나가면 "다시 깨우기 필요" 문구만 남고 일정이 완료(`status=2`)돼 웹에서 다시 등록되지 않는다.
- fip-llm-qa 연결 해제가 fip-llm 깨우기보다 먼저 나가면 `llm_schedule` 이 `status=1` 에 남아 종합분석이 계속 기다린다.
