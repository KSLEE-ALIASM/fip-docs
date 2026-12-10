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
| `rtime` | webserver | `my_folder_report.php:726`이 기존 스케줄을 복제 INSERT(`copyLlmAnalysisData`). 복사하는 컬럼은 `report_id, user_id, status, report_type, rtime` + **`data_type`, `schedule_type`(2026-11-30부터 원본 행 값을 그대로 복사, 해당 열이 있는 DB만 — webserver `ca293411`)**. **`inject_context`, `ready_for_qa`, `by_ali_qa` 등은 복사하지 않아** 열 기본값이 들어간다. 실제 DB 시험(원본 닐슨 15485 → `nielsen`, 멤버스 15497 → `members`, `schedule_type` 원본과 동일)은 통과했다 |

- fip-llm 폴링: `SELECT * FROM llm_schedule WHERE status = 0 AND schedule_type = %s ORDER BY seq`
- `INSERT IGNORE`를 쓰므로 `(report_id 등)` 유니크 키가 있다. 유니크 키 구성은 확인 필요.

## llm_analysis / llm_analysis_process / llm_conversation

- `llm_analysis(report_id, schedule_id, name, conversation, rtime)` — fip-llm가 `insertLLMAnalysis`로 기록(같은 리포트를 다시 깨우면 `ON DUPLICATE KEY UPDATE`로 `conversation`, `progress`(시작 값 99), `rtime=NOW()`, `schedule_id`를 새 값으로 갱신 — 2026-12-09, 한우현 요청: `rtime`은 마지막으로 깨운 시각), webserver가 `conversation`을 수정(`UPDATE llm_analysis SET conversation=?`)하기도 한다. 진행률은 `updateLLMAnalysis(analysis_id, progress_percent, ...)`.
- `llm_analysis_process(report_id, question_index, ...)` — 단계별 진행 기록. 분석 결과가 `llm_analysis`에 없으면 webserver가 이 테이블을 대신 읽는다 (`llm_analysis.php` 1527행).
- `llm_conversation(seq, user_id, name, conversation, conversation_type, rtime, utime)` — Ali QA 대화. webserver와 fip-llm-qa가 모두 쓴다.
- webserver는 `llm_status`, `llm_shared_item`, `llm_tokens`, `ali_*`(feedback, tooltip, action_button, total_summary 등) 테이블도 사용한다 (스키마는 코드에서 확인 필요).

## llm_qa_schedule (Ali QA 요청)

- INSERT 컬럼: fip-llm-qa `insertSchedule`(`fip_mysql_manager.py:67~74`)은 `user_id, conversation_id, report_id_list, http_host, prompt_user_msg, qa_type, schedule_type, settings`. webserver `insertLlmQaSchedule`(`llm_analysis.php:3704`, 호출은 2292·2405행)은 `user_id, report_id_list, http_host, prompt_user_msg, analysis_id, conversation_id, qa_type, schedule_type, settings`로 **`analysis_id`를 추가로 넣고 `conversation_id`도 INSERT 시점에 넣는다**.
- fip-llm-qa 폴링: `status = 0 AND schedule_type = %s`; `status` 의미는 llm_schedule과 동일 (0/1/2/99). **2026-11-13부터 `-1`(사용자 취소)이 추가됐다.** webserver가 `status IN (0,1)`에서만 만들고, 대화 취소 표시로 이미 `2`인 최신 `A4I` 행에도 쓴다. 개별 리포트 창 질문(`qa_type=ALI`)도 같은 값(`-1`)으로 취소한다(`cancel_chat_question`). 자세한 규칙은 `cancel-flow.md`.
- 대화가 새로 만들어지는 경로에서는 처리 중 fip-llm-qa가 `updateScheduleConversationId`(55행)로 `conversation_id`를 채운다.
- **답변 완료 알림톡 컬럼(2026-11-24, webserver 전용)**: `notify_kakao`(tinyint, 기본 0), `seen_at`, `notified_at`(datetime NULL). **webserver만 쓰고 읽는다 — fip-llm-qa는 이 컬럼을 INSERT/UPDATE하지 않는다**(INSERT 컬럼 목록에 넣지 말 것. 기본값으로 충분하다). `notify_kakao=1`은 webserver `partial_chat_question`(A4I)이 INSERT 직후 표시하고, `seen_at`은 webserver가 최종 답변을 화면에 내려준 시점에, `notified_at`은 `cron/send_abot_answer_notice.php`가 발송 처리 시 기록한다. 적용 SQL은 `webserver/sql/abot_answer_notice.sql`, 켜는 스위치는 webserver `config::$abot_answer_notice`(기본 꺼짐).
  - **Deep/Quick 구분은 화면의 `chat_mode`가 아니라 fip-llm-qa가 실제로 처리한 방식으로 한다(2026-11-24).** Quick Win으로 보낸 질문도 라우터가 기존 경로(리포트 분석·빌더)로 넘기면 Deep Insight 처리다. 판정은 질문 user 항목의 `query_route.answered`(query_router `ANSWERED_KEY`)가 **없으면 Deep**, 있으면 라우터가 직접 답한 Quick Win이다(복합 질문은 기존 경로 부분이 남아 `answered`가 없으므로 Deep). 이 칸 이름을 바꾸면 webserver `AbotAnswerNotice::isDeepProcessed`·`A4iInput`도 같이 바꿔야 한다. Quick Win 답에는 webserver `config::$abot_answer_notice_quick_win=true`인 사이트에서만 알림을 보낸다(기본 안 보냄). `notify_kakao`는 모드와 상관없이 전화번호가 있는 사용자의 A4I 질문에 켜지고, 보낼지는 답이 끝난 뒤 가른다(`notified_at`은 보내지 않기로 한 경우에도 「처리 끝」으로 기록). 알림톡의 질문은 `chat_history`에서 `question_display=false`(빌더가 다시 넣는 종합분석 질문)와 `analysis_status=require_param`인 user(되묻기 응답)를 뺀, 최종 답변이 속한 한 차례의 첫 질문이며 40자를 넘으면 앞 40자 + `...`이다.
  - 「최종 답변」 판정은 `llm_conversation.conversation.chat_history`의 마지막 항목이 `role=assistant`이고 `require_param`이 없으며 `analysis_status`가 `require_param`·`fail_build_report`가 아닐 때다(`status=2`만으로는 부족하다 — Deep Insight는 되묻기·리포트 생성 중에도 행이 `2`가 된다).

## 리포트 빌더 상태 머신 (fip-llm-qa/analysis_status.py)

`ready → require_param → build_report → insert_schedule_report → insert_schedule_ali_wakeup → make_answer_for_you`, 실패는 `fail_build_report`.

1. 빌더가 `report`에 `by_ali_qa=1`, `llm_conversation_seq`, `build_report_chat_id`를 채워 INSERT → queue-daemon이 처리.
2. `status=2`가 되면 `getReportForReadyAliWakeupByAliQa`로 감지 → `insertLlmSchedule` → fip-llm이 Ali 깨우기.
3. 모든 리포트의 `llm_schedule.ready_for_qa`가 되면 최초 질문을 `llm_qa_schedule`에 등록.
4. **Ali 깨우기를 기다리지 않는 report_type**: `time, basket` (2026-12-08 `product_association` 을 뺌 — fip-llm 깨우기 배포가 선행. 위치에는 `llm_qa_worker.py` 두 곳도 있음). 이 목록은 **4곳**에 있다(2026-11-10 `fip_mysql_manager.py`가 상수로 통합돼 5곳에서 줄었다. 2026-11-12 `calendar`를 목록에서 뺐다. 아래 줄 번호는 11-10 시점 기준).
   - `fip_mysql_manager.py` 16행 상수 `NO_ALI_WAKEUP_REPORT_TYPES` (`getCompleteReportByAliQa`, `getCompleteAliWakeupByAliQa`, `getFailedAliWakeupByAliQa`가 함께 사용)
   - `ali_report_builder_daemon.py` 133행 (`hasAliWakeupScript`), 232행 (`getReusedReportsForMakeAnswer`)
   - `report_setting_builder.py` 1548행 (`insertScheduleInfo`, 이 유형은 리포트를 아예 만들지 않음)

   fip-llm에서 이 중 `basket, time`은 플러그인 `getSkipAnalysisReport()`가 True이다(`calendar`는 fip-llm 커밋 `c13c108`(11-09)에서 멤버스·닐슨 플러그인에 Ali 깨우기를 추가해 분석을 수행하며, 리포트 빌더/Ali 깨우기 대상에 **포함**된다. `cdh`도 분석을 수행하며, 덴드로그램 이미지를 fip-llm이 직접 생성하므로 리포트 빌더/Ali 깨우기 대상에 **포함**된다. 과거에는 웹 화면 캡처에 의존해 제외 목록에 있었다). 구 `prompt_manager.py`(삭제됨)는 이 판단과 무관하다.
   - **리포트 빌더 생성 제외 유형(Ali 깨우기 대기 목록과 별개)**: `sales_comparison`(신상품 성과 비교)은 2026-11-12부터 fip-llm-qa 대화 빌더가 만들지 않는다(웹 화면 직접 생성만). 멤버스는 유형 판정 직후 걸러 안내하고(`MEMBERS_NO_BUILD_REPORT_NAMES`), 닐슨은 `NIELSEN_REPORT_RULES`에서 삭제했으며 `insertScheduleInfo`가 최종 방어선이다. 이미 만들어진 `sales_comparison` 리포트의 완료 판정·깨우기 경로는 변경 없다.

## 다중 Dimension 분할 (한 질문 → report 여러 행)

계획서: `docs/job_order/multi_dimesion_for_report_builder.md`. fip-llm-qa에 2026-11-10 구현했다(브랜치에 미커밋). **완료 판정과 데몬 변경(깨우기 실패 리포트 제외, 묶음 판정 보호 시간, 취소 `-1`·제외 유형 처리, `by_ali_qa=1` 추적 대상 판정, 전부 실패 안내, `getFailed*` 쿼리와 `checkFailedReport`/`checkFailedAliWakeup`, 종합분석 job의 `failed_report_list`)은 기능 플래그와 무관하게 적용되고**, 리포트 분할(판정기, LLM 추출, 변형 빌더, 되묻기, 지역 0건 처리)은 **기능 플래그 `config.py`의 `ConfigCommon.MULTI_DIMENSION_SPLIT`(기본 꺼짐, 키가 없어도 꺼짐)가 켜져 있을 때만** 동작한다. webserver `add_analysis()`의 컬럼 상속도 플래그와 무관하다. 그 밖에 플래그와 무관한 변경: `setReportSettingOnOff`의 온/오프 필터 중복 방지, 대화 `report_setting` JSON에 새 키 4개(`dimension_intent`, `variant_product_map`, `variant_base_params`, `selected_channels`) 직렬화. 실제 queue-daemon·webserver와의 연동(매장 onoff 관심그룹의 `asm_*` 처리, 화면 표시)은 실행으로 검증하지 않았다.

### 추가된 값 (fip-llm-qa 내부, webserver는 읽지 않는 것으로 알려진 키 제외)
- **`require_param="variant_product"`**: 채널별로 찾지 못한 상품군 이름을 한 번에 되묻는 글자 답변이다. webserver는 `channel`, `period_aggregation_standard`, `property_segment`(아래 "상품 속성 선택" 절, 목록 키가 있을 때만)를 선택 UI로 그리므로, 알 수 없는 `require_param` 값이 어떻게 보이는지는 확인하지 못했다(글자 답변이라 일반 입력으로 이어지는 것으로 보임).
- **대화 `report_setting` JSON 새 키**: `dimension_intent`, `variant_product_map`, `variant_base_params`. 키가 없는 기존 대화는 빈 값으로 복원한다. `variant_base_params`는 되묻기 동안 저장되므로 크기가 커질 수 있다.
- **`report_info_list` 항목의 새 키 `variant_label`**: 같은 유형의 리포트를 구분하는 설명(예: "마트", "연령대별"). 현재 webserver는 `report_type_name`만 그리므로 같은 유형이 여러 개면 구분은 안내(`category_notice`)에만 있다.
- **묶음 전체 실패 안내 항목**: 리포트 생성이나 깨우기가 한 묶음(`user_id`, `llm_conversation_seq`, `build_report_chat_id`) 전체에서 실패했고 종합분석에 쓸 재사용 리포트도 없을 때 데몬(`checkFailedReport`, `checkFailedAliWakeup` → `finishAllFailed`)이 chat_history에 assistant 항목을 붙인다. 형식: `role=assistant`, **`analysis_status=null`**, `analysis_progress_message=0`, `require_param=null`, `report_setting={}`, `report_info_list=[]`, `content`=실패 안내 문구.
  - `analysis_status`를 일부러 비운다. webserver(`llm_analysis.php` `analysis_conversation_status()`)가 "마지막이 assistant이고 `analysis_status`가 null/''"일 때만 폴링을 멈추기 때문이다. 다음 질문은 webserver가 `analysis_status=null`로 보내고 `llm_qa_worker.py`가 `build_report`로 바꿔 새 리포트 생성 질문으로 시작한다(코드 읽기로만 확인, 실제 화면은 확인하지 못했다). **이 값을 `fail_build_report`로 바꾸면 폴링이 끝나지 않을 수 있다.** 빌더가 직접 실패했을 때(폴링 시작 전)의 `fail_build_report` 항목과 다른 점이다.
  - 전부 실패해도 재사용 리포트(`new_report=False`, 깨우기 제외 유형 아님)가 있으면 안내 항목을 만들지 않고, 그 리포트들로 종합분석을 진행한다. 이때 `analysis_status=make_answer_for_you`인 system 진행 메시지(실패 리포트 안내 포함)를 붙인다.
- **`by_ali_qa` 전이(1 → 2)**: 리포트가 모두 실패(`report.status=99`)한 묶음은 `report.by_ali_qa`를 2로, 깨우기만 실패한 묶음은 실패한 `llm_schedule.by_ali_qa`를 2로 바꾼다. 둘 다 안내나 종합분석을 시작하기 **전에** 바꿔 같은 안내가 반복되지 않는다. webserver, fip-llm, queue-daemon은 `llm_schedule.by_ali_qa`를 읽지 않고, webserver `llm_analysis.php:3625`는 `report.by_ali_qa`를 SELECT만 한다(2026-11-10 코드 확인).
- **깨우기 재시도 행의 컬럼 상속 (2026-11-10 확정, webserver 변경)**: webserver `llm_analysis.php`의 `add_analysis()`는 같은 `report_id`로 깨우기를 다시 등록할 때 `deleteFailLlmSchedule`로 실패 행(`status NOT IN (0,1,2)`, 즉 99와 -1)을 지운 뒤 `INSERT IGNORE INTO llm_schedule`을 한다. 이 새 행이 `by_ali_qa`, `llm_conversation_seq`, `build_report_chat_id`를 지정하지 않으면 기본값(`by_ali_qa=0`, 대화 0, 묶음 '' 로 추정, DDL 미확인)이 들어가 fip-llm-qa 완료 판정이 이 행을 세지 못해 종합분석이 시작되지 않는다. 그래서 **지워지는 실패 행이 있으면 그 행의 `by_ali_qa`, `llm_conversation_seq`, `build_report_chat_id`를 새 행에 그대로 복사한다.**
  - 값을 가공하지 않고 그대로 복사한다. 이미 묶음 처리가 끝나 실패 행의 `by_ali_qa`가 2였다면 새 행도 2라서 완료 판정(`by_ali_qa=1`만 센다)에 잡히지 않고 종합분석이 다시 시작되지 않는다. 묶음이 아직 대기 중이라 1이었다면 새 행이 완료 판정에 정상 참여한다.
  - 지워지는 실패 행이 여러 개이면 **가장 큰 `seq`(가장 최근 시도)** 행을 기준으로 한다. 가장 마지막 시도가 현재 묶음 상태(`by_ali_qa` 1 또는 2)를 가장 잘 반영하기 때문이다. 구현: `llm_analysis.php`의 `getFailLlmScheduleInherit()`(읽기) → `deleteFailLlmSchedule` → `insertLlmSchedule(..., $inherit)` 순서. 세 컬럼 중 하나라도 DB에 없거나 실패 행이 없으면 상속하지 않고 기존 INSERT를 한다. 읽기(SELECT) 자체가 실패하면 webserver 공통 DB 헬퍼(`exe_query`, `lib/base.php`)가 요청을 에러로 종료하므로 상속 없이 계속 진행하는 경로는 없다.
  - 지워지는 실패 행이 없으면(처음 등록하는 경우) 기존대로 기본값을 쓴다. 빌더(`insertLlmSchedule`)가 만든 행과 형식을 맞추기 위한 변경일 뿐 다른 컬럼은 바뀌지 않는다.
  - `llm_schedule`에는 `report_id` UNIQUE 키(`report_id_UNIQUE`)가 있어(dev DB `SHOW INDEX` 확인) 한 리포트에 깨우기 행은 하나뿐이다. 그래서 `INSERT IGNORE`는 같은 `report_id`가 남아 있으면 새 행을 만들지 않고, webserver가 실패 행을 먼저 지운 뒤 넣는 순서가 필요하다. 세 컬럼의 기본값(dev 확인): `by_ali_qa=0`, `llm_conversation_seq=0`, `build_report_chat_id=''`(NOT NULL), `schedule_type='stage'`.
  - **fip-llm-qa 완료 판정의 추적 대상**: 묶음은 `report` 쪽 `(user_id, llm_conversation_seq, build_report_chat_id)`로 정하고, 그 리포트의 `llm_schedule` 행 중 **`by_ali_qa=1`인 행만 추적 대상**으로 센다. 상속이 없는 재시도 행(`by_ali_qa=0`)이나 처리된 행(`by_ali_qa=2`)은 대기·완료 판정에서 뺀다. 그래서 상속이 배포되기 전의 재시도 행에서도 영구 대기하지 않는다. 대신 상속 없는 재시도 행의 결과는 자동 종합분석의 `report_id_list`에 포함되지 않는다(상속이 배포된 뒤의 재시도 행은 추적 대상이라 포함된다). 재시도가 진행 중이면 "모두 실패"로 알리지 않고 기다린다.
  - **멱등성**: 처리 완료 표시는 `llm_schedule.by_ali_qa`의 1→2 전이다. 처리된 묶음은 추적 행이 없어 재시도가 성공해도 다시 완료·실패로 잡히지 않는다. A를 `report` 연결로만 세거나 `report.by_ali_qa`에 새 값(3)을 두는 방식은 배포 시점에 이미 처리된 묶음이 재선택되어 종합분석이 중복되므로 채택하지 않았다.
- **묶음 판정 보호 시간**: 같은 묶음의 `report` INSERT가 순차이므로, 마지막 `report.rtime`(INSERT 시각, `datetime NOT NULL DEFAULT CURRENT_TIMESTAMP`, ON UPDATE 없음 — dev 확인)으로부터 `GROUP_SETTLE_SECONDS`(=10초, `fip_mysql_manager.py` 상단 상수)가 지난 뒤에만 판정한다. 적용 대상은 `getCompleteReportByAliQa`(②)와 `getFailedReportByAliQa`(F1)이다. `getCompleteAliWakeupByAliQa`(③)와 `getFailedAliWakeupByAliQa`(F2)는 ②가 보호 시간 뒤에 `by_ali_qa=2`로 올린 리포트만 대상이라 따로 두지 않는다. 최대 체감 지연은 약 +10초(데몬 폴링 5초 합쳐 약 15초)이며 보통은 이미 지나 있다. 개인 `report_table_nm` 테이블에 `rtime`이 있는지는 확인하지 못했다.
- **취소(`-1`)와 제외 유형**: `getFailedReportByAliQa`는 깨우기 제외 유형(`NO_ALI_WAKEUP_REPORT_TYPES`)을 "살아 있음"으로 세지 않고, `status NOT IN (0,1,2)`(99와 -1)를 실패로 센다. 취소(`-1`)만 남은 묶음은 `by_ali_qa`를 먼저 2로 바꾼 뒤, 재사용 리포트가 없으면 중립 안내 항목을 chat_history에 붙인다: `role=assistant`, `analysis_status=null`, `analysis_progress_message=0`, `require_param=null`, `report_setting={}`, `report_info_list=[]`, `content`="요청하신 리포트가 취소되어 분석을 진행하지 않았습니다." `analysis_status`를 비우는 이유는 전부 실패 안내와 같다(webserver가 마지막이 assistant이고 `analysis_status`가 null/''일 때만 폴링을 멈춘다). 재사용 리포트가 있으면 안내 항목 없이 그 리포트들로 종합분석을 진행하며 취소 안내도 붙이지 않는다. **단, 대화 취소(그 대화의 최신 `A4I` `llm_qa_schedule` 행이 `-1`)이면 재사용 리포트가 있어도 종합분석을 하지 않고 "요청하신 작업이 취소되었습니다."만 붙인다. 자세한 규칙은 `cancel-flow.md`.** 99와 섞이면 99인 리포트만 안내에 넣는다. 성공과 섞이면 기존 완료 경로이며 `-1`은 실패로 안내하지 않고 `by_ali_qa`만 2로 바꾼다. 제외 유형만 성공하고 나머지가 모두 실패하면 "종합분석 대상 리포트를 모두 생성하지 못해 종합분석을 진행할 수 없습니다" 취지로 안내한다(재사용 리포트가 있으면 종합분석 진행).
- **지역 0건**: 플래그가 켜진 빌더에서 `setStoreTarget`의 지역 조회가 0건이면 구성 실패 → 사전 구성에서 전체 미등록이다. 플래그가 꺼진 빌더와 `setStoreFilter` 경로는 0건이어도 기존대로 성공이다. dev 기준 (채널, 온오프)별 location 수: 마트 OFF 16, 마트 ON 1, 편의점 OFF 17. 사용자에게는 일반 실패 문구만 나가고 사유는 로그에만 남는다.
- **종합분석 job과 질문**: `assignJob`의 job에 `failed_report_list`가 추가된다. 실패한 리포트가 있으면 `llm_qa_schedule.prompt_user_msg` 끝에 "분석 실패로 제외한 리포트가 있음을 답변 끝에 알려라"는 문장을 덧붙인다.

- **스키마 변경 없음**: `report`·`llm_schedule`의 컬럼, `status` 값(0/1/2/99/-1), `AnalysisStatus`는 바뀌지 않는다.
- **한 질문에서 `report` 행이 여러 개 생기고 같은 `report_type`이 반복될 수 있다.** 변형(채널, 세그먼트, 상위그룹, 기간 등)마다 `report` 한 행을 INSERT한다. 모든 변형은 같은 `llm_conversation_seq`와 **같은 `build_report_chat_id`**를 쓴다(완료 판정이 이 묶음 단위이기 때문이다). 리포트 이름에는 변형 축이 드러나야 한다(`findSameReport`가 이름으로 재사용을 판정한다).
- **하나로 설정할 수 있으면 하나로 만든다.** 리포트 유형 단위로 판정하며, 담을 수 없는 차원만 분할한다. 온/오프 비교는 분할하지 않고 매장(`store`) 관심그룹에 `item_type=onoff`, `value=ON`·`OFF`를 설정한 리포트 하나로 만든다(queue-daemon `include/config_json.py`에 매장 그룹 `onoff`가 있으나 `asm_*` 실행으로 검증하지 않음).
- **개수 상한은 없다.**
- **전체 취소**: 변형 중 하나라도 설정 구성에 실패하면 어느 것도 `report`에 등록하지 않는다(사전 구성). 상품을 찾지 못하면 사용자에게 후보를 받고, 해결되지 않으면 다시 묻는다.
  - **채널별 상품 검증 범위 (2026-11-11)**: 변형 채널(기본 채널이 아닌 채널)의 분류체계 검증은 상품의 **상위그룹·관심그룹뿐 아니라 `상품>필터`도** 본다. 필터 값은 쉼표로 나눈 각 부분이 `이름` 또는 `이름 단품|소분류|중분류|대분류`이며, 단계 말을 떼고 **분류체계 이름(대/중/소분류)** 에 대해서만 검증한다. 변형 채널의 분류체계에 없고 기본 채널의 분류체계에는 있는 이름이면 미해결로 보고 `variant_product` 되묻기를 낸다(값을 비우지 않고 되묻기만 하며 아무것도 등록하지 않는다). 어느 채널의 분류체계 이름도 아닌 값(구체 상품명 등)은 검증하지 않는다. 같은 뜻 사전으로 먼저 바로잡히는 값은 미해결이 아니다. 사용자의 답변은 필터 값에도 반영되고 단계 말은 보존된다(예: `짜장라면 단품` → `비빔/볶음면 단품`). 배경: 2026-11-11 dev에서 마트+편의점 선택 시 편의점에 소분류 `짜장라면`이 없는데 필터에 들어간 짜장라면이 검증되지 않아 되묻기가 나가지 않았고, 편의점 변형 두 개가 같은 이름이 되어 이름 중복 검사로 전체가 취소되었다.
  - **되묻기 제안 규칙**: 제안은 **소분류 이상(대/중/소분류 이름)** 만 하고 **단품(개별 상품명)은 제외**한다. 채널·값당 최대 5개(`dimension_split.SUGGEST_LIMIT`)이고 LLM·임베딩 호출 없이 정한다: ① 같은 뜻 사전, ② 채널 상품명에 키워드(값 자체, 없으면 끝의 라면/면/류/컵을 뗀 어간)가 든 상품이 속한 소분류와 중분류(상품 수 순, SELECT 전용 `getCategoryHitsByItemName`), ③ 이름 문자열 유사도. 제안이 없으면 그 채널의 중분류를 최대 5개 예시로 보여 준다. 제안은 채널 분류체계 데이터에 의존한다(dev 확인 예: 편의점 `짜장라면` → `비빔/볶음면`, `용기면`, `라면`, `면`).
  - **되묻기 중 채널 줄이기 (2026-11-11 구현, fip-llm-qa 미커밋)**: `require_param=variant_product` 질문에 사용자가 상품군 대신 채널을 줄이는 답을 하면, 남길 채널만으로 진행한다. 인식은 LLM 없이 **마지막 사용자 발화**에서 **채널 이름에 붙은** 표현만 본다: ONLY(`{채널}(으로)?만`, "{채널} 하나만" 등 — 언급한 채널만 남김), EXCLUDE(`{채널}(은|는|을|를)? (빼고|빼줘|뺀|제외|취소|없이)`, "{채널} 말고 {채널B}" — 언급한 채널을 뺌). 채널 이름과 붙지 않은 표현("편의점은 용기면", "편의점은 용기면만")은 상품군 답변으로 처리한다. 남길 채널이 없거나, ONLY와 EXCLUDE가 충돌하거나, `item.channel`에 없는 채널이거나, 채널 이름이 없는 취소 표현("분할 취소")이면 같은 되묻기를 다시 한다(후속 과제: 채널 이름 없는 취소 표현과 webserver 빠른 응답 버튼). 선택 채널에 없는 유효 채널(`item.channel`)을 ONLY로 말하면 그 채널을 새 선택으로 받는다.
    - **재시작**: 채널 답변과 같은 경로(`channel_answered=True` → `find_channel_onoff_user_query_node`부터)로 되돌려 남긴 채널의 분류체계로 상품군과 설정을 다시 추출한다. 상태 정리: `variant_base_params`, `variant_answer`, `dimension_intent`를 비우고 `variant_product_map`에서 빠진 채널 항목을 지우며 `require_param`을 비운다. 남은 채널이 2개 이상이면 `selected_channels`에 그 목록(분할 계속), **1개이면 `selected_channels`에 그 1개를 명시 선택으로 기록**해 대화 이력 속 "마트, 편의점" 같은 채널 이름을 별칭 스캔으로 다시 읽어 재분할하지 않게 한다(분할은 2개 이상일 때만 하고, 일반 단일 채널 선택은 기존대로 `selected_channels=[]`). `selected_channels`를 읽는 곳은 이 의미(1개 = 명시 단일 선택, 분할 없음)를 따른다.
    - **안내 문구**: 되묻기 질문 끝에 `채널을 줄이려면 예) "마트로만 분석해줘"처럼 답해 주세요.`를 붙인다(예시 채널은 상품군을 찾은 채널, 없으면 선택 채널 중 첫 채널). 줄이기가 확정되면 리포트 생성 안내 앞에 `편의점을 제외하고 마트로만 진행합니다.`를 표시한다(여러 채널을 빼면 이름을 `, `로 잇는다). 남은 채널이 2개 이상이면 기존 `선택하신 채널(...)별로 리포트를 각각 생성합니다.`도 함께 나온다.
    - 이 기능은 `MULTI_DIMENSION_SPLIT`이 켜져 있을 때 나오는 `variant_product` 질문에서만 동작한다.
    - **인식 세부(`members_channel.resolveChannelRestriction`)**: 채널 이름은 `item.channel` 정확 일치(긴 이름 우선) → 별칭 순으로 찾고, 한글 낱말 안의 채널명(이마트, 스마트워치의 "마트")은 채널로 보지 않는다. ONLY는 연결어로 이은 채널 전체("마트와 편의점만")도 받고, EXCLUDE는 활용형만 허용한다(빼고/빼줘/빼주세요/빼라/빼자/빼요/빼면/빼서/뺀/뺄게/뺍니다/제외/취소/없이; "빼빼로"는 걸리지 않는다). "{채널} 말고 {채널B}"는 앞 채널을 빼고 뒤에 나온 채널만 남긴다. **모호(같은 되묻기 재질문, 이때 `variant_answer`를 비워 상품군 답변으로 읽히지 않게 한다)**: 남길 채널 없음("마트와 편의점 빼고"), 바뀌는 채널 없음("마트와 편의점만", "슈퍼 빼고"), 같은 채널을 남기면서 뺌, ONLY와 EXCLUDE의 결과가 다름, 목록 밖 채널("부산으로만", "이마트로만"), 채널 이름 없는 취소 표현("분할 취소", "하나만"). 분류체계 이름에 붙은 "로만"("용기면으로만")은 `known_names`로 보호해 목록 밖 채널로 오인하지 않는다.
    - **안내 문구 세부**: 끝 줄 예시의 조사는 받침 규칙을 따른다(`"편의점으로만 분석해줘"`, `"마트로만 분석해줘"`). 줄이기 확정 안내는 리포트 생성 단계의 `category_notice`로만 저장되므로, 줄이기 직후 상품 필수 항목 질문이나 되묻기가 끼면 사용자에게 보이지 않는다(예: "편의점으로만 분석해줘"는 편의점 분류체계로 재추출되지만 `짜장라면`이 없어 필터 필수 항목을 되묻고 등록은 0개다).
    - **`selected_channels` 의미 확장**: 줄이기로 1개가 남으면 `selected_channels`에 그 1개를 둔다(명시 단일 선택, 분할 없음). `ensureDimensionIntent`와 `find_channel_onoff_user_query_node`는 `len(selected) >= 1`로 읽어 이력 속 "마트, 편의점"을 별칭 스캔으로 다시 읽는 일을 막고, `channels_explicit`와 분할(`_scope_options`)은 2개 이상일 때만 둔다. 일반 단일 채널 선택은 기존대로 `selected_channels=[]`이다. `selected_channels`는 새 질문 시작과 `make_report_schedule` 성공 시 비워진다. webserver가 이 값을 읽는지는 확인하지 못했다(읽지 않을 것으로 예상).
  - **이름 중복 안전장치의 사용자 문구**: 변형 사전 구성에서 같은 이름의 리포트가 만들어지면 전체를 등록하지 않는 동작은 그대로이고, `analysis_status=fail_build_report`도 그대로이며, 일반 실패 문구 대신 이유를 알린다("채널별로 같은 설정의 리포트가 만들어져 리포트를 생성하지 않았습니다. (유형 / 변형)" + 채널별 상품군을 포함해 다시 요청해 달라는 안내). `fail_build_report`는 `require_param`이 아니라 사용자가 질문을 다시 입력해야 한다. 상품 필터 검증이 정상이면 이 경로는 닿지 않는 보조 안전장치다.
  - `getCategoryHitsByItemName`은 fip-llm-qa의 `fip_mysql_manager.py`에만 있다(두 복사본은 별도이며 기존 쿼리 변경이 아니다).
- **깨우기 실패 리포트 제외**: `llm_schedule.status=99`인 리포트는 완료 판정의 비교 대상에서 빠지고, 종합분석의 `report_id_list`에도 들어가지 않는다. 사용자에게 제외된 리포트를 알린다. 관련 쿼리(`fip-llm-qa`의 `getCompleteAliWakeupByAliQa`, `getCompleteAliWakeupByLlmConversationSeq`)는 **fip-llm에 복사본이 없다**.
  - 변경 전 문제: `fip-llm`이 깨우기에 실패하면 `llm_schedule.status=99`가 되고(`llm_worker.py:779-780`) `getCompleteAliWakeupByAliQa`가 그 리포트를 기다려 종합분석이 시작되지 않을 수 있었다.
  - 변경(fip-llm-qa `channel/mysql/fip_mysql_manager.py`): `getCompleteAliWakeupByAliQa`는 기다릴 리포트에서 "`llm_schedule.status=99`이고 성공한 깨우기(`status=2, ready_for_qa=1`)가 없는" 리포트를 뺀다(같은 리포트에 실패 행과 성공 행이 함께 있으면 성공으로 센다). `getCompleteAliWakeupByLlmConversationSeq`는 `status=2 AND ready_for_qa=1`만 반환하고 선택 인자 `build_report_chat_id`로 묶음 단위로 좁힐 수 있다. 신규: `getFailedAliWakeupByLlmConversationSeq`, `getFailedAliWakeupByAliQa`(깨우기가 모두 실패한 묶음), `getFailedReportByAliQa`(리포트 생성이 모두 99인 묶음). 리포트 테이블명은 `report_table_nm` 설정을 따른다(이전에는 일부 쿼리가 `report` 하드코딩).
  - 남은 위험(fip-llm 쪽 후속): 깨우기가 `status=1`에서 멈추거나(`general_analysis`가 None 반환), `status=2`인데 `ready_for_qa=0`에서 멈추면(벡터 저장 예외 후 갱신 안 됨) 종합분석 대기가 여전히 끝나지 않을 수 있다. 시간 제한은 두지 않았다.
- 기능 플래그가 꺼져 있으면 기존 동작(되묻기, 닐슨 분할 불가 리포트 제외)을 유지한다.

## 멤버스 채널 선택 (require_param=channel)

멤버스 리포트의 채널은 질문에서 추론하지 못하면 사용자가 선택한다. 기간 집계(`period_aggregation_standard`) 선택과 같은 방식이다.

- **선택 가능한 채널**: `item.channel`(`removal=0`)의 DISTINCT 값으로 한정한다. 닐슨 마켓·지역 표현(체인수퍼 등)은 채널로 쓰지 않는다.
- **질문에서 자동 확정하는 별칭**(정규 채널이 `item.channel`에 있을 때만): `마트` ← 대형마트 · 마트 · 대형 마트, `편의점` ← 편의점 · CVS. 한글 별칭은 바로 앞 글자가 한글이면 매칭하지 않는다(예: 스마트워치·이마트·롯데마트는 마트로 잡지 않고 선택을 요청한다). 이 외의 `item.channel` 값(슈퍼, LMPH 등)은 자동 추론하지 않고 선택 UI로만 고른다. 별칭이 0개이거나 2개 이상 매칭되면 선택을 요청한다. `item.channel`이 1개뿐이면 질문 없이 확정한다.
- **어시스턴트 항목(`llm_conversation.conversation` JSON의 chat_history)**:
  - `analysis_status="require_param"`, `require_param="channel"`
  - `require_param_channel_list`: 선택 가능한 채널 이름 배열 (예: `["마트","편의점"]`). `require_param_period_aggregation_standard_report_list`와 같은 위치에 저장한다.
  - `report_setting.channel_confirmed`: 채널이 질문 또는 사용자 선택으로 확정되었는지 여부(bool). 키가 없는 기존 대화는 `report_setting.channel` 값이 있으면 확정된 것으로 본다.
- **사용자 응답 문장(webserver가 선택 즉시 `llm_qa_schedule.prompt_user_msg`로 전송)**: `채널은 {채널명}{으로|로} 한다.` 조사는 받침이 없거나 ㄹ 받침이면 `로`, 그 외는 `으로`다. 예) `채널은 마트로 한다.`, `채널은 편의점으로 한다.` fip-llm-qa는 조사 `으로`·`로`를 모두 받아들이고, 자유 입력(채널명·별칭)도 해석한다. 선택 목록 밖의 값이면 다시 질문한다.
- **복수 채널 선택 (2026-11-11 확정, 기능 플래그 `MULTI_DIMENSION_SPLIT`이 켜져 있을 때만)**: 채널 선택 UI를 체크박스로 바꿔 2개 이상 고를 수 있게 한다. 2개 이상 고르면 채널마다 리포트를 하나씩 만든다(다중 Dimension 분할 절).
  - **표시 방식은 서버가 정한다**: assistant 항목에 `require_param_channel_multi`(bool)를 둔다. `true`이면 webserver가 체크박스(맨 위 "전체 선택" 체크박스 포함)와 **"선택 완료" 버튼**을 그리고, 키가 없거나 `false`이면 기존 라디오(클릭 즉시 전송)를 그대로 쓴다. 이 키는 플래그가 켜져 있을 때만 `true`다. 그래서 키가 없는 과거 대화, 플래그가 꺼진 환경, 한쪽만 먼저 배포된 경우에도 라디오로 동작한다.
  - **서버(fip-llm-qa)의 저장과 해석**:
    - `require_param_channel_multi`는 채널 질문일 때만 의미가 있고, assistant 항목에는 **항상 bool로 저장**한다(채널 질문이 아니면 `false`, 키가 없는 기존 대화도 `false`로 해석). 값은 **질문 시점의** 플래그 값이며, 목록 밖 응답으로 다시 질문할 때도 다시 저장한다.
    - 파서(`members_channel.resolveChannelAnswers`)는 본문을 앞에서부터 훑으며 **`item.channel` 값 정확 일치(대소문자 무시, 긴 이름 우선) → 별칭 → 구분자(공백, 쉼표, 와/과/랑/하고/및/그리고)** 순으로 자른다. 채널명 정확 일치가 구분자보다 먼저이므로 공백·구분자 글자가 든 채널명은 오분해되지 않는다. 쉼표·와/과/랑 같은 명시 구분자가 있는 응답에서 목록 밖 값이 섞이면 전체를 다시 질문한다. 공백 구분만 있고 해석하지 못하는 단어가 섞인 응답은 기존 단일 해석기로 넘긴다(예: "마트 채널로 할게요" → 마트). 한계: 목록에 `A, B`와 `A`, `B`가 모두 있으면 긴 쪽이 이긴다.
    - 플래그가 **꺼져 있을 때** 복수 응답은 하나만 고르도록 다시 안내한다. 이전에는 `마트, 슈퍼`처럼 한쪽만 별칭인 복수 응답이 마트로 조용히 확정되었는데 이제는 재안내한다(`마트, 편의점`처럼 두 별칭이 모두 잡히면 이전에도 재안내). 플래그가 **켜져 있으면** `마트, 부산`처럼 목록 밖이 섞인 응답은 마트로 풀리지 않고 전체를 다시 질문한다.
    - `report_setting.selected_channels`는 `make_report_schedule` 성공 시 비워지므로 완료된 대화에는 `[]`로 남고, 변형 사본(`cloneForVariant`)에서는 비운다. 새 질문 시작 시에도 비운다. 분할 판정기의 `intent.channels_explicit`는 `dimension_intent`에 들어가는 fip-llm-qa 내부 키이며 webserver는 읽지 않는다.
    - 선택 채널 분할이 실제로 일어났을 때만 안내문 `선택하신 채널(마트, 편의점)별로 리포트를 각각 생성합니다.`가 맨 앞에 나오고, 이어서 `총 N개 만듭니다.`와 나머지 분할 사유가 표시된다(채널 분할 사유 줄은 중복되지 않게 생략). `selected_channels`가 없거나 1개이면 기존 문구 그대로다.
  - **알려진 한계**: (1) 조사 규칙은 한글 채널명에서만 JS(`ali.js makeChannelAnswerPrompt`)와 Python(`members_channel.answerSentence`)이 같다. 마지막 글자가 한글이 아니면 JS는 `으로`, Python은 `로`를 쓰지만(예: `LMPH`) 파서는 `으로`·`로`를 모두 받으므로 해석에는 영향이 없다. (2) 선택 채널 분할은 `dimension_split.MEMBERS_REPORT_RULES`에 규칙이 있는 멤버스 리포트 유형에만 적용된다. 현재 23개 유형 모두 규칙이 있어 채널 2개 선택 시 변형 2개로 나뉘는 것을 확인했다(2026-11-11). 규칙이 없는 새 유형을 추가하면 선택 채널 중 첫 채널만 만들고 나머지가 빠졌다는 안내가 나오지 않으므로, 새 유형은 규칙표에 함께 추가한다.
  - **webserver의 엄격한 해석**: `require_param_channel_multi`는 JSON bool `true`일 때만 체크박스로 동작한다(문자열 `"true"`나 숫자는 무시하고 라디오로 그린다). 그리고 `require_param_channel_list`에 쉼표(`,` 또는 전각 `，`)가 든 채널명이 하나라도 있으면 multi여도 **라디오로 되돌린다**(복수 문장이 모호해지므로). 서버는 이 값을 bool로 저장해야 하며, 쉼표가 들어 있는 채널명은 복수 선택이 되지 않음을 인지해야 한다.
  - **공유 대화 보기**: 기존 라디오와 마찬가지로 공유 보기에서 박스를 막는 처리가 없다(코드 확인, 화면 미확인). 복수 선택 UI도 같다.
  - **체크박스 UI**: 0개 선택이면 "선택 완료"는 비활성, 1개 이상이면 활성. "전체 선택"은 모든 채널을 고르고 해제한다(개별 선택과 동기화). 전송 후에는 체크박스와 버튼을 모두 비활성화한다. 제목에 "여러 개 선택 가능"을 알린다.
  - **사용자 응답 문장**: 하나만 선택하면 **기존과 같다**(`채널은 마트로 한다.`). 둘 이상이면 선택 순서대로 `, `(쉼표+공백)로 이어 `채널은 마트, 편의점으로 한다.`처럼 보내고, 조사(`으로`/`로`)는 **마지막 채널명**의 받침으로 정한다(기존 규칙). fip-llm-qa는 문장 형식과 자유 입력("마트랑 편의점", "마트, 편의점")을 모두 해석하며, 결과는 항상 `item.channel`에 있는 값의 목록(중복 제거, 선택 순서 유지)이다. 목록 밖의 값이 섞이면 전체를 다시 질문한다.
  - **`report_setting.selected_channels`**(list[str]): 사용자가 UI로 명시 선택한 채널 목록(체크박스로 2개 이상 고른 경우에 채운다. 되묻기 중 채널 줄이기로 1개가 남은 경우에도 그 1개를 둔다 — 다중 Dimension 분할 절 참고). 키가 없는 기존 대화는 빈 목록으로 복원한다. 값이 있으면 다중 Dimension 분할의 채널 입력은 질문의 별칭 매칭 대신 이 목록을 쓰므로 별칭 밖 채널(슈퍼, LMPH 등)도 분할된다. 질문에 "합쳐서"가 있어도 명시 선택이 우선하므로 채널별로 분할한다(채널은 한 리포트에 합칠 수 없다).
  - **안내 문구**: 2개 이상이면 리포트 생성 안내에 "선택하신 채널(마트, 편의점)별로 리포트를 각각 생성합니다."를 표시한다. 채널 수에 상한은 없다.
  - 플래그가 꺼져 있으면 `require_param_channel_multi=false`로 질문하고, 복수 답변이 우연히 들어오면 하나만 고르도록 다시 안내한다.
- **적용 범위**: `data_type=members`(닐슨 다음 단계 포함). 닐슨은 채널이 아니라 market / region을 쓰므로 영향 없음. `onoff`는 이 계약의 대상이 아니며 기존대로 못 찾으면 기본값(OFF)을 쓴다.
- 채널 질문은 분류체계 조회(상품군 추출)보다 앞서야 한다. 상품군 후보는 확정된 채널·온오프 기준으로 조회하기 때문이다.

## 상품 속성 선택 (require_param=property_segment) — 2026-11-24 확정·구현

속성(관심그룹으로 쓸 상품 속성)을 사용자가 골라야 할 때, 본문에 목록 글자만 두던 것을 **라디오 버튼으로 선택**하게 한다. 채널 선택(`require_param=channel`)과 같은 방식이다.

- **질문 단위**: 리포트별로 따로 묻지 않는다. 속성이 필요한 리포트를 모아 한 번만 묻고(본문 헤더 "대상 리포트: …"), **선택한 속성 하나를 그 대상 리포트 모두의 속성 관심그룹에 적용**한다. 이미 속성 관심그룹이 정해진 리포트는 질문 대상이 아니므로 덮어쓰지 않는다. 닐슨 취급률 분석은 속성이 필수가 아니라 이 질문의 대상이 아니다(속성 관심그룹은 브랜드만 쓸 수 있다는 기존 규칙은 그대로).
- **선택 가능한 속성(데이터 타입별 공통 목록, 서버가 정의)**
  - 멤버스: 제조사, 브랜드, 서브브랜드, 용량, 패키지 타입
  - 닐슨: 제조사, 브랜드, 서브브랜드, 용량, 팩타입 (PACKTYPE), 제면방식 (SEGMENT), 포장형태 (SUBTYPEA), 조리방식 (SUBTYPEB)
- **어시스턴트 항목(`llm_conversation.conversation` JSON의 chat_history)**
  - `analysis_status="require_param"`, `require_param="property_segment"`
  - `require_param_property_list`: `[{"value": "팩타입", "label": "팩타입 (PACKTYPE)"}, …]`. `value`는 응답 문장과 설정에 쓰는 이름(기존 한글 속성 이름, 멤버스는 `패키지 타입`), `label`은 화면 표시용이다(멤버스와 닐슨의 앞 네 항목은 `value`와 `label`이 같다). 채널의 `require_param_channel_list`와 같은 위치에 **항상 저장**한다(속성 질문이 아니면 `[]`, 키가 없는 기존 대화도 `[]`로 해석). 목록 밖 응답으로 다시 질문할 때도 다시 저장한다. 원소가 문자열이 아닌 객체인 점이 채널 목록과 다르다.
  - 키가 없거나 `[]`이면 webserver는 선택 UI를 그리지 않고 기존 본문 안내와 자유 입력으로 동작한다.
- **사용자 응답 문장(webserver가 선택 즉시 `llm_qa_schedule.prompt_user_msg`로 전송)**: `상품 속성은 {value}{으로|로} 한다.` 조사는 채널과 같다(받침이 없거나 ㄹ 받침이면 `로`, 그 외 `으로`). 예) `상품 속성은 브랜드로 한다.`, `상품 속성은 팩타입으로 한다.`, `상품 속성은 패키지 타입으로 한다.` 라디오는 **항상 `value`(한글 이름)**를 보낸다. 단일 선택만 지원하며 클릭 즉시 전송하고, 전송 후에는 라디오를 비활성화한다.
- **사용자 직접 입력 해석(fip-llm-qa)**: 문장 형식(`으로`·`로` 모두 허용)과 자유 입력을 모두 받는다. 입력을 공백·대소문자를 무시해 `value`, `label`의 괄호 앞 이름, 영문 이름, 별칭과 **정확 일치**로 비교해 해당 속성 하나를 선택한 것으로 본다.
  - 닐슨 별칭: `PACKTYPE`↔`팩타입`, `SEGMENT`↔`제면방식`, `SUBTYPEA`↔`포장형태`, `SUBTYPEB`↔`조리방식`. 영문이든 한글이든 같은 속성으로 선택한다.
  - 일치하는 속성이 없거나 둘 이상이면 같은 라디오로 다시 묻는다. 문장 형식으로 읽지 못한 입력은 기존 해석 경로로 넘긴다.
- **하위호환**: 응답 문장은 기존 자유 입력과 충돌하지 않는다. 설정에 저장되는 속성 이름은 기존과 같은 한글(`PROPERTY_ITEM_TYPES` 등)이므로 `report_setting`과 빌더가 영향받지 않는다.
- **적용 범위**: 멤버스와 닐슨 모두. 고객 세그먼트·매장 선택은 이번 범위가 아니다(기존 본문 안내 유지).

## 닐슨 지역 구분 · 속성 값 필터 (fip-llm-qa 리포트 빌더)

- **대화 `report_setting` JSON 키** (`llm_conversation.conversation`의 chat_history 항목): `market_split`, `market_auto`와 같은 위치에 `region_split`, `region_auto`(bool)를 둔다. 키가 없는 기존 대화는 False로 복원한다. webserver는 이 키를 읽지 않는다(확인 필요).
  - `region_split`: 사용자가 지역별로 나누어 비교하려는 질문. 지역 이름이 없으면 마켓의 지역마켓분석그룹 지역 전체를 자동 선택하고 `region_auto=true`로 표시한 뒤, 리포트 생성 안내(`getCategoryNotice`)에 알린다.
  - '전국 오프라인 (식자재 제외)'는 식자재 제외 제한 지역을 합쳐 1개까지만 고를 수 있어, 제한 대상이 아닌 13개 지역과 '서울 오프라인+경기 오프라인' 1개, 총 14개를 자동 선택한다(기획 확정).
  - 마켓별과 지역별 구분이 한 질문에 함께 나오면 마켓 분할만 적용한다(동시 분할은 추후 결정).
- **`report.settings` 구성**: 지역 구분이면 지역 항목이 관심그룹(아이템마다 하나씩)이고 상품군은 상품 필터가 된다. 지역 관심그룹이 불가능한 리포트(`dimensions`의 지역 관심그룹이 X, 예: 파레토 분석)는 지역을 필터로만 넣는다. `report` 테이블 컬럼과 `AnalysisStatus`는 변하지 않는다.
- **속성(제조사·브랜드·서브브랜드·용량 등)**: 사용자가 특정 값을 말해도 그 값으로 한정하지 않는다(2026-11-09 변경, 이전의 `"세그멘테이션: 값"` 값 지정 규칙은 폐지). 세그멘테이션 이름만 **속성 관심그룹**으로 설정하고, 선택한 상품(분류체계)의 모든 값이 그룹이 된다(예: 전국 오프라인 봉지 → 브랜드 360개). 상품군은 상품 필터가 된다. 속성 필터는 쓰지 않으며 이름만 있는 속성 필터는 전체 값 필터라 건너뛴다(4개사Only의 제조사 필터는 별도로 유지). 속성 관심그룹이 불가능한 리포트(`dimensions`의 속성 관심그룹이 X)나 마켓·지역 분할 질문에서는 속성 관심그룹이 비워진다(우선순위: 분할 마켓·지역 > 속성 > 상품). 사용자가 특정 값을 말했는데 한정하지 않은 경우 `property_notice`로 "‘값’으로 한정하지 않고 선택한 상품의 모든 …를 비교 분석합니다"를 안내한다. 멤버스는 변경 없음(세그멘테이션 이름만 받아 전체 값 사용). 아이템이 수백 개로 늘 수 있어 queue-daemon 닐슨 `asm_*`의 처리 시간은 확인하지 못했다.

## cdh 덴드로그램 이미지 (fip-llm이 직접 생성)

fip-llm `report/members/cdh.py`가 `dm_cdh_01.chart_data`(Plotly JSON)와 `dm_cdh_02`로 덴드로그램 이미지를 만들어 LLM에 전달한다. webserver의 화면 캡처(`save_capture`, `temp/cdh_image_{report_id}.jpg`)에 의존하지 않는다.

- 이미지의 리프 라벨은 덴드로그램 순번(`label_index + 1`)만 표기한다. 상품명(`target_display_nm` 등)은 RAW DATA의 `덴드로그램 순번` 컬럼으로 찾는다. 리프가 많아도 LLM 이미지 축소 후 글자가 읽히게 하기 위함이다.
- 의존하는 값: `chart_data.layout.yaxis.tickvals`(리프 위치), `layout.yaxis.side`, `layout.xaxis.autorange`, trace의 `x`/`y`, `dm_cdh_02.label_index`·`target_group`·`target_display_nm`. `tickvals` 개수 = `dm_cdh_02` 행 수, `tickvals[i]` ↔ `label_index=i`여야 한다.
- `dm_cdh_02`는 `asm_cdh.py`에서 `chart_label_df`와 inner join하므로, settings의 target에 없는 `target_group`이 있거나 중복되면 행 수가 `tickvals` 개수와 어긋난다. 이때 fip-llm은 이미지를 만들지 않고 텍스트(RAW DATA)만으로 분석한다.
- `queue-daemon/analysis/members/asm_cdh.py`가 위 구조(`ff.create_dendrogram`의 출력, label_index 순서)를 바꾸면 fip-llm 이미지 생성이 깨진다.
- fip-llm 실행 환경에 `matplotlib`과 한글 폰트(NanumGothic 등)가 필요하다. 이미지를 만들지 못하면 텍스트(RAW DATA)만으로 분석을 진행한다.

## cdh 집계 표 `dm_cdh_03~06`과 엑셀 내려받기 (2026-12-02, vol06 3차)

`queue-daemon/analysis/members/asm_cdh.py`가 `dm_cdh_01·02` 외에 `report_id`별로 아래 표를 만든다(DDL: `include/migration.py`). 입력 순서는 04 → 05 → 06 → 03이고 5,000행씩 나눠 넣는다. 한 표가 실패하면 그 표의 그 리포트 행을 `DELETE`하고 뒤 표는 넣지 않지만 리포트는 완료(status 2)된다. `dm_cdh_01·02` 입력 실패는 오류 종료(99)다.

- `dm_cdh_03` SKU 짝 대체 점수(행 수 = n(n−1)/2), `dm_cdh_04` 나무·가지 번호(2n−1행), `dm_cdh_05` 판매 매장 한정 판정, `dm_cdh_06` 나무에서 빠진 SKU.
- 읽는 쪽: webserver `src/report_xlsx__cdh.php`(시트 2~5가 03~06을 읽고, 시트 6~12는 `webserver/sql/CDH_가공데이터_vol02_261129.sql`을 요청 시점에 실행해 `dm_cdh_02·04·05·06`과 `mnft_alias`를 읽는다). 컬럼 이름·타입을 바꾸면 webserver가 바뀌어야 한다.
  - 03: `target_group1·2`, `rct_both·1·2·total`, `score`, `distance` / 04: `node_id`, `node_type`, `target_group`, `left_id`, `right_id`, `height`, `sku_cnt`, `merge_order`, `label_index`, `limited`, `attach_to`, `attach_rule`, `branch_code`, `scls_nm`
  - 05: `grp_level`, `group_nm`, `group_key`, `store_cnt`, `upper_store_cnt`, `coverage`, `base_store_cnt`, `top_store_cnt`, `conc`, `upper_conc`, `limited`, `judge_sentence`, `amt` / 06: `target_group`, `target_display_nm`, `target_display_c`, `reason`, `amt`, `sales_span_days`
- 시트 2는 03 행 수가 n(n−1)/2(n = 04의 SKU 행 수)와 다르면 '일부만 저장' 안내 한 줄을 낸다. 표가 없는 리포트(옛 리포트)는 시트마다 '집계 표가 없음' 줄을 낸다.
- **`mnft_alias`**(제조사 별칭 사전, DDL `CDH_가공데이터_vol02_261129_별칭사전DDL.sql`)가 두 서버(농심 · LPOINT)에 있어야 시트 6~12가 만들어진다(없으면 시트마다 '만들지 못했습니다' 줄). nongshim DB에는 2026-12-02에 만들었고 LPOINT는 확인 필요.
- 기존 '상품 파라미터 저장' 버튼(`report_view__cdh.php` `buildParamGroups`)은 `user_input1~depth` 중 '판매 매장 한정'으로 시작하는 값, '미분류', '미분류(하위)'가 있는 행을 묶음에서 뺀다(vol06 전처리가 이 글자를 저장하기 때문).

## LLM 사용량(`token_usage`)과 요금 계산 (2026-11-12)

요금은 **webserver가 호출 1건 단위로 계산**한다. 단가표는 `webserver/config/llm_pricing.php` 한 곳이 소유하고, fip-llm·fip-llm-qa는 단가를 알 필요 없이 **정확한 사용량과 모델명만** 기록한다.

### 호출 1건의 `token_usage` (chat_history 항목, `llm_tokens` 등 저장 위치는 기존과 같다)

| 키 | 의미 | 비고 |
|---|---|---|
| `model_name` | **실제 호출한 모델명** (`response_metadata.model_name`, 없으면 그 호출에 쓴 LLM 객체의 모델명) | 빈 문자열 금지. 날짜 접미사가 붙을 수 있다 (`gpt-6-luna-2026-…`) |
| `input_tokens` (= `prompt_tokens`) | 입력 토큰 **전체** (캐시 읽기·쓰기 토큰 포함) | webserver는 둘 중 있는 것을 읽는다 (기존 방식 유지) |
| `output_tokens` (= `completion_tokens`) | 출력 토큰 (추론 토큰 포함) | |
| `input_token_details.cache_read` | 입력 중 캐시 적중 토큰 | 없으면 0. 입력에 **포함된** 값이다 (이중 합산 금지) |
| `input_token_details.cache_creation` | 입력 중 캐시 쓰기 토큰 | 없으면 0. 입력에 포함된 값. Anthropic만 해당 |
| `input_token_details.ephemeral_5m_input_tokens` / `ephemeral_1h_input_tokens` | Anthropic 캐시 쓰기의 5분/1시간 구분 | 있으면 `cache_creation` ≥ 이 둘의 합이다. 정규화(fip-llm, fip-llm-qa 공통)는 `cache_creation = max(cache_creation, 5m + 1h)`로 채운다(langchain-anthropic은 TTL 키가 있으면 `cache_creation`을 0으로 비운다). 단가가 다르므로(5분 ×1.25, 1시간 ×2) webserver는 5m/1h를 각각 그 단가로 계산하고, `cache_creation`이 둘의 합보다 크면 **초과분은 5m 단가**로 계산한다. 5m/1h 키가 없으면 `cache_creation` 전체를 5m 단가로 계산한다 |
| `estimated` | `true`이면 tiktoken 등 추정치 | 실제 `usage_metadata`가 없을 때만 사용. webserver가 "추정" 표시 |
| `finish_reason` | 기존과 같다 | |

- 하위 호환: 위 필드가 없는 옛 `token_usage`는 `input_token_details`를 0으로 보고 계산한다.
- 모델이 질문별(`llm_model`)로 섞이므로 **분석 전체를 모델 하나로 간주하지 않는다.** webserver가 호출별로 계산해 모델별로 합산한다.
- Anthropic은 langchain의 `input_tokens`가 `input + cache_read + cache_creation`의 합이다(검증 필요). OpenAI의 `cache_read`도 입력에 포함된 값이다. 계산은 `(입력 - cache_read - cache_creation) × 입력가 + cache_read × 캐시읽기가 + cache_creation × 캐시쓰기가`.

### webserver가 만드는 집계 (`llm_analysis.php`의 `$token_usage`)

기존 키(`prompt_tokens`, `completion_tokens`, `total_tokens`, `embedding_tokens`, `reranker_search_count`, `model_name`, `source_*`)는 유지하고 아래를 추가한다.

- `by_model[모델명] = {in, out, cache_read, cache_creation, usd, priced}` — `priced=false`면 단가 미등록 (표시 "단가 미등록", 합계에서 제외).
- `cost_usd` — 호출별 계산의 합. 임베딩·리랭커·근거 인용 포함.
- 환율은 `llm_pricing.php`의 `usd_krw`(1400)를 쓴다. 단가는 호출 시점이 아니라 **분석이 생성된 날짜(`from` 시행일 이력)** 기준으로 고른다.

- `by_model[..]`에는 `estimated`(추정치가 하나라도 섞였는지)도 담는다. 근거 인용(`purpose=summary_source`) 호출도 `by_model`과 `cost_usd`에 합산하되, 분석 본문의 `model_name`과 합계 토큰에는 넣지 않고 `source_*`에만 따로 둔다.
- **미등록 처리는 호출 단위다.** 한 호출이라도 미등록이면 그 모델의 `priced=false`(화면 "단가 미등록")이고, 같은 모델의 등록된 호출 금액은 `usd`·`cost_usd`에 남는다. 미등록 호출만 0으로 빠진다. 입력·출력·캐시 토큰이 모두 0인 호출은 집계하지 않는다(모델명이 비어도 `by_model`을 만들지 않는다).
- 옛 `token_usage`처럼 `model_name`이 없는 항목은 기본 모델로 가정하지 않고 "단가 미등록"으로 표시한다.
- 분석 비용 버튼 속성 `usage_cost`: `htmlspecialchars`로 인코딩된 JSON `{by_model, llm_usd, embedding_usd, reranker_usd, cost_usd, has_unpriced, usd_krw}`. 속성이 없는 옛 HTML은 토큰 수만 표시한다.
- 입력이 구간 상한(`max_in`)을 넘는데 그 위 구간 단가를 모르는 모델(OpenAI 272K 초과 중 미확인 모델)은 "단가 미확인"으로 미등록 처리한다.
- 분할·이어받기 응답을 합치는 `sumTokenUsage`(fip-llm)와 SQL 답변·라우터의 사용량 합산(fip-llm-qa `_sum_usage`)은 `input_tokens`/`output_tokens`뿐 아니라 `input_token_details`의 모든 숫자 키(`cache_read`, `cache_creation`, `ephemeral_5m_input_tokens`, `ephemeral_1h_input_tokens`)도 함께 합산한다. 라우터 `_token_usage`도 5m/1h 키를 버리지 않는다.

### 단가표 규칙 (`llm_pricing.php`)

- 최상위 키: `usd_krw`(1400), `embedding_usd_per_1m`(0.13), `reranker_usd_per_1k`(2), `models`.

- 모델 항목: `provider`, `aliases`, `prices[]`(시행일 `from`별 `tiers[]`: `max_in`, `in`, `out`, `cache_read`, `cache_write_5m`, `cache_write_1h`), `verified_at`, `source`.
- 모델명은 **정확 일치 → 가장 긴 접두사 일치** 순으로 찾는다. 못 찾으면 기본 단가로 대체하지 않는다.
- 구간(`tiers`)은 **요청 1건의 입력 토큰**(캐시 토큰 포함)으로 고른다.
- 새 모델 추가는 이 파일에 항목만 넣는다. 공식 단가 페이지와 대조한 날짜를 `verified_at`에 적는다.
- `lib/pptx/a4i/A4iGuard.php`의 `PRICE`는 별도 표이므로 이 파일과 혼동하지 않는다 (통합은 후속 과제).

### 모델 교체 (같은 작업)

- `gemini-3-pro-preview` → `gemini-3.1-pro-preview` (fip-llm·fip-llm-qa의 모델 분기, 설정, 주석; webserver 단가표는 `gemini-3.1-pro-preview`만 등록).

## 리포트 유형 판정 점수 저장 `ali_report_type_score` (2026-11-24 확정·fip-llm-qa 구현, DB 미적용)

- **목적**: 리포트 빌더가 질문마다 JEV로 매기는 리포트별 점수(`noul`, 0~1)를 남겨, 나중에 리포트 선택 임계값을 데이터로 정한다. 분석 전용 — webserver·fip-llm은 읽지도 쓰지도 않는다.
- **판정 규칙(같은 작업에서 변경)**: 후보 조건 `noul > 0.75`(기존 0.65). 상수 `REPORT_TYPE_JEV_THRESHOLD = 0.75`. 닐슨 마진 `NIELSEN_REPORT_TYPE_TOP_MARGIN = 0.1` 유지(후보 최고점에서 0.1 넘게 낮으면 제외, 멤버스는 마진 없음).
- **보완 선택(2026-11-25)**: `noul > 0.75`인 리포트가 하나도 없으면, `noul > 0.65`(`REPORT_TYPE_JEV_FALLBACK_THRESHOLD`)인 것 중 **최고점과 같은 리포트를 모두** 선택한다(소수 4자리 반올림 기준 동점, 마진 미적용). 모든 판정이 실패한 경우(`report_type_judge_failed`)는 보완하지 않는다.
- **쓰는 곳**: `fip-llm-qa`의 `get_report_type_list_by_user_query_use_jev` 한 곳(멤버스 선행 실행·닐슨 직접 실행 모두 이 함수). 호출 1회 = 같은 `request_key`의 여러 행(판정한 모든 리포트, 탈락한 것 포함). 저장 실패는 로그만 남기고 리포트 선택을 막지 않는다.
- **스키마** (질문 × 리포트 한 행):

| 컬럼 | 형식 | 의미 |
|---|---|---|
| `id` | BIGINT AI PK | |
| `rtime` | DATETIME | 기록 시각 |
| `request_key` | CHAR(36) | 함수 호출 1회 식별(uuid) — `used` 갱신과 묶음 분석용 |
| `user_id`, `conversation_id`, `chat_id`, `qa_schedule_id` | 모두 NULL 허용 | 호출부에서 알 수 있는 만큼만 |
| `data_type` | VARCHAR(16) | `members` \| `nielsen` |
| `user_query` | TEXT | 판정에 쓴 질문 |
| `report_name` | VARCHAR(100) | `full_name` |
| `score` | DECIMAL(5,4) | JEV noul, 판정 실패는 0 |
| `threshold`, `top_margin` | DECIMAL(5,4) | 그때 적용한 값(멤버스 `top_margin`은 NULL) |
| `selected` | TINYINT(1) | 임계값·마진 통과 여부(보완 선택은 0 — 임계값 분석 오염 방지) |
| `selected_by` | VARCHAR(16) NULL | `threshold`(임계값 통과로 선택) \| `fallback`(보완 선택) \| NULL(미선택). 기존 테이블은 `ALTER TABLE ali_report_type_score ADD COLUMN selected_by VARCHAR(16) NULL AFTER selected` |
| `used` | TINYINT(1) NULL | 최종 생성에 쓰였는지(체인·분할·사용자 수정 반영 뒤 갱신, 못 정하면 NULL) |

- 인덱스: `(rtime)`, `(conversation_id, chat_id)`, `(report_name, score)`, `(request_key)`.
- **구현 메모**: DDL은 `fip-llm-qa/sql/ali_report_type_score.sql`. `chat_id`·`qa_schedule_id`는 현재 NULL(호출 경로에서 못 얻음). `used`는 최종 목록 확정 뒤 `request_key`로 갱신 — 신상품 체인이 성과 리포트를 캘린더로 바꾸면 used=0, 체인이 뒤에 더하는 리포트는 점수 행이 없다. DDL 컬럼 타입(`user_id`·`conversation_id` 등)은 실제 `llm_*` 타입과 대조 전.
- **DDL은 `queue-daemon`·webserver 어디서도 만들지 않는다.** 공유 DB 적용은 사용자 승인 뒤 수동(개인 스키마에서 먼저 시험).

## 벡터 적재 결과 기록 `llm_vector_insert_log` (2026-11-27 · fip-llm 구현, DB 미적용)
- fip-llm이 Ali 깨우기 끝의 `insertVectorStore` 1회당 1행 INSERT한다. 읽는 쪽은 아직 없음(운영 확인용). webserver·queue-daemon·fip-llm-qa 영향 없음.
- **`llm_schedule.status`/`ready_for_qa` 동작은 바꾸지 않는다.** 적재가 일부 누락돼도 지금처럼 완료로 올라가고, 이 테이블과 Slack 알림으로만 남긴다.
- 테이블이 없거나 INSERT가 실패하면 `fip-llm/log/vector_insert_<날짜>.jsonl`에 같은 내용을 한 줄 JSON으로 남긴다(적재 흐름에는 영향 없음).

| 컬럼 | 타입 | 설명 |
|---|---|---|
| `seq` | BIGINT UNSIGNED PK AUTO | |
| `schedule_id` | BIGINT NULL | `llm_schedule.seq` |
| `report_id` | BIGINT | `report.seq` |
| `data_type`, `report_type` | VARCHAR | |
| `result` | VARCHAR(20) | `OK` \| `MISMATCH`(ES 건수≠성공 문서 수) \| `BATCH_FAILED`(실패 배치 있음, 최우선) \| `VERIFY_ERROR`(`es.count` 실패) |
| `generated_count` | INT | 이번에 제출한 문서 수(원본+대화) |
| `es_count` | INT NULL | 적재 후 ES 실제 건수(확인 실패 시 NULL) |
| `raw_count` | INT | 제출 문서 중 원본 문서 수 |
| `failed_batches` | INT | 최종 실패 배치 수 |
| `retried_batches` | INT | 재시도 끝에 성공한 배치 수 |
| `failed_detail` | TEXT | JSON(배치별 예외·status·메시지). 최대 4KB |
| `retry_429_delta` | INT | 프로세스 전체 429 카운터의 적재 시작~종료 증가분. **동시 실행 시 다른 리포트 몫이 섞임** |
| `workers`, `retry_setting` | INT | `VECTOR_INSERT_WORKERS`(기본 6), `VECTOR_INSERT_RETRY`(기본 0) |
| `elapsed_sec` | DECIMAL(10,2) | 적재 소요 시간 |
| `ctime` | DATETIME DEFAULT CURRENT_TIMESTAMP | |

- 인덱스: `(report_id)`, `(schedule_id)`, `(ctime)`, `(result)`.
- **구현 메모**: DDL은 `fip-llm/sql/llm_vector_insert_log.sql`. 공유 DB 적용은 사용자 승인 뒤 수동(개인 스키마에서 먼저 시험). 적용 후 1건 실기록으로 컬럼명 확인 필요.

## 건드리면 안 되는 값

- `llm_schedule.status`/`llm_qa_schedule.status`의 0/1/2/99 의미, `ready_for_qa` 플래그 — webserver 진행률 표시와 fip-llm-qa 완료 판정이 의존.
- `llm_schedule`의 `data_type`, `by_ali_qa`, `llm_conversation_seq`, `build_report_chat_id` — INSERT 주체가 webserver, fip-llm-qa 두 곳이므로 컬럼 추가/변경 시 둘 다 수정.
- `build_report_chat_id` 묶음 단위: 완료 판정(`getCompleteReportByAliQa`, `getCompleteAliWakeupByAliQa`)이 (`user_id`, `llm_conversation_seq`, `build_report_chat_id`)로 리포트를 묶어 센다. 다중 Dimension 분할(위 절)의 모든 변형이 같은 값을 써야 하므로 변형마다 값을 달리 주지 않는다.
- fip-llm-qa의 Ali 깨우기 제외 유형 목록(4곳, 위 4번) — 새 report_type이 Ali 깨우기 대상이 아니면 4곳 모두 추가해야 빌더가 멈추지 않는다.
- `require_param="channel"`, `require_param_channel_list`, `require_param_channel_multi`, `report_setting.channel_confirmed`, `report_setting.selected_channels`, 응답 문장 `채널은 {채널명}으로 한다.`(복수는 `채널은 A, B로 한다.`) — fip-llm-qa(생성·해석)와 webserver(`llm_analysis.php` 선택 UI, `ali.js` 전송)가 의존. 이름이나 문장 형식(단일 문장 형식, 쉼표 구분, 조사 규칙)을 바꾸면 두 곳 모두 수정.
- `require_param="property_segment"`, `require_param_property_list`(`[{value, label}]`), 응답 문장 `상품 속성은 {value}{으로|로} 한다.`, 닐슨 속성 별칭(PACKTYPE·SEGMENT·SUBTYPEA·SUBTYPEB) — fip-llm-qa(생성·해석)와 webserver(`llm_analysis.php` 선택 UI, `ali.js` 전송)가 의존. `value`는 기존 한글 속성 이름과 같아야 하며(설정·빌더가 사용), 목록 구조나 문장 형식을 바꾸면 두 곳 모두 수정.
- 대화 `report_setting`의 `region_split`, `region_auto` 키와 닐슨 속성 규칙(세그멘테이션 이름만 관심그룹, 선택한 상품의 모든 값, 값 지정·속성 필터 미사용) — fip-llm-qa 내부(생성·복원)에서 쓰며, 키 이름을 바꾸면 `ReportSetting` 직렬화와 지연 등록(`deferred_nielsen`) 복원을 함께 수정.
- 두 `fip_mysql_manager.py`(fip-llm, fip-llm-qa)는 별도 복사본이다. 같은 쿼리를 바꿀 때 양쪽 확인.

## 카톡 알람 받기(사용자별 수신 설정, 웹서버 전용 · 2026-11-26)
- `users.abot_kakao_notify tinyint(1) NOT NULL DEFAULT 1` — 1=답변 완료 알림톡을 받음(기본), 0=받지 않음. 웹서버가 A·Bot 입력창 위 「카톡 알람 받기」 버튼(`abot_mode/set_kakao_notify`)으로 바꾼다. 다른 프로젝트는 읽거나 쓰지 않는다.
- 워커(`AbotAnswerNotice::run`)가 **발송 시점**에 이 값을 읽어 0이면 보내지 않는다(질문 뒤에 꺼도 반영, `notified_at`만 남김). 컬럼이 없으면 모두 받음으로 본다.
- 전화번호가 없는 사용자는 버튼을 누르면 로그인 상태에서 번호를 등록(`abot_mode/register_kakao_phone`, 알림 수신 동의 포함)하고 설정이 켜진다.

## 원본 조회 도구 저장 표 (`vector_raw_lookup` · `vector_raw_head` · `vector_raw_row`)

- 정의: `fip-llm/sql/vector_raw_lookup.sql`. 농심(`nongshim`) · LPOINT(`lpoint`) DB 에 사람이 만든다(엔진 · 웹은 표를 만들지 않음).
- 키: `report_id`(= `report.seq`). `wake_seq` = `llm_schedule.seq`.
- 쓰는 쪽: fip-llm(`include/raw_lookup_store.py`, 스위치 `RAW_LOOKUP_STORE`, 기본 꺼짐). 깨우기마다 그 리포트의 머리 · 행을 지우고 다시 넣는다.
- 지우는 쪽: webserver `delete_vector_raw_store()`(`lib/base.php`) — 깨우기 삭제 · 취소, 마이페이지 리포트 · 폴더 삭제, 리포트 삭제, 1년 보존 정리(`cron/delete_old_dm_data.php`). 표가 없으면 건너뛴다.
- 읽는 쪽: fip-llm-qa `raw_lookup.py`(`lookupReport`, 구현 · 상의하기 흐름 미연결). 판정은 `llm_schedule.status = 2 AND ready_for_qa = 1 AND seq = wake_seq`.
- `reason`: `in_progress` · `ok` · `store_failed` · `stale_rerun` · `no_raw`.
- `vector_raw_head.column_notes`: `{row_json 키(DB 칸 이름): 화면 이름}`. 쓰는 쪽 fip-llm, 읽는 쪽 `raw_lookup.py`(합계 행 · 안내 문구의 지표 이름). 없거나 NULL 이면 판매액 · 판매량만 이름을 안다.
- `vector_raw_row.group_code` · `pair_code`(2026-12-04): 상품 코드(`dm_*.target_display_c` · `comp_display_c`). `group_key`(= `target_group`, 내부 키)와 다를 수 있다. 닐슨 주요 지표는 `target_display_c` 가 비어 NULL 이고 `group_key` 가 13자리 코드다. 기존 표는 `fip-llm/sql/vector_raw_lookup_alter_261204.sql` 로 추가(농심 · LPOINT 적용함).

## 근거 고르기용 관심그룹 이름 목록 `vector_focus_group` (2026-12-09 · vol02.2 · 농심 · L.POINT DB 적용, 농심 실측 완료)

- 목적: 상의하기 근거 고르기(vol02.2 설계안 3장 ①)가 질문 속 상품 이름을 그 리포트의 관심그룹 이름과 맞춰 보려면 리포트별 (번호, 이름) 목록이 필요하다. 리포트 설정(`report.settings`)의 `target`에는 속성 · SKU 목록 리포트의 이름이 없다(ETL이 결과 컬럼으로 만듦). 그래서 깨우기 엔진이 가공 청크를 만들 때 쓴 값을 그대로 저장한다.
- 정의: `fip-llm/sql/vector_focus_group.sql`. 농심(`nongshim`) · LPOINT(`lpoint`) DB 에 사람이 만든다(엔진 · 웹은 표를 만들지 않음). **적용 상태(2026-12-09): 농심 DB 적용 · 엔진 · 질문 쪽 배포 · 설정 켬(실측 — 주요 지표 · 취급률 · Gain & Loss · 닐슨 신상품 성과 비교 · CDH 리포트, 근거 고르기 시간 0.7 ~ 1.6초). L.POINT 는 2026-12-09 사용자가 농심과 동일하게 반영함(표 · 배포 · 설정 — 실측 로그는 아직 없음)**(반영 순서 · 확인 항목은 `docs/기능 요구 사항/백터고도화/전달용_벡터적재고도화_vol02.2_261204/06_LPOINT_반영_체크리스트_261209.md`).

| 컬럼 | 타입 | 설명 |
|---|---|---|
| `report_id` | BIGINT NOT NULL | `report.seq` |
| `wake_seq` | BIGINT NOT NULL | 이 행을 쓴 깨우기의 `llm_schedule.seq` |
| `group_no` | INT NOT NULL | 청크 머리의 `관심그룹_번호`(0 = 상위그룹 기준 행) |
| `group_name` | VARCHAR(512) NOT NULL | 청크 머리 `- 관심그룹 :` 값과 같은 글자 |
| `group_code` | VARCHAR(64) NULL | 가공 행의 코드 칸(`코드`). 없으면 NULL |

- PK `(report_id, wake_seq, group_no)`, 인덱스 `(report_id)`.
- 쓰는 쪽: fip-llm. 원본 행 저장(`raw_lookup_store`)과 같은 자리(ES 적재 뒤 · 완료 표시 전)에서 가공 청크를 만들 때 모은 (번호, 이름, 코드)를 저장. 스위치 `FOCUS_GROUP_STORE`(기본 꺼짐, 꺼짐이면 쿼리 없음). 다시 깨우면 그 리포트의 옛 행을 지우고 새로 넣는다. 저장 실패 · 표 없음은 깨우기 실패가 아니다(예외를 밖으로 올리지 않음).
- 읽는 쪽: fip-llm-qa 근거 고르기(`focus_target.py` · `focus_context.py`, 스위치 `FOCUS_CONTEXT_ENABLED`; 화면 Q&A `ALI1` 은 대상 아님 — 상의하기 `ALI2` · `ALI3` 리포트별 분석만). 판정은 `llm_schedule.status = 2 AND ready_for_qa = 1 AND seq = wake_seq`일 때만 쓴다. 목록이 없거나 어긋나면 지금 동작으로 간다(로그 `fallback=no_groups`).
- 머리 줄이 없는 유형(신상품 캘린더 · 신상품 성과 비교 · 중복 구매 · 재구매 · Loyalty · Loyalty 고객 유형 · 신상품 성과 분해 · CDH): 엔진이 표의 이름 칸(머리글에 '관심그룹'이 들어 있되 key · 코드 · 번호 칸, 개수 · 이름 목록 칸(`해당 관심그룹 수` · `해당 관심그룹`), 수치 칸(매출 · 비중 · 고객 수) 제외. 이름 칸의 숫자 · 비율 · `N/A` 값도 제외 — 2026-12-10)에서 이름을 읽어 **표 순서 번호 `10001`~(`TABLE_NO_BASE` = 10000)** 로 저장한다. 머리 줄 가공 청크가 하나도 없는 유형(신상품 성과 비교)은 가공 청크 대신 **원본 표 청크**(`raw_data_for_vector`, 행마다 머리글 + 한 행)의 이름 칸에서 읽는다(2026-12-09 `fip-llm` `27a0bf6`). 머리 줄이 있는 유형은 번호 `1`~ 만 저장하고 표 이름은 이미 있는 이름이 아닐 때만 `10001`~ 로 더한다. 번호 `10001`~ 은 순서 번호일 뿐 판매액 순위가 아니므로 읽는 쪽은 경쟁 대상 순위로 쓰지 않는다. 같은 이름이 번호 둘에 들어갈 수 있다(같은 이름 · 다른 상품 코드 — 읽는 쪽은 이름으로 조회).
- 지우는 쪽(제안, webserver — 이 작업 범위 밖): `delete_vector_raw_store()`와 같은 경로(깨우기 삭제 · 취소, 마이페이지 리포트 · 폴더 삭제, 리포트 삭제, 1년 보존 정리)에서 이 표도 지워야 한다. 표가 없으면 건너뛴다. webserver 반영 전에는 행이 남지만 `wake_seq` 판정으로 읽히지 않는다.
- `관심그룹_번호` 기준은 유형마다 다르다(대부분 판매액 큰 순, 일부는 고객 수 큰 순). 이 표는 번호를 그대로 저장할 뿐 기준을 정하지 않는다.
