# dm_distribution_ns_01~05 계약 (닐슨 취급률 분석)

출처: `docs/기능 요구 사항/취급률/1. 리포트 개발/` 벤더 SQL vol01 · 적용안내 (2026-11-11). 계획: `docs/기능 요구 사항/취급률/취급률_리포트_개발계획.md`.
Redshift `data_mart_ns.distribution_ns_0X` → MySQL `dm_distribution_ns_0X` (queue-daemon `redshift_to_mysql`). 쓰는 곳: `queue-daemon/analysis/nielsen/asm_distribution.py`. 읽는 곳: webserver `report_view`/`report_xlsx`(닐슨 분기), fip-llm `report/nielsen/distribution.py`(가공데이터).

- `report_type = distribution`, `data_type = nielsen` **전용**이다 (members 없음).
- 메뉴: Report Setting → NIQ 마켓 데이터 → Module 1. 성과 분석.

## 공통 규칙
- 모든 테이블은 `report_id`로 구분한다. MySQL에는 `seq`(AUTO_INCREMENT PK), `rtime`(DEFAULT CURRENT_TIMESTAMP)가 있고 **INSERT 컬럼에서 제외**한다. Redshift 테이블에는 없다.
- **`seq` 순서는 의미 없다.** 읽는 쪽은 항상 `ORDER BY`를 명시한다 (01 `target_group, period_gb, de_dt` / 02 `mkey, de_dt` / 03 `target_group, channel, de_dt` / 04 `target_group, pair_no` / 05 `target_group, period_gb, m_de_dt`).
- 같은 `report_id`는 적재 전에 Redshift·MySQL 모두 삭제 후 넣고, 이관 후 건수를 비교해 다르면 오류(99)로 처리한다 (sales_comparison_ns와 같은 방식).
- Redshift DDL 컬럼 순서 = `getInsertQuery` `cols_list` 순서 = `DM_COLUMNS` 순서.
- MySQL 인덱스: 전 테이블 `report_id` 선두 + 위 정렬 컬럼. 문자열 길이는 Redshift 이상.
- 리포트 설정 기간 값은 **닐슨 집계월의 집계기간 시작 월요일 ~ 끝 일요일**이어야 한다 (예: 2025-10 집계월 = 2025-09-29 ~ 2025-10-26). 달력 월 1일~말일을 넘기면 끝 달 주가 잘리거나 다음 집계월 주가 섞인다. 변환은 webserver(및 리포트 빌더)가 맡는다.

## 배포 선행 조건 / 처리 방식
- **Redshift `data_mart_ns.distribution_ns_01~05`를 최초 1회 수동 생성**해야 한다 (`queue-daemon/analysis/nielsen/sql/distribution_ns.sql`의 `@ddl` 구간, `CREATE TABLE IF NOT EXISTS`). 코드는 `@ddl`을 실행하지 않으며, 테이블이 없으면 `insert_data_mart`가 RuntimeError → 99. 개발 Redshift는 2026-11-16 생성 완료, 운영은 별도 실행 필요.
- MySQL `dm_distribution_ns_01~05`는 첫 적재 시 `getInsertQuery`가 자동 생성한다.
- `worker.py`의 `except_report_type`(period 자동 설정 대상)에 **distribution을 넣지 않는다**. 넣으면 `period_aggregation_standard`/`channel` 키가 없어 KeyError가 난다.
- `redshift_to_mysql`은 Redshift 컬럼 순서대로 SELECT하므로 DDL 순서 = `cols_list` = `DM_COLUMNS` 순서가 어긋나면 안 된다 (asm이 적재 전에 `information_schema`로 대조해 어긋나면 99).
- 재실행은 같은 `report_id`의 Redshift·MySQL 결과를 먼저 삭제한다. 임시 테이블(`temp_ns.tmp_dist_*_<report_id>`)은 선삭제하지 않으므로, 비정상 종료로 남아 있으면 같은 `report_id` 재실행의 CREATE가 실패한다.
- 다른 프로젝트 배포 순서: fip-llm 플러그인(`report/nielsen/distribution.py`)을 webserver·빌더보다 먼저 배포한다. 플러그인이 없을 때 `llm_schedule`이 INSERT되면 fip-llm이 import 실패를 삼키고 상태를 갱신하지 않아 같은 행을 반복해서 집을 수 있다 (확인 필요).
- 알려진 기존 한계: `webserver/cron/delete_old_dm_data.php`의 MySQL 정리(`dm_distribution_%`)는 동작하지만 Redshift 정리는 `data_mart.<table>`을 대상으로 해 닐슨 `data_mart_ns`는 정리되지 않는다 (sales_comparison_ns 등 기존 닐슨 유형과 동일, 별도 이슈).

## 리포트 설정(settings) 규약
`allowed_roles_by_report['distribution']` (queue-daemon `include/config_json.py`):

| 구분 | 허용 role | 비고 |
|---|---|---|
| product | target, filter, compare | 상위그룹(compare) 1개 필수. 관심그룹 = 단품(pd) |
| property | target, filter | 관심그룹 = 브랜드(brand) |
| period | filter | **이전·이후 기간 2개 필수**, 겹침 금지. `period_aggregation_standard` 없음 |
| market | target, filter | 마켓 관심그룹 허용(마켓마다 따로) |
| region | filter | 지역 전체(r01)는 settings에 넣지 않는 규약 유지. 지역 구분 분석 불가 |

### validate_settings 가 오류(ValueError)로 막는 조건 — 이 경우 리포트는 99
1. 기간 필터 2개 아님 / 기간의 시작일·종료일 누락 / 상위그룹(`product.compare`) 1개 아님
2. 이전·이후 기간 겹침
3. **(9)** 마켓 관심그룹(`market.target`)인데 필터(`product.filter`·`property.filter`)의 단품(`pd`)·브랜드(`brand`)가 정확히 1개(`item_type`+`value` distinct)가 아니거나, 그 외 상품·속성 필터가 있음. (2026-11-17 원복: 11-16 완화를 되돌려 1개 필수·그 외 불가로 `validate_settings`가 막는다.)
4. **(10)** 상품 관심그룹(`product.target`, 단품 `pd`) 또는 속성 관심그룹(`property.target`, 브랜드 `brand`)인데 상품 필터(`product.filter`) 또는 속성 필터(`property.filter`)가 하나라도 있음. 즉 **단품·브랜드 관심그룹이면 상품·속성 필터 모두 불가**하다 (2026-11-17 사용자 결정, 11-16 완화를 대체).

> 화면(webserver)·빌더(fip-llm-qa)도 같은 규칙으로 막고 queue-daemon `validate_settings` 가 이중으로 막는다.
>
> 변경 이력: 2026-11-16 조건 9·10을 완화했다가, 2026-11-17 9를 원복(마켓 관심그룹이면 단품 또는 브랜드 필터 정확히 1개 필수, 그 외 상품·속성 필터 불가)하고 10을 재정의했다(단품·브랜드 관심그룹이면 상품·속성 필터 모두 불가, 교차 축 필터도 불가). 벤더 검증키트 경우 M(브랜드 관심그룹 + 팩타입 속성 필터)은 이 규칙에서 설정 불가이며, 개발 DB 의 테스트 report 14766 은 기존 DM 데이터로만 남는다.

### 오류로 막지 않고 SQL이 `dist_ok=0` + `dist_note`로 안내하는 조건 (판매 지표는 그대로)
지역 구분 분석 · 분류/제조사/그 밖 속성 관심그룹 · 묶음(group) 관심그룹 · 취급률 없는 마켓 구성(m02, m12, 마켓 묶음).
화면은 1~8번을 막는다 (필수 항목, m02·m12 제외·마켓 필터 1개, 마켓 관심그룹은 같은 색 그룹 안 split만, 상품 필터는 단품만·속성 필터는 브랜드만, 지역 고정, 관심그룹은 단품·브랜드·마켓만, group 불가, 기간은 월별 선택·전년/이전 동기/시작-종료일 기준만).

## 테이블
| 테이블 | 단위 | 컬럼 | 화면 |
|---|---|---|---|
| `_ns_01` | 관심 대상 × 기간(p0/p1) × 주 | report_id, target_group, target_display_nm, lev, dist_market, period_gb, de_dt, m_de_dt, wk_no, amt, qty, avg_price, amt_basis, qty_basis, dist_numeric, dist_wghtd, reach_m, rot_amt, rot_qty, dist_quality, dist_ok, dist_note, basis_note | 지표 1~8 |
| `_ns_02` | 비교 대상 기준선 (mkey × 주) | report_id, mkey, dist_market, lev, de_dt, n_ent, num_p25/50/75, w_p25/50/75, rot_amt_p25/50/75, rot_qty_p25/50/75 | 지표 3~6의 25/50/75% 점선 |
| `_ns_03` | 관심 대상 × 채널 × 주 | report_id, target_group, target_display_nm, channel, de_dt, amt, dist_wghtd | 지표 9 (리포트 마켓 m01·m11 + 단품/브랜드 관심그룹일 때만) |
| `_ns_04` | 관심 대상 × 짝(주/월) | report_id, target_group, target_display_nm, pair_no, pair_unit, m_de_dt_p0, de_dt_p0, m_de_dt_p1, de_dt_p1, amt_p0, amt_p1, eff_dist, eff_rot, eff_price, qty_p0, qty_p1, qeff_dist, qeff_rot, rule_gb | 지표 10 판매 변화 분해, 엑셀 별도 시트 |
| `_ns_05` | 관심 대상 × 기간 × 집계월 | report_id, target_group, target_display_nm, period_gb, m_de_dt, weeks, amt, qty, amt_basis, qty_basis, dist_numeric, dist_wghtd, dist_reach, dist_tdp, sales_stability, w_p25/50/75, n_ent, dist_ok, dw_p25/50/75, n_dw, q_p25/50/75 | 지표 11~14. `dw_*`·`n_dw`·`q_*`는 화면 미사용, **A·Bot 가공데이터 전용** |

## 값의 의미 (화면·가공데이터가 의존)
- `period_gb`: `p0` 이전(비교) 기간, `p1` 이후(분석) 기간.
- `lev`: 취급률 레벨 `pd`|`brand` (취급률 없으면 NULL). `dist_market`: 취급률 마켓 코드(m01, m03~m11).
- `dist_numeric`·`dist_wghtd`·`reach_m`·`dist_reach`: % (0~100). `dist_quality` = Wghtd ÷ Numeric.
- `rot_amt`/`rot_qty` = 판매액·판매량 ÷ Wghtd (**Wghtd 0.5% 미만 주는 NULL**). 브랜드는 브랜드 전체 판매(`amt_basis`/`qty_basis`) 기준이고 범위가 좁으면 `basis_note` = '이 브랜드 라면 전체 기준'.
- **NULL = 계산 불가/해당 없음**. 0과 구분해 선을 끊는다 (읽는 쪽에서 `round(NULL)`로 0을 만들지 않는다).
- `dist_ok=0` → 취급률 칸 NULL, 사유는 `dist_note`. 판매 지표(amt, qty, avg_price)는 유효.
- `_ns_02` `mkey`: `'ALL'` 또는 마켓 관심그룹의 `target_group`.
- `_ns_04` `pair_no` = 월 순번 × 10 + 주 순번 (월 단위 짝은 월 순번 × 10). `pair_unit` `w`|`m`. 두 기간 집계월 수가 다르면 분해하지 않는다(행 없음). `rule_gb`: 정상 · 취급률 0.5% 미만 · 판매량 0 · 판매액 0 판매량 있음.
- 취급률 원천(`source_data_ns.niq_dist_item_w/m`, `niq_dist_brand_w/m`)은 적재된 값만 쓴다. 더하거나 평균 내거나 다시 계산하지 않는다. 적재 최종일 이후 기간의 처리(2026-11-16 확인): 집계 SQL은 판매 주(`s`)를 기준으로 취급률을 LEFT JOIN만 하고 없는 값을 0으로 바꾸지 않는다. 따라서 미적재 주의 취급률은 NULL이다 (신상품 성과 비교의 R-1 같은 0% 표시 문제 없음). 현재 원천 4개 테이블과 판매(`dynamic_data_combine`) 모두 2026-09-27(월별 2026-09 집계월)까지 적재돼 있다.

## 건드리면 안 되는 값
- 컬럼명·순서: 벤더 가공데이터 SQL(`NIQ_취급률분석_2_가공데이터_vol01_261111.sql`), 검증키트가 그대로 읽는다. 바꾸면 계약·벤더 확인 먼저.
- `report_type='distribution'` 이름: queue-daemon 파일명(`asm_distribution.py`), fip-llm `report/nielsen/distribution.py`, webserver 파일명이 이름으로 연결된다.

## fip-llm 이 읽는 것 (2026-11-16)
- fip-llm `channel/mysql/fip_mysql_manager.py` 의 `getNiqDistributionSubData1~10` 이 `dm_distribution_ns_01~05` 만 `report_id` 로 다시 집계해 가공데이터-1~10 을 만든다 (벤더 SQL 원문 그대로, 원본·리포트 세팅 조건은 쓰지 않음). 컬럼명·의미가 바뀌면 이 쿼리와 `report/nielsen/distribution.py` 프롬프트를 함께 확인한다.
- `dw_*`·`n_dw`·`q_*`(결과-5)는 가공데이터 전용. 판정 기준값은 가공데이터-N 쿼리의 `bp` 단계에 모여 있고 바꿀 때는 요청자(벤더)와 협의한다.
- 조회 기준(전년 동기 대비 등)은 `report.settings` 에 저장되지 않고 기간 날짜만 저장된다. 깨우기 머리말의 조회 기준은 두 기간 관계로 추정한다 (이후 기간이 정확히 12개월이면 전년 동기 대비로 표기).
