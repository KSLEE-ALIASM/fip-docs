# llm_* 테이블 계약

2026-10-29 작업 소스의 SQL에서 추출했다. DB 스키마로 검증되지 않았다.

DB가 둘이다: `lpoint`(데이터마트, report 등)와 `lpoint_llm`(분석/QA 결과). fip-llm은 `MYSQL_INFO` / `MYSQL_INFO_LLM` 두 연결을 쓴다 (`lpoint_llm.llm_analysis`처럼 스키마를 명시해 쓰는 쿼리도 있다).

## llm_schedule (Ali 깨우기 요청)

| 컬럼 | 쓰는 곳 | 비고 |
|---|---|---|
| `seq`, `status` | fip-llm가 상태 변경 | `0 대기 / 1 진행중 / 2 완료 / 99 실패` |
| `user_id, report_id, report_type, data_type, schedule_type` | webserver `llm_analysis.php`(`INSERT IGNORE`), fip-llm-qa `insertLlmSchedule` | webserver 3496행은 `data_type` 포함, 3499행은 `has_table_column("llm_schedule","data_type")`이 false일 때(DB에 컬럼이 없을 때)의 폴백. fip-llm-qa `insertLlmSchedule`의 기본값은 `members` |
| `inject_context` | webserver | 프롬프트에 주입할 사용자 맥락 |
| `by_ali_qa, llm_conversation_seq, build_report_chat_id` | fip-llm-qa | Ali QA 리포트 빌더로 만든 리포트 추적 |
| `ready_for_qa` | **fip-llm** (`updateLLMScheduleReadyForQa`, 벡터DB 적재 완료) | fip-llm-qa가 읽어서 QA 시작 가능 판단 |
| `rtime` | webserver | `my_folder_report.php:726`이 기존 스케줄을 복제 INSERT. 복사하는 컬럼은 `report_id, user_id, status, report_type, rtime`뿐이며 **`data_type`, `schedule_type`, `inject_context`는 복사하지 않는다** |

- fip-llm 폴링: `SELECT * FROM llm_schedule WHERE status = 0 AND schedule_type = %s ORDER BY seq`
- `INSERT IGNORE`를 쓰므로 `(report_id 등)` 유니크 키가 있다. 유니크 키 구성은 확인 필요.

## llm_analysis / llm_analysis_process / llm_conversation

- `llm_analysis(report_id, schedule_id, name, conversation, rtime)` — fip-llm가 `ON DUPLICATE KEY UPDATE conversation`으로 기록, webserver가 `conversation`을 수정(`UPDATE llm_analysis SET conversation=?`)하기도 한다. 진행률은 `updateLLMAnalysis(analysis_id, progress_percent, ...)`.
- `llm_analysis_process(report_id, question_index, ...)` — 단계별 진행 기록. 분석 결과가 `llm_analysis`에 없으면 webserver가 이 테이블을 대신 읽는다 (`llm_analysis.php` 1527행).
- `llm_conversation(seq, user_id, name, conversation, conversation_type, rtime, utime)` — Ali QA 대화. webserver와 fip-llm-qa가 모두 쓴다.
- webserver는 `llm_status`, `llm_shared_item`, `llm_tokens`, `ali_*`(feedback, tooltip, action_button, total_summary 등) 테이블도 사용한다 (스키마는 코드에서 확인 필요).

## llm_qa_schedule (Ali QA 요청)

- INSERT 컬럼: fip-llm-qa `insertSchedule`(`fip_mysql_manager.py:67~74`)은 `user_id, conversation_id, report_id_list, http_host, prompt_user_msg, qa_type, schedule_type, settings`. webserver `insertLlmQaSchedule`(`llm_analysis.php:3704`, 호출은 2292·2405행)은 `user_id, report_id_list, http_host, prompt_user_msg, analysis_id, conversation_id, qa_type, schedule_type, settings`로 **`analysis_id`를 추가로 넣고 `conversation_id`도 INSERT 시점에 넣는다**.
- fip-llm-qa 폴링: `status = 0 AND schedule_type = %s`; `status` 의미는 llm_schedule과 동일 (0/1/2/99).
- 대화가 새로 만들어지는 경로에서는 처리 중 fip-llm-qa가 `updateScheduleConversationId`(55행)로 `conversation_id`를 채운다.

## 리포트 빌더 상태 머신 (fip-llm-qa/analysis_status.py)

`ready → require_param → build_report → insert_schedule_report → insert_schedule_ali_wakeup → make_answer_for_you`, 실패는 `fail_build_report`.

1. 빌더가 `report`에 `by_ali_qa=1`, `llm_conversation_seq`, `build_report_chat_id`를 채워 INSERT → queue-daemon이 처리.
2. `status=2`가 되면 `getReportForReadyAliWakeupByAliQa`로 감지 → `insertLlmSchedule` → fip-llm이 Ali 깨우기.
3. 모든 리포트의 `llm_schedule.ready_for_qa`가 되면 최초 질문을 `llm_qa_schedule`에 등록.
4. **Ali 깨우기를 기다리지 않는 report_type**: `volume_portfolio, time, product_association, calendar, basket`. 이 목록은 **5곳에 하드코딩**돼 있다.
   - `fip_mysql_manager.py` ~289행 (`getCompleteReportByAliQa`: `report`의 `NOT IN`)
   - `fip_mysql_manager.py` ~391행 (`getCompleteAliWakeupByAliQa`: `by_ali_qa=2`와 `NOT IN`; 384행은 `llm_schedule.ready_for_qa=1`을 본다)
   - `ali_report_builder_daemon.py` 130행 (`hasAliWakeupScript`), 239행
   - `report_setting_builder.py` 1485행 (이 유형은 리포트를 아예 만들지 않음)

   fip-llm에서 이 중 `basket, calendar, product_association, time, volume_portfolio`는 플러그인 `getSkipAnalysisReport()`가 True이다(`cdh`는 분석을 수행하며, 덴드로그램 이미지를 fip-llm이 직접 생성하므로 리포트 빌더/Ali 깨우기 대상에 **포함**된다. 과거에는 웹 화면 캡처에 의존해 제외 목록에 있었다). 구 `prompt_manager.py`(삭제됨)는 이 판단과 무관하다.

## cdh 덴드로그램 이미지 (fip-llm이 직접 생성)

fip-llm `report/members/cdh.py`가 `dm_cdh_01.chart_data`(Plotly JSON)와 `dm_cdh_02`로 덴드로그램 이미지를 만들어 LLM에 전달한다. webserver의 화면 캡처(`save_capture`, `temp/cdh_image_{report_id}.jpg`)에 의존하지 않는다.

- 이미지의 리프 라벨은 덴드로그램 순번(`label_index + 1`)만 표기한다. 상품명(`target_display_nm` 등)은 RAW DATA의 `덴드로그램 순번` 컬럼으로 찾는다. 리프가 많아도 LLM 이미지 축소 후 글자가 읽히게 하기 위함이다.
- 의존하는 값: `chart_data.layout.yaxis.tickvals`(리프 위치), `layout.yaxis.side`, `layout.xaxis.autorange`, trace의 `x`/`y`, `dm_cdh_02.label_index`·`target_group`·`target_display_nm`. `tickvals` 개수 = `dm_cdh_02` 행 수, `tickvals[i]` ↔ `label_index=i`여야 한다.
- `dm_cdh_02`는 `asm_cdh.py`에서 `chart_label_df`와 inner join하므로, settings의 target에 없는 `target_group`이 있거나 중복되면 행 수가 `tickvals` 개수와 어긋난다. 이때 fip-llm은 이미지를 만들지 않고 텍스트(RAW DATA)만으로 분석한다.
- `queue-daemon/analysis/members/asm_cdh.py`가 위 구조(`ff.create_dendrogram`의 출력, label_index 순서)를 바꾸면 fip-llm 이미지 생성이 깨진다.
- fip-llm 실행 환경에 `matplotlib`과 한글 폰트(NanumGothic 등)가 필요하다. 이미지를 만들지 못하면 텍스트(RAW DATA)만으로 분석을 진행한다.

## 건드리면 안 되는 값

- `llm_schedule.status`/`llm_qa_schedule.status`의 0/1/2/99 의미, `ready_for_qa` 플래그 — webserver 진행률 표시와 fip-llm-qa 완료 판정이 의존.
- `llm_schedule`의 `data_type`, `by_ali_qa`, `llm_conversation_seq`, `build_report_chat_id` — INSERT 주체가 webserver, fip-llm-qa 두 곳이므로 컬럼 추가/변경 시 둘 다 수정.
- fip-llm-qa의 Ali 깨우기 제외 유형 목록(5곳, 위 4번) — 새 report_type이 Ali 깨우기 대상이 아니면 5곳 모두 추가해야 빌더가 멈추지 않는다.
- 두 `fip_mysql_manager.py`(fip-llm, fip-llm-qa)는 별도 복사본이다. 같은 쿼리를 바꿀 때 양쪽 확인.
