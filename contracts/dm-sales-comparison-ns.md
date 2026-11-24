# dm_sales_comparison_ns_01~05 계약 (닐슨 신상품 성과 비교)

출처: `docs/신상품성과비교/1. 리포트 개발/` 벤더 SQL vol04 · 적용안내 (2026-11-10). 계획: `docs/신상품성과비교/취급률_DM개발_검토및수정계획.md`.
Redshift `data_mart_ns.sales_comparison_ns_0X` → MySQL `dm_sales_comparison_ns_0X` (queue-daemon `redshift_to_mysql`). 쓰는 곳: `queue-daemon/analysis/nielsen/asm_sales_comparison.py`. 읽는 곳: webserver `report_view__sales_comparison`/`report_xlsx__sales_comparison`(닐슨 분기), fip-llm 깨우기 가공데이터(`fip-llm/channel/mysql/fip_mysql_manager.py` `getNiqSalesComparisonSubData1~15` + `report/nielsen/sales_comparison.py`; 닐슨 sales_comparison은 이 테이블만 읽고 `dm_sales_comparison_01~03`은 읽지 않는다). Vector DB 적재(`getRawDataForVector`)는 `getNiqSalesComparisonDataGeneralQuestion1/2`로 엑셀 시트 '신상품성과비교_관심그룹'(ns_01)·'잠식 추정'(ns_05, 이름은 ns_03)과 같은 열을 `general_question_1/2` 청크로 적재한다. 열 정의는 webserver `ReportUtils::getNsSalesComparisonColumns/getNsCannibalColumns`와 fip-llm `NIQ_XLSX_COLUMNS_1/2`에 각각 있으므로 한쪽을 바꾸면 다른 쪽도 바꾼다.

## 공통 규칙
- 모든 테이블은 `report_id`로 구분한다. MySQL에는 `seq`(AUTO_INCREMENT PK), `rtime`(DEFAULT CURRENT_TIMESTAMP)가 있고 **INSERT 컬럼에서 제외**한다. Redshift 테이블에는 `seq`/`rtime`이 없다.
- **`seq` 순서는 주차·상품 순서가 아니다** (Redshift SELECT 무정렬, 100건 단위 적재). 읽는 쪽은 항상 `ORDER BY`를 명시한다 (`pk, sales_week` / `pctl, sales_week`).
- 같은 `report_id`는 적재 전에 삭제 후 넣는다 (재실행 중복 방지). `rtime`은 `cron/delete_old_dm_data.php`의 보존 기간 정리에 쓰인다.
- Redshift DDL 컬럼 순서 = `getInsertQuery` `cols_list` 순서 (`get_selectQuery`가 Redshift 컬럼 순으로 SELECT하므로 어긋나면 값이 밀린다).
- 닐슨 신규 리포트는 `dm_sales_comparison_01~03`(구 구조)에 쓰지 않는다. members는 기존 테이블을 그대로 쓴다.
- `pk` = 리포트 설정 `product.target[].items[0].value`(= 화면의 `target_group`). 관심그룹은 단품(pd, split)만.

- MySQL 인덱스: ns_01 `(report_id, pk, sales_week)`, ns_02·04 `(report_id, pctl, sales_week)`, ns_03 `(report_id, target_yn)`, ns_05 `(report_id, pk)`. 문자열 길이는 Redshift 이상 (`g_names` 4000, `transient_cls` 64, `target_note` 256, `can_cls` 128).

## 테이블
| 테이블 | 단위 | 컬럼 |
|---|---|---|
| `_ns_01` | 관심 신상품 × 판매주차(0~26) | report_id, pk, nm, sales_week, week_start, week_end, cum_amt, cum_qty, amt, qty, share, cum_share, num_d, w_d, amt_per_dist, qty_per_dist, avg_price, cum_avg_price, cum_price_100g, apd_4w, qpd_4w, amt_4w, num_keep, w_keep, apd_keep, amt_grow, ch_amt_m03~m10·m12, ch_num_m03~m10·m12 |
| `_ns_02` | 백분위(pctl 25·50·75) × 판매주차 | report_id, pctl, sales_week, (ns_01과 같은 지표 20개: cum_amt … amt_grow), n_cum, n_dist, n_apd, n_grow |
| `_ns_03` | 상위그룹 신상품 + 신상품이 아닌 관심 상품 | report_id, pk, nm, maker, brand, segment, sub_a, pack, vol, launch_we, last_week, poss_weeks, sale_weeks, transient_yn, transient_cls, target_yn, dist_yn, target_note |
| `_ns_04` | ns_02와 같은 구조, 일시 판매(추정·가능성) 제외 | ns_02와 동일 |
| `_ns_05` | 관심 신상품 잠식 추정 | report_id, pk, l0, g_n, g_names, m, new_post, br_cnt, br_pre, br_post, mk_pre, mk_post, ot_pre, ot_post, expected, sigma, pre_ok, can_amt, can_rate, can_cls |

## 값의 의미 (화면·가공데이터가 의존)
- `pctl`: 75 = 화면 '상위 25%', 50 = '상위 50%', 25 = '상위 75%'.
- `num_d`·`w_d`: % (0~100). `share`·`cum_share`·`*_keep`·`amt_grow`: 비율(0~1).
- **NULL = 계산 불가/해당 없음** (취급률 없는 마켓, Wghtd 0.5% 미만의 1%당 지표, 판매액 0인 주의 avg_price 등). 0과 구분해 선을 끊는다. 읽는 쪽에서 `round(NULL)`로 0을 만들지 않는다.
- `ch_amt_mXX`: 리포트 마켓 조건의 채널 범위 안만 값, 범위 밖 NULL. `ch_num_mXX`: 마켓 분석이고 그 채널 취급률이 적재된 경우만. 단일 마켓이면 지표 9·10 비활성 = `ch_amt_` NULL 아닌 열이 2개 미만.
- `_ns_03.dist_yn='N'` → 취급률 지표(4~7번) 비활성. `target_yn='Y' AND target_note<>''` = 신상품이 아니라 `_ns_01`에 행이 없는 관심 상품(사유 = target_note).
- 취급률(`source_data_ns.niq_dist_item_w`)이 리포트 기간 종료일까지 적재되지 않은 마켓은 취급률 없음으로 처리한다 (미적재 주를 0으로 표시하지 않는다).

## 건드리면 안 되는 값
- 컬럼명·순서: 벤더 가공데이터 SQL(T1~T14), 검증키트가 그대로 읽는다. 바꾸면 계약·벤더 확인 먼저.
- 구 구조 닐슨 리포트(예: 13919, 13956, 14267)는 `dm_sales_comparison_01`에만 데이터가 있다. 읽는 쪽은 `_ns_01`에 `report_id` 행이 없으면 구 리포트로 판단한다.
