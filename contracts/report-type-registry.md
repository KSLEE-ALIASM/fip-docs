# report_type 레지스트리

`report_type` 하나는 4개 프로젝트에서 **이름으로** 연결된다. 2026-10-29 작업 소스의 파일 목록에서 추출하고, 같은 날 에이전트 교차 검증(읽기 전용)으로 정정했다. ● 있음, – 없음.

| 프로젝트 | 파일 규칙 |
|---|---|
| queue-daemon | `analysis/<data_type>/asm_<type>.py` |
| fip-llm | `report/<data_type>/<type>.py` (`LLM_Report` 클래스). **질문(프롬프트)은 플러그인 안에 정의**한다 |
| webserver | `src/report_view__<type>.php`, `src/report_xlsx__<type>.php`, `webroot/js/report_view__<type>.js`, `webroot/css/report_view__<type>.css` + 공통 파일(아래 체크리스트) |

> **`fip-llm/prompt_manager.py`는 사용하지 않아 삭제했다.** `PromptManager`를 import하는 파일이 없었고 `getPrompt`는 `pass`였다. `prompt_list`에 키가 없어도(`loyalty_segment`, `volume_portfolio`) 동작에 영향이 없다. fip-llm의 `CLAUDE.md`는 이 파일을 프롬프트의 중심으로 설명하지만 실제 질문은 `report/<dt>/<type>.py`에 있다. 새 유형 추가 시 `prompt_manager.py`를 수정할 필요가 없다.

## members

"fip-llm 분석"의 **건너뜀**은 플러그인의 `getSkipAnalysisReport()`가 True라서 `llm_worker.py`(254, 339행)가 Ali 깨우기 분석을 하지 않는다는 뜻이다. 플러그인 주석: "프롬프트가 완료되면 삭제 필요".

| report_type | queue-daemon | fip-llm 플러그인 | fip-llm 분석 | webserver view | webserver xlsx | 비고 |
|---|---|---|---|---|---|---|
| basket | ● | ● | 건너뜀 | ● | ● | Ali 깨우기 대기 제외 목록 |
| calendar | ● | ● | 질문 있음 | ● | ● | fip-llm `c13c108`(11-09)에서 Ali 깨우기 추가. 제외 목록에서 뺌(11-12) — 리포트 빌더/Ali 깨우기 대상 |
| cdh | ● | ● | 질문 있음 | ● | ● | (제외 목록에 없음 — 리포트 빌더/Ali 깨우기 대상) |
| cons_monitor | ● | – | – | – | – | queue-daemon 전용 |
| duplicate_purchase | ● (+`_parameter`) | ● | 질문 있음 | ● | ● | parameter_req 사용 |
| gainnloss | ● (+`_parameter`) | ● | 질문 있음 | ● | ● | parameter_req 사용. 보조 모듈 `analysis/members/gainnloss.py` |
| kpt | ● | ● | 질문 있음 | ● | ● | |
| kpt_trend | ● | ● | 질문 있음 | ● | ● | period 설정 대상 |
| launch_date | ● | – | – | – | – | **report 큐용이 아님**: stdin 없이 배치로 돌고 status를 설정하지 않아 큐로 들어오면 99 |
| loyalty | ● | ● | 질문 있음 | ● | ● | webserver view가 parameter_req INSERT. **parameter 스크립트 없음 → 99** |
| loyalty_segment | ● (+`_parameter`) | ● | 질문 있음 | ● | ● | period 설정 대상, parameter_req 사용 |
| major_idx | ● | ● | 질문 있음 | ● | ● | |
| new_item_type | ● | – | – | ● | – | queue-daemon 스크립트는 더미 수준: `LPOINT.report`를 하드코딩해 직접 UPDATE |
| pareto | ● | ● | 질문 있음 | ● | ● | |
| price_trend | ● | ● | 질문 있음 | ● | ● | period 설정 대상 |
| product_association | ● | ● | 질문 있음 | ● | ● | 2026-12-08 제외 목록에서 뺌(개발, 배포 전). 대화 생성은 상품 관심그룹 1개(분류 이름만), 상위그룹 선택. 컬럼 계약 `dm-product-association.md` |
| profile | ● | ● | 질문 있음 | ● | ● | |
| psm | ● | ● | 질문 있음 | ● | ● | |
| pvc | ● | ● | 질문 있음 | ● | ● | |
| repeat | ● | ● | 질문 있음 | ● | ● | |
| sales_comparison | ● | ● | 질문 있음 | ● | ● | period 설정 대상. **Ali 대화 리포트 빌더 생성 제외**(2026-11-12) — 웹 화면 직접 생성만 가능, Ali 깨우기 대기 목록과는 별개 |
| sales_decompose | ● (+`_parameter`) | ● | 질문 있음 | ● | ● | parameter_req 사용 |
| sales_trend | ● | ● | 질문 있음 | ● | ● | period 설정 대상 (members는 `monthly`로 고정) |
| time | ● | ● | 건너뜀 | ● | ● | Ali 깨우기 대기 제외 목록 |
| user_define_trend | ● | ● | 질문 있음 | ● | ● | period 설정 대상 |
| volume_portfolio | ● | ● | 건너뜀 | ● | ● | Ali 깨우기 대기 제외 목록 |
| test_1 | ● | – | – | – | – | 테스트 스크립트. status 설정 호출 없음 |

## nielsen (지원 7종 + 개발 중 1종)

| report_type | queue-daemon | fip-llm 플러그인 | fip-llm 분석 | webserver 닐슨 분기 위치 |
|---|---|---|---|---|
| calendar | ● | ● | 질문 있음 | `report_view__calendar.php` 47~55, 104~110 (`insertParameterNielsen`); `report_xlsx__calendar.php` 22~42 |
| major_idx | ● | ● | 질문 있음 | `report_xlsx__major_idx.php` 22~39 |
| pareto | ● | ● | 질문 있음 | `report_xlsx__pareto.php` 22~135 |
| price_trend | ● | ● | 질문 있음 | **분기 코드를 찾지 못함** (공통 경로 가능성, 확인 필요) |
| sales_comparison | ● | ● | 질문 있음 | `report_xlsx__sales_comparison.php` 22~29 |
| sales_trend | ● | ● | 질문 있음 | `report_xlsx__sales_trend.php` 62~67 (고객 수 시트 제외) |
| user_define_trend | ● | ● | 질문 있음 | `report_xlsx__user_define_trend.php` 18~23 (`cst_cnt_gap` 제외) |
| distribution (취급률 분석, **개발 중** 2026-11-16~) | ● (`asm_distribution.py`, 커밋 5c46e0f) | ● (fip-llm 커밋 반영, LLM 종단 실행 미검증) | 질문 있음(Step1~8, gpt-6-luna) | ● (webserver a01d9fb, c9f6313) — 계약 `dm-distribution-ns.md`. nielsen 전용(members 없음), `dm_distribution_ns_01~05`. fip-llm-qa(2026-11-16, 미커밋): 대화 빌더 지원 — `nielsen_report_rules.py` '취급률 분석'(period two, 지역 `XXXX`), `nielsen_report_params.py` `apply_distribution_rules`(계약 9·10·m02·m12 사전 보정), `nielsen_report_setting_builder.py` `checkDistributionSetting`, 가이드 `ali_report_prompt_nielsen.py`, 이름 등록 `ali_prompt_manager.py`·`include/utils.py`. Ali 깨우기 대기 대상(제외 목록에 넣지 않음). 마켓 관심그룹은 단품·브랜드 1개 필터를 빌더가 못 만들어 현재 구성 실패 |

- 닐슨은 별도 view 파일이 없고 members 파일이 `is_nielsen` / `data_type`으로 분기한다. 그 밖의 닐슨 분기: `llm_analysis.php` 1290(종합분석 data_type), 1370~1415(기간 집계), 1948~1955(\[닐슨\] 배지), 3496(llm_schedule INSERT).
- 닐슨 설정은 channel이 아니라 **market / region**으로 조회하며 `_ns` 접미사 함수·스키마(`source_data_ns`, `data_mart_ns`, `temp_ns`)를 쓴다.
- **지역 전체(r01)는 `report.settings`의 region에 넣지 않는다.** 웹 화면(`main.php`)과 fip-llm-qa 빌더(`nielsen_report_setting_builder.py` `setMarketRegion`) 모두 같다. queue-daemon이 region 아이템이 없으면 `region = 'r01'`로 조회하고(`include/make_query.py` `mkMarketRegionSentence`), 이때 m01·m02·m11·m12는 구성 마켓으로 펼친다(`include/settings_to_redshift.py` `transform_json_ns`). r01이 들어와도 같게 처리하지만 넣지 않는 것이 규약이다. 빌더 내부의 `report_setting.getRegion()`은 `['전체']`를 유지한다(`ProductScope`의 마켓 펼침, 리포트 이름, 진행 판단이 이 값에 의존).
- fip-llm-qa의 `nielsen_*.py`가 닐슨 리포트 빌더/규칙을 담당한다.

## 새 report_type 추가 체크리스트

순서: queue-daemon → (fip-llm ∥ webserver) → fip-llm-qa → contract-reviewer. 아래는 grep으로 확인한 **하드코딩 지점**이다. 줄 번호는 2026-10-29 기준이므로 변경 전에 다시 확인한다.

### 1. queue-daemon
- `analysis/<dt>/asm_<type>.py` 추가. 성공 시 `updateReportStatus(seq, 2)`(parameter 스크립트는 `updateParameterStatus`).
- period 설정이 필요하면 `worker.py`의 `except_report_type`(68~70행)에 추가.
- `include/migration.py` 511~581, 899행: `target == '<type>_NN'` → dm 테이블 매핑. 새 dm 테이블을 만들면 분기 추가.
- Redshift 임시 테이블 `temp.tmp_<name>_dt_<report_id>`, `dm_*` 컬럼 확정 → `report-table.md` 갱신.

### 2. fip-llm
- `report/<dt>/<type>.py`: `ReportCommon` 상속, `LLM_Report`, **질문 정의 포함**. 프롬프트가 아직 없으면 `getSkipAnalysisReport()`가 True를 반환하게 한다.
- `include/utils.py` 653~689행: `full_name` 딕셔너리와 한글명→코드 역매핑.
- `vector_db_manager.py` 43, 50행: 리포트 설명 딕셔너리.
- `channel/mysql/fip_mysql_manager.py`: `dm_<type>_NN` 조회 SQL(유형별로 존재).
- 프롬프트는 플러그인 안에만 둔다(구 `prompt_manager.py`는 삭제됨).

### 3. webserver
- `src/report_view__<type>.php`, `src/report_xlsx__<type>.php`, `webroot/js/report_view__<type>.js`, `webroot/css/report_view__<type>.css`.
- `lib/base.php` 889, 896행: report_type 코드 ↔ 한글명 매핑 목록.
- `src/main.php` 32, 39행, `src/llm_analysis.php`: 유형 목록/메뉴.
- `src/my_folder_report.php` 578~581, 676~679행: `in_array($report_type, [...])`로 parameter 사용 유형이 `*_02`/`*_03` 테이블을 고른다. parameter_req를 쓰는 유형이면 추가.
- `webroot/js/report_setting_dimension.js`, `report_setting_dimension_nielsen.js`, `usage_page.js`: 유형별 분기/목록(줄 미확인).
- 필요하면 `lib/excel_manager.php`, `lib/pptx/`.

### 4. fip-llm-qa
- `report_setting_base.py` 22, 29행: 한글명 → `short_name` 매핑.
- `include/utils.py` 668~705행: fip-llm의 `full_name`과 같은 성격의 딕셔너리.
- `ali_prompt_manager.py` 612, 861, 1005, 1012행: 유형별 프롬프트.
- `ali_report_builder_prompt_manager.py`, `report_setting*.py`, 닐슨이면 `nielsen_*`.
- **Ali 깨우기를 기다리지 않는 유형**이면 아래 목록(현재 `time, basket`, 줄 번호는 10-29 기준이며 11-10 이후 `fip_mysql_manager.py`는 상수 `NO_ALI_WAKEUP_REPORT_TYPES`로 통합)을 모두 갱신한다.
  1. `channel/mysql/fip_mysql_manager.py` ~289행 (`getCompleteReportByAliQa`)
  2. `channel/mysql/fip_mysql_manager.py` ~391행 (`getCompleteAliWakeupByAliQa`)
  3. `ali_report_builder_daemon.py` 130행 (`hasAliWakeupScript`)
  4. `ali_report_builder_daemon.py` 239행
  5. `report_setting_builder.py` 1485행 (이 유형은 리포트를 아예 만들지 않음)
- `report_setting_param_checker.py`에는 유형별 블록이 있으나 해당 줄은 주석 처리돼 있다.
- webserver 규약이 바뀌었다면 `query_router/web_rules_check.py` 실행.

### 5. 마무리
- 이 문서의 표를 갱신하고 contract-reviewer로 교차 검증한다.

## nielsen 지원 확대 시

queue-daemon에 `analysis/nielsen/asm_<type>.py`를 추가하는 것만으로는 부족하다. fip-llm의 `report/nielsen/<type>.py`, webserver의 `is_nielsen` 분기(view/xlsx/`llm_analysis.php`), fip-llm-qa의 닐슨 빌더 규칙을 함께 확인한다. 하나라도 빠지면 queue-daemon은 99(미지원)로 처리하거나 fip-llm 동적 import가 실패한다(`ReportManager.setReportType`은 import 실패 시 False를 반환하고 이 경우 `getSkipAnalysisReport`가 True가 된다).
