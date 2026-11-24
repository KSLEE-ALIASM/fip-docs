# report / parameter_req 테이블 계약

코드(2026-10-29 작업 소스)에서 추출한 내용이다. 개발 DB의 `SHOW CREATE TABLE`로 검증되지 않았다. 컬럼이 확실치 않은 부분은 "확인 필요"로 표시했다.

## report

| 컬럼 | 의미 | 쓰는 곳 | 읽는 곳 |
|---|---|---|---|
| `seq` | PK, 이후 모든 곳의 `report_id` | | 전체 |
| `origin_seq` | 스케줄 복제 시 원본 리포트 | webserver `cron/add_report_by_schedule.php` | webserver |
| `user_id`, `folder_id`, `shared`, `name` | 소유/폴더/공유/이름 | webserver | 전체 |
| `data_type` | `members` \| `nielsen`. 없으면 `members`로 간주 (`worker.py`: `data.get('data_type','members')`) | webserver, fip-llm-qa 빌더 | queue-daemon, fip-llm, fip-llm-qa, webserver |
| `report_type` | 분석 유형. `report-type-registry.md` 참고 | webserver, 빌더 | 전체 |
| `settings` | 리포트 설정 JSON (채널/기간/마켓/지역/필터 등). 구조는 `data_type`마다 다름 | webserver, 빌더 | queue-daemon `analysis/*`, fip-llm 플러그인 |
| `status` | 아래 상태 전이 | webserver(0), queue-daemon(1,2,99), webserver 취소(-1) | 전체 |
| `have_data` | DM 데이터 보유 여부 (0/1) | webserver, queue-daemon(오류 시 0) | webserver |
| `progress` | 진행률 | `updateReportProgress` (asm 스크립트) | webserver |
| `thread_id` | 분석 subprocess PID | queue-daemon | |
| `rtime`, `ctime` | 요청/생성 시각 | webserver | |
| `report_start_time`, `report_end_time` | 수행 시간 | queue-daemon `worker.py` | webserver |
| `m_bizq`, `m_context`, `m_nextq` | 비즈니스 질문/맥락/다음 질문 | webserver | fip-llm (프롬프트 주입 가능, 확인 필요) |
| `by_ali_qa`, `llm_conversation_seq`, `build_report_chat_id`, `schedule_type` | Ali QA 리포트 빌더 연동 | fip-llm-qa | fip-llm-qa |

### status 전이

```
0 대기 ──(queueDaemon.read_data)──► 1 진행중 ──(asm 스크립트가 직접)──► 2 완료
                                       └─(subprocess 비정상 종료, 또는 exit 0인데 status≠2)──► 99 오류 (have_data=0)
-1 취소 (webserver). queue-daemon은 -1인 행을 99로 덮어쓰지 않는다 (AND status <> -1)
```

> 취소(`-1`) 동작의 상세 계약(대상 판정, 대화 취소, 가드)은 `cancel-flow.md`를 따른다.

## 건드리면 안 되는 값 (변경 시 영향 프로젝트)

- **status 값 0/1/2/99/-1**: queue-daemon, webserver, fip-llm-qa(`getIncompleteReportByAliQa`가 `sum(status)`로 완료 판정)가 모두 해석한다. 새 값을 추가하면 세 곳 모두 확인한다.
- **asm 스크립트는 성공 시 반드시 `updateReportStatus(seq, 2)`를 직접 호출**한다. 안 하면 worker가 99로 바꾼다. members·nielsen의 `asm_*` 중 report 큐용 스크립트(37개)는 모두 1회 호출한다. 예외:
  - `asm_launch_date.py`: 함수만 정의하고 호출하지 않는다. stdin 없이 배치로 도는 스크립트라 report 큐로 들어오면 99가 된다.
  - `asm_test_1.py`: 호출 없음(테스트).
  - `asm_new_item_type.py`: `updateReportStatus` 대신 raw SQL `UPDATE LPOINT.report SET status = 2`를 쓴다. 테이블명이 하드코딩돼 `report_table_nm` 설정을 무시한다.
  - `*_parameter.py`: `updateParameterStatus(seq, 2)`를 호출한다(대상은 `parameter_req`).
- **worker.py의 99 처리 3가지**: 지원하지 않는 `data_type`/`report_type`(파일 없음, 61행 부근), exit 0인데 status≠2(108~119행), 비정상 종료(`AND status <> -1`).
- **`report_table_nm`**: queue-daemon, fip-llm-qa는 설정(`MYSQL_INFO['report_table_nm']`)으로 테이블명을 바꿔 쓴다. 개인 테이블로 설정돼 있으면 webserver가 쓰는 `report`와 분리된다.
- **`data_type` 지원 여부**: queue-daemon은 `./analysis/<data_type>/asm_<report_type>.py` 파일 존재 여부로 판단하고, 없으면 99 처리한다. fip-llm은 `report/<data_type>/<report_type>.py` 동적 import로 판단한다.
- **period 설정**: queue-daemon `worker.py`가 일부 report_type에 대해 `setPeriodInfo` / `setPeriodInfo_ns`를 호출해 settings에 기간 정보를 갱신한다. 대상은 members `kpt_trend, user_define_trend, sales_trend, price_trend, loyalty_segment, sales_comparison`(70행), nielsen `user_define_trend, sales_trend, price_trend`(68행, `_ns` 함수 사용). settings의 `period.period_aggregation_standard`와 `channel` 키에 의존한다. **members `sales_trend`는 `period_aggregation_standard`를 `monthly`로 고정**한다(77행).
- **dm_*(데이터마트)**: members/nielsen이 같은 테이블을 쓰고 `report_id`로 구분한다(CLAUDE.md of queue-daemon). 컬럼 변경은 webserver `report_view__*`/`report_xlsx__*`와 fip-llm `report/*`의 SQL에 영향을 준다.

## parameter_req

webserver `report_view__*.php`가 "데이터가 없을 경우" INSERT하고 `queue-daemon/parameterDaemon.py`가 처리한다.

- INSERT 컬럼: `user_id, report_id, status, name, report_type, parameter_type, parameter_settings, settings`
- 폴링 SELECT(`parameterDaemon.py:43`): `seq, report_id, user_id, status, name, report_type, parameter_type, parameter_settings, settings WHERE status = 0`. `data_type`은 읽지 않으며 **members 경로가 고정**이다(`parameterWorker.py:55`: `./analysis/members/asm_{report_type}_parameter.py`). 닐슨 `calendar` view는 `insertParameterNielsen`으로 `data_type='nielsen'`을 저장하지만 이 데몬은 그 값을 쓰지 않는다.
- 처리 스크립트: `analysis/members/asm_*_parameter.py` 4종 (duplicate_purchase, gainnloss, loyalty_segment, sales_decompose).
- webserver에서 `parameter_req`를 INSERT하는 파일(줄): `report_view__loyalty.php`(816), `loyalty_segment`(1231), `duplicate_purchase`(352), `sales_decompose`(322), `gainnloss`(521). `report_type`은 `report` 행 값을 그대로 쓴다.
- **loyalty는 처리할 스크립트가 없다.** `asm_loyalty_parameter.py`가 없고 `parameterWorker.py:55`는 파일 존재 확인 없이 `Popen`하므로 python이 비정상 종료 → 87행에서 `status=99`. 코드로만 확인했고 실행하지는 않았다. 의도된 동작인지 확인이 필요하다.
- `webserver/src/parameter.php`, `my_folder_parameter.php`는 파라미터 화면.
