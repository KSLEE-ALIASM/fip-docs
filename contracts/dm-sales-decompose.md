# dm_sales_decompose_01 · 02 계약 (LPOINT 신상품 성과 분해, vol01_261207)

대상 서버: 농심 · LPOINT (같은 코드). data_type = `members`, report_type = `sales_decompose`.
컬럼 구조는 바뀌지 않았다. section 행과 class 값이 늘었다.

원본 요청서: `docs/기능 요구 사항/신상품성과분해/전달용_신상품 성과 분해-LPOINT_vol01_261207/`

## dm_sales_decompose_01 (queue-daemon 이 씀)

| section | class | 뜻 (val_1 / val_2 / val_3) |
|---|---|---|
| section1 ~ 12 | 판매액 · 고객 수 · 판매량 · 구매 횟수 | 기존과 같음. section6 의 화면 이름은 '추가 · 유지 구매' |
| section13 · 14 | 같은 4개 | section6 를 유지 · 첫 구매로 나눔 (합 = section6) |
| section15 | 판매액 · 판매량 · 구매 횟수 · 고객 수 | 상위그룹 이전 / 이후 실제 / 이후 기대. 비교군 = 다른 관심그룹 구매 고객 |
| section16 | 판매액 | 관심그룹 이후 판매액 / 순증 금액(음수 가능) / 비율 |
| section17 | section15 와 같음 | 비교군 = 관심그룹 미구매 고객 |
| section18 | `용량(G)` · `용량(ML)` · `낱개` | 리포트당 1행. 단가 단위 수(100 · 1) / NULL / 용량 비중. **target_group = '전체'** |

- section15 ~ 17 의 '판매량'은 기준 수량(g · ml 또는 낱개). section1 ~ 14 의 '판매량'은 판매 단위.
- `target_group!=''` 만으로 관심그룹 목록을 만들면 section18 의 '전체'가 섞인다. section 이나 class 로 거른다.

## dm_sales_decompose_02

- class: `UPC` · `브랜드` · `제조사`(새로). 제조사 행의 `comp_display_c` = `자사` · `타사` · `미상`.
- `amt_per_qnty_1 · 2` = **기준 수량당 원** (section18 기준 100g · 100ml · 1개). section15 · 17 이 없는 옛 리포트는 판매 단위당.
- 제조사 행의 `amt_1` 은 출처 쌍마다 더한 값이라 합계로 쓰지 않는다.

## 판정 SQL (함께 고칠 곳)

원본: `LPOINT_신상품성과분해_가공데이터_vol01_261207.sql` (쿼리 7개)

| 사본 | 쿼리 |
|---|---|
| `fip-llm/channel/mysql/fip_mysql_manager.py` `getMembersSalesDecomposeSubData1 ~ 7` | 1 ~ 7 |
| `webserver/lib/sql/sales_decompose_uplift.sql` (인자 계산 · 실행: `webserver/lib/SalesDecomposeUplift.php`, 화면 '상위그룹 순증' 영역 · 엑셀) | 1 |

판정 규칙을 바꾸면 두 곳을 같이 바꾼다. SQL 본문은 `bp` 단계의 인자 5개 말고는 원본과 글자 단위로 같게 둔다.

webserver 는 관심그룹 Key 를 번호와 짝짓기 위해 위 SQL 의 `WITH` ~ `grp` 구간을 잘라 다시 쓴다(`nr AS (` 줄이 경계). 이 줄이나 `grp` 이름을 바꾸면 `SalesDecomposeUplift.php` 도 고친다.

### bp 인자 (두 곳이 같은 규칙으로 계산)

| 인자 | 값 |
|---|---|
| report_id | 리포트 번호 |
| per_txt | `'YYYY-MM-DD ~ YYYY-MM-DD → YYYY-MM-DD ~ YYYY-MM-DD'`. settings `period.filter[]` 그룹마다 `items[0]` 의 start_date · end_date 를 모아 **시작일 순으로 정렬한 첫 기간 → 끝 기간** (queue-daemon `make_query.getPeriodInfo` 와 같은 규칙. 저장 순서를 믿지 않는다). NULL 을 넘기지 않는다 |
| p0_m | 첫 기간 일수(양 끝 포함) ÷ 30.44 를 반올림 (정수) |
| focus_g | `''` (이번 차수. 체인 초점은 단품 여러 개라 SQL 이 받지 못한다) |
| flt | 아래 중 하나면 1, 아니면 0. ① settings `property.filter` 에 항목이 있음 ② 다른 영역의 `filter` 항목 `item_type` 이 `manufacturer` · `brand` · `sub_brand` · `volume` · `package_type` |

기간이 2개 미만이거나 날짜가 잘못돼 per_txt · p0_m 을 구하지 못하면 기본값으로 채우지 않는다. 오류 로그를 남기고 '값 없음 / 조회 실패'로 처리한다.

## 옛 리포트

section15 · 17 이 하나도 없는 리포트. 가공데이터-1 이 0행이다.
화면 · 깨우기 안내 글: `이 리포트에는 상위그룹 순증 비교 값이 없음 — 리포트를 다시 만들면 판정이 나옴`

## 배포

집계(queue-daemon)와 깨우기 · 화면 · 리포트 가이드를 같은 날 배포한다. 집계만 먼저 나가면 옛 깨우기가 '전체'를 관심그룹으로 잡고, 옛 영향 금액 계산이 틀어진다.
