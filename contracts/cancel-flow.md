# 취소(Cancel) 계약 — ABot 대화 취소 / 리포트 취소 / ABot 깨우기 취소

**상태: 구현 완료, 계약 검증 완료 (2026-11-13). 4개 저장소 모두 미커밋이다. 아래 8절의 결정 대기 항목이 남아 있다.** 요구사항: `docs/기능 요구 사항/ABot 대화하기 취소 기능/ABot 대화하기 취소.md`.
"확인 필요"는 코드 읽기로만 판단했거나 아직 확인하지 못한 부분이다. `report-table.md`, `llm-tables.md`의 해당 절에서 이 문서를 참조한다.

## 1. 취소의 세 종류

| 종류 | 트리거 | 대상 | 방식 |
|---|---|---|---|
| 리포트 취소 | 진행 사항 점검 화면 진행중/대기 탭, 우클릭 삭제 (기존) | `report` 1행 | `status` 0·1 → `-1` |
| 깨우기 취소 | 개별 리포트 창의 삭제 아이콘 (기존) | `llm_schedule` 1행과 그 분석 결과 | 행 삭제 (취소와 삭제는 같은 동작) |
| **대화 취소 (신규)** | 대화창 입력창의 취소 버튼 | 한 질문(묶음)이 만든 모든 진행 | 아래 3절 |

묶음 키: `(user_id, llm_conversation_seq, build_report_chat_id)` (`llm-tables.md`의 완료 판정 단위와 같다).

## 2. 상태 값 (신규 값 없음 원칙)

| 테이블 | 취소 표현 | 비고 |
|---|---|---|
| `report.status` | `-1` | 기존 값. 새 값을 추가하지 않는다 |
| `llm_schedule` | **행 삭제** | 기존 동작 유지. 이번 작업에서 `llm_schedule.status=-1`을 새로 쓰지 않는다. 과거 `-1` 행 처리(`deleteFailLlmSchedule`)는 그대로 둔다 |
| `llm_qa_schedule.status` | **`-1` (신규)** | 현재 계약은 0/1/2/99. 이 값이 추가된다. fip-llm-qa 폴링은 `status=0`만 가져가므로 대기 중 취소는 시작되지 않는다. 진행 중 취소는 워커가 단계 사이에 확인한다 |

**대화 취소 표시 (2026-11-13 확정)**: 리포트 생성·깨우기 단계에서는 이 질문을 등록한 `llm_qa_schedule` 행이 이미 `status=2`다. 그래서 웹이 `report`/`llm_schedule`만 취소하면 데몬이 개별 취소와 대화 취소를 구분할 수 없다. 규칙:
- webserver `cancel_conversation`은 `report`(0/1)나 `llm_schedule`(0/1)을 하나라도 취소했으면, **그 대화의 가장 최근(`seq` 최대) `qa_type='A4I'` 행을 상태와 무관하게 `-1`로 표시**한다(이미 2여도). `status IN (0,1)`인 행을 `-1`로 바꾸는 기존 동작은 그대로이고, 이 표시는 거기에 더하는 것이다.
- fip-llm-qa 데몬은 **"그 대화의 최신 `A4I` 행이 `-1`"이면 대화 취소로 본다.** 대화 취소로 판정되면 재사용 리포트가 있어도 종합분석을 하지 않고 취소 안내만 붙인다. 최신 행이 아니면(그 뒤에 새 질문이 등록됨) 대화 취소로 보지 않는다.
- 한계: 취소 표시 직후 데몬이 처리하기 전에(폴링 약 5초) 같은 대화에 새 질문이 등록되면 표시가 최신 행이 아니게 된다. 웹은 취소 중에는 전송을 막고 있어 드문 경우다.

> `llm_qa_schedule.status=-1` 추가는 `report-table.md`의 "건드리면 안 되는 값"과 같은 성격이다. webserver(폴링 응답), fip-llm-qa(워커·빌더 데몬) 양쪽이 해석한다. fip-llm은 `llm_qa_schedule`을 읽지 않는다(2026-11-13 contract-reviewer가 fip-llm 전체 grep으로 확인).

## 3. 대상 판정 규칙

**"진행 중이거나 대기 중인 것만 취소하고, 완료된 것은 건드리지 않는다."**

| 객체 | 취소 대상 | 취소하지 않음 |
|---|---|---|
| `report` | `status IN (0,1)` | `2`(완료), `99`(실패) |
| `llm_schedule` | `status IN (0,1)` | `2`(완료), `99` |
| `llm_qa_schedule` | `status IN (0,1)` | `2`, `99` |

- **재사용 리포트는 취소·삭제하지 않는다.** 재사용 조건은 `report.status=2`뿐이다(`findSameReport` → `getReportList(..., 2, ...)`). 따라서 `status IN (0,1)`인 리포트는 모두 그 묶음이 새로 만든 것이고, 별도의 "새 리포트" 표시는 필요 없다. 위 규칙만으로 재사용 리포트가 제외된다.
- **완료된 깨우기의 데이터는 삭제하지 않는다.** 대화 취소로 깨우기 단계에 있어도, 이미 완료된 `llm_schedule`, `llm_analysis`, 벡터DB는 그대로 둔다. **개별 깨우기는 두 엔드포인트로 나뉜다 (2026-11-13 확정)**: `delete_analysis`는 개별 리포트 창의 삭제 아이콘(`ali_analysis_view.js`)이 쓰는 **사용자의 분석 삭제**라 완료된 분석도 지우는 기존 동작을 유지한다(소유자 확인만 추가). 취소는 `cancel_analysis`가 맡으며 `status IN (0,1)`일 때만 처리하고 완료된 것은 "이미 완료되었습니다"로 응답한다. 요구사항의 "취소와 삭제는 같은 동작"은 이 구분과 충돌하지 않는다: 대화 취소 중에는 완료된 깨우기 데이터를 지우지 않는다는 뜻이다.
- **완료된 새 리포트(`report.status=2`)도 대화 취소로 지우지 않는다.** 내 폴더에 남는다(2026-11-13 확정).

## 4. 대화 취소 동작

입력: `llm_conversation_id`(대화 seq)와 사용자 세션의 `user_id`. 서버는 해당 대화의 **현재 진행 중인 묶음**을 찾는다.

1. `llm_qa_schedule`: 그 대화·사용자의 `status IN (0,1)` 행을 `-1`로 바꾼다.
2. `report`: 묶음 키가 일치하고 `status IN (0,1)`인 행을 `-1`로 바꾼다. (queue-daemon `processCleaner`가 PID를 kill한다)
3. `llm_schedule`: 묶음 키가 일치하고 `status IN (0,1)`인 행을 삭제한다. 삭제는 기존 `delete_analysis`와 같은 범위(`llm_analysis`, `llm_analysis_process`, 벡터DB)이되, **완료되지 않은 행에 대해서만** 한다.
4. 묶음 처리 완료 표시: 묶음의 `report.by_ali_qa`(1→2), `llm_schedule.by_ali_qa`(1→2)를 올려 완료·실패 판정이 이 묶음을 다시 잡지 않게 한다(`llm-tables.md`의 멱등성 규칙과 같다).
5. **종합분석으로 넘어가지 않는다.** fip-llm-qa 빌더 데몬은 `llm_qa_schedule=-1`인 묶음에 대해 완료 판정, 실패 판정, `assignJob`을 모두 건너뛴다. 재사용 리포트가 있어도 진행하지 않는다.
   - **기존 규칙과의 충돌**: `llm-tables.md`의 "취소(`-1`)와 제외 유형" 절은 재사용 리포트가 있으면 취소만 남아도 종합분석을 진행한다. 이 규칙은 **개별 리포트 취소(진행 사항 점검 화면)에만** 남기고, 대화 취소에는 적용하지 않는다. `fip-llm-qa/tests/completion/*`의 `-1` 테스트를 이에 맞춰 수정한다.
6. 취소 안내 메시지를 대화에 붙인다. **데몬(fip-llm-qa)만 쓴다**(`conversation` JSON 읽고-쓰기 경쟁을 막기 위해 webserver는 쓰지 않는다).
   - 형식: `role=assistant`, `analysis_status=null`, `analysis_progress_message=0`, `require_param=null`, `report_setting={}`, `report_info_list=[]`, `content`="요청하신 작업이 취소되었습니다." (2026-11-13 확정. 개별 리포트 취소로 묶음이 끝난 경우의 기존 문구 "요청하신 리포트가 취소되어 분석을 진행하지 않았습니다."는 그대로 둔다)
   - `analysis_status`를 비우는 이유: webserver 폴링은 "마지막이 assistant이고 `analysis_status`가 null/''"일 때만 멈춘다(`llm_analysis.php` `analysis_conversation_status()`, `ali.js`의 폴링 종료 조건). `fail_build_report` 등 다른 값을 쓰면 폴링이 끝나지 않을 수 있다.

### 단계별로 서버가 하는 일

| 취소 시점의 단계 (`analysis_status`) | 취소 후 |
|---|---|
| 세팅 중 (`ready`, `require_param`, `build_report`) | `llm_qa_schedule=-1`. 워커는 LLM 호출·단계 사이에서 확인해 중단하고 `report`를 INSERT하지 않는다. 진행 중이던 LLM 호출 결과는 버린다 |
| 리포트 생성 (`insert_schedule_report`) | 묶음의 `report` 0/1 → `-1`. 완료된 것은 유지 |
| 깨우기 (`insert_schedule_ali_wakeup`) | 완료되지 않은 `llm_schedule` 삭제. 완료된 것은 유지. 종합분석 진행 안 함 |
| 종합분석 (`make_answer_for_you`) | `llm_qa_schedule=-1`. 워커는 질문 단위로 확인해 중단한다 |

## 5. 개별 취소 (기존 동작)와 이번에 고치는 점

| 항목 | 현재 | 변경 |
|---|---|---|
| 리포트 취소 `delete_in_progress__pending` (`report.php`) | `status IN (0,1)`만 `-1`로 변경 (OK). **소유자 확인 없음** | `user_id` 일치 조건 추가 |
| 깨우기 `delete_analysis` (`llm_analysis.php`) | `report_id`만으로 삭제. 소유자 확인 없음 | `llm_schedule` 행이 있으면 `user_id` 확인만 추가(완료 분석 삭제는 유지). 취소는 신규 `cancel_analysis`(상태 가드 포함) (2026-11-13 구현) |
| `worker.py:115` (exit 0인데 status≠2 → 99) | `AND status <> -1` 없음 | 가드 추가. 취소가 99로 덮어써지지 않게 한다 |
| `asm_*`의 `updateReportStatus(2)` | `-1`을 덮어쓰는지 확인 필요 | 덮어쓰면 `AND status <> -1`(또는 `IN (0,1)`)을 추가 |
| `thread_id` 기록 전 취소 | PID가 없어 kill되지 않고 끝까지 실행 | subprocess 시작 직후 status 재확인, `-1`이면 즉시 종료 |
| `processCleaner.py` 주기 | 낮 10초 / 저녁 30초 / 새벽 60초 | 취소 확인은 더 짧은 주기로(값은 queue-daemon에서 결정) |
| `queueDaemon.py` 대기→진행 전환 | `UPDATE ... SET status=1`에 조건 없음 (SELECT와 UPDATE 사이에 취소된 행이 1로 되살아남) | `AND status = 0` 추가 (2026-11-13 구현) |
| `worker.py` 시작 전 | 대기열에서 꺼낸 뒤 취소돼도 프로세스를 시작함 | Popen 전과 `thread_id` 기록 직후에 status를 다시 읽어 `-1`이면 시작하지 않거나 프로세스를 종료한다. 이때 status는 99로 바꾸지 않는다 (2026-11-13 구현) |
| fip-llm 취소 반영 | 질문 단위로 `checkScheduleAlive`(행 존재 확인)만 한다 | 삭제 방식이므로 판정 로직은 유지. 대신 `llm_analysis` upsert와 벡터DB 적재 **직전에도** 확인한다(삭제 뒤 되살아나지 않게). **구현 완료**: 커밋 `206507c`(fip-llm)가 `insertLLMAnalysis`/`insertLLMAnalysisProcess`를 `llm_schedule` 존재 시에만 삽입하게 하고(삭제 시 `SCHEDULE_DELETED` 반환), 적재 직전·직후에 재확인한다. 2026-11-13 추가로 적재 직후 정리에 `deleteReportInfoData`(search-report, search-title-vector-store)를 더했다. 긴 LLM 호출 도중에는 중단하지 못하고 질문이 끝난 뒤 저장 직전에 감지한다 |

## 6. webserver 응답·UI 규약

- 모든 취소 응답은 **영향 행 수 0이면 에러가 아니라 "이미 완료되어 취소할 수 없습니다"**를 반환하고, 화면은 서버 상태를 다시 읽는다(취소 직전 완료되는 경쟁 대비).
- 취소 버튼 표시 조건: **사용자가 질문을 보냈고 응답(assistant, `analysis_status` null)을 받기 전**. 이 구간에서 전송 버튼을 취소 버튼으로 바꾼다.
  - 표시 여부는 JS 변수에만 의존하지 않고 폴링 응답/대화 상태에서 복원한다(새로고침, 다른 탭 대응).
  - 취소 버튼이 보일 때 입력은 허용하고 전송은 하지 않는다. **Enter 전송은 전송 버튼이 보일 때만** 한다. `is_waiting_answer`(`ali.js`, `ali_analysis_view.js`)를 이 조건에 맞춘다.
  - 취소 버튼을 누르면 즉시 "취소 중…"으로 바꾸고 중복 클릭을 막는다.
- 전체 입력을 막던 스피너는 제거하고, 진행 문구 앞에 `webroot/thumbnail/spinner_02.gif`를 줄여서 붙인다.

## 7. 영향 프로젝트와 순서

| 순서 | 담당 | 변경 |
|---|---|---|
| 0 | 오케스트레이터 | 이 문서 확정, `report-table.md`/`llm-tables.md`의 참조 갱신 |
| 1 | `queue-daemon-dev` | 5절의 worker 가드, `asm_*` 확인, thread_id 경쟁, 취소 주기 |
| 2 | `webserver-dev` ∥ `fip-llm-dev` | 소유자·상태 가드, 대화 취소 엔드포인트, UI / 깨우기 쓰기 직전 확인 |
| 3 | `fip-llm-qa-dev` | `llm_qa_schedule=-1` 처리, 대화 취소 시 종합분석 중단, 안내 메시지, 테스트 수정 |
| 4 | `contract-reviewer` | 계약 검증 |

## 8. 확인 필요 / 확정 필요

1. (확정) 대화 취소는 완료된 새 리포트(`status=2`)를 남긴다. 3절.
2. (확정) 취소 안내 문구. 4절.
3. (확정) 요구사항 15행의 끊긴 문장은 오기로 무시한다. 개별 리포트 취소는 기존 동작을 유지한다(4절 5번).
4. `-1`인 `report` 행이 내 폴더 등 목록에 어떻게 보이는지 (숨김/삭제 여부).
5. 취소 시 부분 `dm_*` 데이터, `llm_tokens` 정리 범위.
6. `llm_qa_schedule`을 fip-llm이 읽지 않는지, 종합분석(`assignJob`)이 `llm_qa_schedule` 행과 어떻게 연결되는지(`ali_report_builder_daemon.py`).
7. 개인 `report_table_nm`/`schedule_type` 환경에서의 테스트 범위(공유 환경 보호).

## 9. webserver 엔드포인트 규격 (2026-11-13 구현, fip-llm-qa가 의존)

**`POST ./llm_analysis/cancel_conversation`** — 요청 `llm_conversation_id`(int)와 선택 `llm_qa_schedule_id`(int), 둘 중 하나는 필수. 사용자는 세션. `llm_qa_schedule_id`는 첫 질문이 `conversation_id=0`으로 INSERT되고 데몬이 나중에 채우므로 대화 생성 전 취소를 위해 추가했다.
1. `llm_qa_schedule`: 사용자·`schedule_type`·`qa_type='A4I'`·`status IN (0,1)`이고 대화 seq 또는 `llm_qa_schedule_id`가 일치하는 행을 `-1`.
2. `report`: `user_id`, `llm_conversation_seq`, `by_ali_qa=1`, `status IN (0,1)` → `-1`. `build_report_chat_id`는 쓰지 않는다. 대화에 진행 중인 묶음이 하나뿐이라는 가정이다(서버가 `isBuildingReportConversation`으로 새 질문을 막는다).
3. `llm_schedule`: 같은 조건의 `status IN (0,1)` 행을 삭제하고 `llm_analysis`, `llm_analysis_process`, 벡터DB를 정리한다. 완료(2)는 유지.
4. 위 2·3에서 하나라도 취소했으면 대화의 최신 `A4I` 행을 `-1`로 표시한다(2절 "대화 취소 표시").
5. `by_ali_qa`, `llm_conversation.conversation`은 건드리지 않는다(데몬만 쓴다).
- 응답은 `result=true`. `response_data={cancelled_count, already_done, msg, cancelled:{qa_schedule, report, llm_schedule, marked_latest_qa}, warnings}`. `marked_latest_qa`(0|1)는 `already_done=false`일 때만 있고 `cancelled_count`에는 들어가지 않는다. 영향 0건이면 `already_done=true`와 "이미 완료되어 취소할 수 없습니다." 입력 없음·DB 오류일 때만 `result=false`.

**`POST ./llm_analysis/cancel_analysis`** — 요청 `report_id`. `llm_schedule` `status IN (0,1)`일 때만 삭제·정리. 응답 `response_data={cancelled_count, already_done, msg}`.

**폴링 응답**: `analysis_qa_item_status`는 `llm_qa_schedule.status=-1`에 `stop_polling=true`를 주고(`A4I`이면 현재 대화 데이터 포함), `load_conversation`은 `pending_llm_qa_schedule_id`(이 사용자·대화의 `A4I` 대기·진행 중 최대 `seq`, 없으면 null)를 준다.

**소유자 확인**: `report`/`llm_schedule`/`llm_qa_schedule`의 `user_id`와 세션 사용자를 비교한다. `delete_analysis`는 `llm_schedule` 행이 있으면 그 `user_id`, 없으면 `report.user_id`로 확인한다(2026-11-13 보강). 관리자·공유 예외는 없다. 공유받은 사용자가 남의 분석을 `delete_analysis`로 지우던 것이 막히므로 허용 여부는 결정이 필요하다(8절).

## 10. 구현 현황 (2026-11-13)

| 프로젝트 | 상태 |
|---|---|
| queue-daemon | 구현 완료 (미커밋) |
| fip-llm | 구현 완료 (`206507c` + 미커밋 1줄) |
| webserver | 구현 완료 (미커밋). 2절 "대화 취소 표시"는 `cancel_conversation` 4)단계에 구현됨. `ali.js` 문법 검사 미실시(`node` 없음), 브라우저 확인 미실시 |
| fip-llm-qa | 구현 완료 (미커밋). 오프라인 테스트 62개 통과(가짜 DB). 워커 `analysis_a4i_qa*` 중단 경로와 `AliReportBuilderWorker.analyze` 취소 중단은 LLM이 필요해 코드 읽기로만 확인 |

## 8-추가. 결정 대기 (2026-11-13)

- 공유받은 사용자가 남의 분석을 `delete_analysis`로 지우던 것이 소유자 확인으로 막힌다. 공유 사용자의 삭제를 허용할지 결정이 필요하다.
- 첫 질문 직후 새로고침하면 대화 행이 아직 없어 취소 버튼이 복원되지 않는다.
- `ali.js` 문법 검사와 브라우저 확인이 필요하다(`node` 없음).

## 11. fip-llm-qa 구현 요약 (2026-11-13)

- **대화 취소 판정**: `fip_mysql_manager.py` `isConversationCanceled(user_id, conversation_id)` — `llm_qa_schedule`에서 `user_id`, `conversation_id`, `qa_type='A4I'`, `schedule_type` 일치 행 중 `ORDER BY seq DESC LIMIT 1`의 `status=-1`. 행이 없거나 조회 실패는 취소가 아니다.
- **데몬**: `ali_report_builder_daemon.py` `run()`이 `checkCanceledConversation()`을 **가장 먼저** 호출한다. 처리 순서는 (1) `llm_schedule`, `report`의 `by_ali_qa` 1→2 (2) 마지막 항목이 같은 안내가 아니면 안내 한 번 (3) 종합분석 미시작. 완료·실패 판정 5곳과 `startFinalAnswer`는 취소 대화를 건너뛴다.
- **안내를 붙이는 곳은 데몬 한 곳뿐**이다(`append_failure_message(..., once=True)`). 워커는 중단만 하고 대화에 쓰지 않는다. 세팅 중 취소로 질문이 대화에 저장되지 않은 경우는 안내를 붙이지 않고 웹이 `stop_polling`으로 끝낸다.
- **INSERT 차단**: `insertLlmSchedule`, `insertReport`, `insertReportDump`는 INSERT 직전에 대화 취소면 하지 않는다.
- **워커**: `updateScheduleStatus`는 `AND status <> -1`, 폴링은 `claimSchedule`(`status=0`일 때만 1로). 단계 경계(`isCanceled`)에서 -1이면 결과를 쓰지 않고 종료한다.
- **한계**: 데몬 시작 후 60초 동안 최신 A4I가 -1이고 마지막 항목이 system인 과거 대화에 안내가 한 번 붙을 수 있다(배포 시 일회성). 워커와 데몬이 같은 대화 JSON을 동시에 읽고 쓰는 좁은 경쟁은 막지 못한다. 개별 깨우기 QA(`qa_type=ali`)는 취소 단계 확인을 넣지 않았다.

## 12. 계약 검증 결과와 후속 (2026-11-13, contract-reviewer)

- **환경 전제 (차단급, 코드 결함 아님)**: 취소가 동작하려면 webserver `config::$llm_qa_schedule_type`·`$llm_schedule_type`, fip-llm-qa `SCHEDULE_TYPE`, fip-llm `SCHEDULE_TYPE`이 **같은 값**이어야 한다. 취소 표시(webserver)와 판정(fip-llm-qa)이 `schedule_type`으로 조회하므로 값이 다르면 판정이 영원히 걸리지 않는다. 검증 시점에 로컬 설정에서 webserver와 fip-llm-qa 값이 서로 다른 것으로 보였다(값은 기록하지 않는다). 개인 환경이 의도적으로 다른 것인지 확인하고, 배포·테스트 전에 일치시킨다.
- **후속 후보 (미반영)**:
  1. **(완료 2026-11-13)** queue-daemon `worker.py` `checkReportStatus`: `get_data`가 연결 실패 시 None을 반환하는데 `[0]`으로 바로 접근한다. 새로 `Popen` 전에도 호출되므로 DB 순간 장애에 스레드가 죽어 리포트가 `status=1`로 남을 수 있다. None·빈 결과 방어 필요.
  2. **(완료 2026-11-13, `report.user_id` 대조 추가. 공유 사용자의 정당한 삭제 경로는 코드에 없음)** webserver `delete_analysis`: `llm_schedule` 행이 없으면 소유자 확인이 걸리지 않는다(`getLLMSchedule`이 `report_id`만으로 조회). `report.user_id`와 대조하는 보강 필요.
  3. **(완료 2026-11-13, `result=true` + `already_done=true`)** webserver `report.php` `delete_in_progress__pending`: 영향 0행에 `result=false`를 돌려준다(6절은 정상 응답의 "이미 완료되어 취소할 수 없습니다"). 화면은 응답을 보지 않아 영향 없음.
  4. `ali.js`: 취소 요청 중 첫 QA 행이 `status=2`가 되면 `is_waiting_answer=false` setter가 `is_cancelling`을 풀어 취소 버튼이 잠깐 활성으로 돌아간다(서버가 `already_done`으로 응답하므로 데이터 영향 없음, 브라우저 확인 필요).
  5. fip-llm-qa 데몬 `canceled_seen`이 계속 커진다(키를 지우지 않음).
  6. queue-daemon `analysis/members/gainnloss.py:356`의 로컬 `updateReportStatus`는 큐에서 쓰이지 않는 레거시로 추정(가드 없음).
- **구현 범위 메모**: 6절은 `ali_analysis_view.js`의 `is_waiting_answer`도 맞추라고 적었으나, 개별 리포트 창 QA(`qa_type=ALI`)에는 취소 버튼을 넣지 않았다(13·14절 당시 기준, 2026-11-13 15절에서 넣는 것으로 변경)(요구사항이 ABot 대화 취소이고 개별 창의 삭제 아이콘은 기존 동작 유지).

- **후속 1~3번 구현 메모 (2026-11-13)**
  - 1번: `checkReportStatus`는 None·빈 결과·예외에서 None을 반환한다. 취소 사전 확인 두 곳은 None을 "취소 아님"으로 보고 진행한다. 프로세스 종료 후 확인에서 None이면 `status NOT IN (-1, 2)`일 때만 99로 바꾼다(DB 장애로 이미 완료된 리포트를 99로 덮어쓰지 않기 위함).
  - 3번: `delete_in_progress__pending`의 영향 0행 응답은 `result=true`, `response_data={cancelled_count:0, already_done:true, msg:"이미 완료되어 취소할 수 없습니다."}`다. 호출처 `report_status.js:202`는 `result`를 보지 않고 목록을 다시 읽는다. 소유자 불일치와 이미 완료를 구분하지 않는다(존재 여부 노출 방지).
  - 범위 밖으로 남긴 것: `report.php` `delete()`(리포트 삭제)는 `seq`만으로 DELETE하며 소유자 확인이 없다. 개별 리포트 창의 삭제 아이콘은 소유자가 아니어도 보이고 누르면 에러 문구만 뜬다.

## 13. 진행 중인 그래프 즉시 중단 (A+B+C, 2026-11-13, fip-llm-qa)

대화 취소 후에도 `ali_qa_graph.invoke(...)`가 그래프 전체(리포트 세팅 약 55초, LLM 호출 수십 건)를 끝까지 돌던 문제를 고쳤다. 세팅(`analysis_a4i_qa_build_report`)과 종합분석(`analysis_a4i_qa`) 두 곳에 적용했다.

- **A. 노드 경계**: `invoke`를 별도 daemon 스레드의 `stream(stream_mode=["updates","values"])`로 바꿔 노드가 끝날 때마다 취소를 확인한다. `values` 하나만 쓰면 state를 바꾸지 않는 노드에서 yield가 없어 경계가 생기지 않아 두 모드를 함께 받는다. 마지막 `values`가 기존 `invoke` 결과와 같다.
- **B. LLM 호출 직전**: `cancel_support.py`의 `CancelGuardHandler`(LangChain 콜백, `on_llm_start`/`on_chat_model_start`)가 취소면 `ScheduleCanceledError`를 던진다. 이 예외는 **`BaseException` 하위**다. 노드 곳곳의 `except Exception` fallback에 삼켜지지 않기 위함이며, `ThreadPoolExecutor`, langgraph, `asyncio.TaskGroup`(예외 그룹으로 감쌈, 풀어서 처리)로 전파되는 것을 오프라인으로 확인했다. 취소 판정은 `CancelState`(락 + 0.8초 캐시).
- **C. 워커 즉시 반환**: 본 스레드가 1초마다 취소를 확인하고, 취소면 `abandon()`으로 그래프가 스스로 멈추게 한 뒤 워커는 `return True`한다(대화·report·job·status 미기록). 버려진 그래프의 DB 쓰기는 `AbandonGuardedDb`가 막는다(`insertReport` 등). 폴링 전용 DB 연결(`cancel_db`)을 쓰고, 버려진 스레드가 쓰던 연결은 `renewMysqlDb`로 교체한다.
- **끊지 못하는 것**: 이미 나간 HTTP 호출, `query_router`의 임베딩·리랭커·Redshift 쿼리 실행(LLM이 아님, 가드 없음), 스레드 강제 종료(버려진 그래프는 진행 중인 노드가 끝나야 사라지며 그동안 CPU·메모리·DB 연결 점유). 반영 지연은 최대 약 0.8초(캐시) + 1초(폴링).
- **검증**: 오프라인 단위 테스트 `tests/completion/test_graph_cancel.py` 19개와 기존 4개 파일 전부 통과. 리포트 세팅 회귀(`tests/report_setting/run.py`)는 147건 PASS, 1건(`nielsen-17`, `build_report_chat_id` 기대 chat_1/실제 chat_3)이 REGRESSION이지만 **이번 변경 이전(HEAD)에도 동일하게 실패**하는 것을 확인했다(별도 확인 대상).
- **미확인**: 실제 LLM·DB를 쓴 종단 실행, 새 스레드에서 langsmith 트레이싱 컨텍스트가 바뀌는 영향.

## 14. Quick Win(query_router) 경로에도 B 적용 (2026-11-13, fip-llm-qa)

A·Bot Quick Win(`chat_mode=quick`)은 같은 `A4I` 질문 경로와 두 그래프의 첫 노드 `query_route`로 들어가므로 취소 버튼, `cancel_conversation`, 폴링 종료, 워커 즉시 반환(C)은 이미 적용돼 있었다. 다만 Quick Win의 LLM 호출은 `query_router`가 자체로 만드는 모델(`make_llm`)을 써서 호출 직전 취소 가드(B)가 빠져 있었고, 이번에 붙였다.

- **전달 방식**: 워커가 `make_ctx(..., cancel_checker=cancel_state.isCanceled)`로 `query_route_ctx`에 판정 함수를 싣고(세팅·종합분석 두 곳), 각 호출부가 `ctx.get('cancel_checker')`를 `make_llm(s, max_tokens, cancel_checker=None)`에 넘긴다. `None`이면 아무것도 붙이지 않아 기존 동작과 같다(ctx에 키도 두지 않음). ContextVar는 쓰지 않는다(스레드 풀 미전달).
- **적용된 호출**: 라우팅 판단(`router.py` `QueryRouter.route`), SQL 생성·요약·후보 제안(`sql_answer.py`), `short_answer.py`, `history_answer.py`. `make_llm` 호출 6곳 전부.
- **안전성**: ctx는 DB 저장·JSON 직렬화·로그 대상이 아님(원래 `mysql_db` 객체도 들어 있음). `query_router`에 bare `except`/`except BaseException`이 없고, 정리가 필요한 자원(커서, 연결, `_RUN_LOCK`, 임시 파일)은 `finally`/`with`로 보호돼 취소 예외가 중간에 나도 정리된다.
- **끊지 못하는 것**: 이미 나간 HTTP 호출, `query_router`의 임베딩·리랭커·Redshift 쿼리 실행. ALI 채널 경로(`llm_qa_worker.py`의 ALI `make_ctx`)는 이 시점에는 취소 대상이 아니어서 넣지 않았으나 15절에서 `cancel_checker`를 넘기도록 변경했다.
- **검증**: 오프라인 테스트 `tests/completion/test_query_router_cancel.py` 13개와 기존 5개 파일, `tests/dimension_split` 58개 통과. `sql_answer_node` 전체는 DB·Redshift가 필요해 돌리지 않았고 호출부는 코드 읽기와 `py_compile`로만 확인했다. 리포트 세팅 회귀는 기존 `nielsen-17` 1건만 실패(HEAD에서도 동일).

## 15. 개별 리포트 창 A·Bot 질문(`qa_type=ALI`) 취소 (2026-11-13 확정, 구현 완료·미커밋)

개별 리포트 창(`ali_analysis_view.js`)의 질문·답변도 전체 화면 스피너를 없애고 대화창 안내 + 취소 버튼으로 바꾼다. 이 창의 질문은 `llm_qa_schedule(qa_type='ALI')`이고, 워커 `analysis_ali_qa`가 **질문과 답을 답이 나온 뒤 한꺼번에** `llm_analysis` 대화에 저장한다(리포트 빌더 묶음, `report`, `llm_schedule`, `by_ali_qa`와 무관). 이 창의 깨우기 진행 막대와 삭제 아이콘(`delete_analysis`)은 기존 동작을 유지한다.

**상태**: `llm_qa_schedule.status=-1`을 `qa_type='ALI'`에도 쓴다(웹이 `status IN (0,1)`에서만 만든다). 대화 취소 표시(2절)와 `cancel_conversation`은 쓰지 않는다. 다른 테이블은 건드리지 않는다.

**webserver**
- 신규 `POST ./llm_analysis/cancel_chat_question`: 요청 `llm_qa_schedule_id`(int). 사용자는 세션. `UPDATE llm_qa_schedule SET status=-1 WHERE seq=? AND user_id=? AND schedule_type=? AND qa_type='ALI' AND status IN (0,1)`.
  - 응답 `result=true`, `response_data={cancelled_count:0|1, already_done:bool, msg}`. 영향 0건이면 `already_done=true`, `msg="이미 완료되어 취소할 수 없습니다."`(에러가 아니라 정상 응답). 입력 없음·DB 오류일 때만 `result=false`.
- `llm_analysis_abot/item`(`analysis_item`) 응답에 `pending_qa`를 추가한다. 이 사용자·`schedule_type`·`qa_type='ALI'`·`report_id_list=<report_id 문자열>`·`status IN (0,1)`인 가장 큰 `seq`의 `{llm_qa_schedule_id, prompt}`, 없으면 `null`. 화면을 다시 열었을 때 폴링·안내·취소 버튼·질문 표시를 서버 상태로 복원하는 데 쓴다. 기존 필드는 바꾸지 않는다.
- `qa_item_status`(ALI)는 `-1`에 이미 `stop_polling=true`와 `status=-1`을 돌려준다(변경 없음, 화면이 처리).

**fip-llm-qa** (`analysis_ali_qa`)
- `analysis_a4i_qa*`와 같은 방식(13·14절)을 적용한다: 질문 시작 전 확인, `runGraphCancelable`(A+C), `CancelState`, LLM 호출 직전 가드(B).
- **대화 저장 직전 재확인**: 취소면 `update_additional_conversation_history`, ES `insertDocumentFromConversation`, `update_additional_conversation_token_usage`를 하지 않고 `status`도 건드리지 않고 반환한다(`updateScheduleStatus`는 이미 `AND status <> -1`).
- 취소 안내 메시지는 이 경로에서 대화에 쓰지 않는다(화면이 취소를 직접 처리).

**화면 (`ali_analysis_view.js`, 1번 방식)**
- 전체 스피너 제거(`dhx.ajax.api(..., true, "ali")`의 마지막 인자, `showLoadingProgress('ali')`, `hideLoadingProgress()`).
- 전송하면 입력창을 즉시 비우고, 대화창 맨 아래에 질문 말풍선(임시)과 40px 스피너 + "분석 중입니다."를 표시한다. 응답 전에는 전송 버튼을 취소 버튼으로 바꾼다(`ali.css`의 `.b_chat_cancel` 재사용). 입력은 허용하고 전송·Enter 전송은 전송 버튼이 보일 때만 된다.
- 취소: 즉시 "취소 중…"과 비활성, `cancel_chat_question` 호출. `already_done`이면 대화를 다시 읽는다. 폴링이 `status=-1`을 받으면 임시 말풍선과 안내를 지우고 **입력창이 비어 있으면 질문을 되돌린다.** 오류(99)도 같은 방식으로 질문을 되돌린다.
- 답이 오면 임시 말풍선과 안내를 지우고(실제 대화에 질문이 포함됨) 입력창은 건드리지 않는다(사용자가 새로 쓴 글을 지우지 않는다).
- **리포트 전환 안전**: `init(report_id)`가 대기 상태·QA 폴링 타이머·폴링 세대 번호·안내/말풍선·취소 중 상태를 리셋하고, `clearTimeout()`이 QA 폴링 타이머도 정리하며, 폴링 세대 번호가 다른 응답은 버린다(다른 리포트에 이전 답이 섞이지 않게).
- **복원**: `item` 응답의 `pending_qa`로 폴링 재시작, 안내, 질문 말풍선(`prompt`), 취소 버튼을 복원한다. 탭을 옮겼다 돌아올 때 DOM으로 붙인 안내가 사라지는 문제(A·Bot 대화에서 고친 것과 같은 종류)도 문구를 보관해 다시 그린다. 쪽 나누기(`ali_abot_pager`)가 대화 영역을 다시 그릴 때도 안내가 지워지지 않게 렌더 뒤에 다시 붙인다.

### 15절 구현 메모 (2026-11-13)

- **fip-llm-qa** `analysis_ali_qa`: 취소 확인 6곳(LLM 호출 직전 가드, 그래프 시작 전, `runGraphCancelable`(A+C), 라우터 ctx `cancel_checker`, 그래프 종료 후, 대화 저장 직전 직접 조회). 취소 시 대화·ES·토큰·status를 쓰지 않는다. 데몬의 취소 대화 쿼리는 `qa_type='A4I'`로 제한돼 ALI 행이 걸리지 않는다. 테스트 `test_ali_qa_cancel.py` 8개.
- **webserver**: `cancel_chat_question`, `analysis_item`의 `pending_qa`(없으면 `null`, 분석 스케줄이 없어 `has_analysis_data=0`으로 먼저 반환되는 분기에는 싣지 않음), `ali_analysis_view.js`와 `ali_abot_pager.js`(렌더 뒤 `drawPendingDecor()`). `analysis_qa_item_status`는 ALI의 `-1`에 이미 `stop_polling=true`를 돌려줘 수정하지 않았다. 폴링 URL(`llm_analysis_abot/qa_item_status`)은 변경 없다.
- **`b_delete_chat` 성공 콜백에 `resetQaState()` 추가**: 분석을 지운 뒤 취소 단추·대기 상태가 남지 않게 한다. 삭제 동작 자체는 그대로다.
- **알려진 한계(미반영)**:
  1. **(2026-11-13 화면 보정으로 해결)** 대화 저장 직전 확인을 통과한 직후(밀리초 단위) 취소가 들어오면 대화에는 질문·답이 저장됐는데 `llm_qa_schedule.status`는 `-1`로 남는다(`updateScheduleStatus(2)`가 `AND status <> -1`로 무시됨). 이때 화면은 취소로 보고 질문을 입력창에 되돌리지만 대화에는 이미 그 Q&A가 있다. 보정하려면 폴링이 `-1`을 받을 때 대화를 다시 읽어 마지막 질문과 대조하거나, 대화 UPDATE에 취소 조건을 붙여야 한다.
  2. `report_view__new_item_type.js`, `report_view__volume_portfolio.js`, `report_view__trend_analysis_consumer_response_trend.js`는 `ali_analysis_view.init`/`clearTimeout`/`show`를 부르지 않고 탭 `open`에서 `loadLLMAnalysisData()`만 부른다(기존부터). A·Bot 창이 열린 채 이 화면으로 오면 이전 리포트 기준으로 로드되고, 이전 리포트의 `pending_qa` 복원도 그렇게 따라온다.
  3. (정정) 취소 요청 중 폴링이 `status=2`를 받으면 `endWaiting(false)`가 `is_waiting_answer=false`로 만들고 setter가 `refreshChatButton()`을 불러 전송 단추로 돌아간다. 답이 도착해 대기가 끝난 정상 동작이다(브라우저에서 단추 모양 확인 필요).
- 구현 현황(10절)에 webserver·fip-llm-qa ALI 취소 항목 추가: 둘 다 구현 완료(미커밋), 브라우저 확인 미실시.
- **검증 결과(contract-reviewer, 2026-11-13)**: 차단 없음. 쿼리 조건 일치(webserver `schedule_type`·`qa_type`·소유자 ↔ 워커), ALI 행이 A4I 취소 경로에 섞이지 않음, 정상 경로 저장 순서 HEAD와 동일. 추가로 확인된 구현 세부와 한계:
  - 취소 반영 후 폴링이 늦으면 90초 뒤 취소 단추를 되살린다(`ali.js`와 같음).
  - 질문 등록 응답이 오기 전에 취소를 누르고(`cancel_requested`) 그 사이 리포트를 옮기면 취소 의도가 사라진다(서버 행은 계속 진행되고, 돌아오면 `pending_qa`로 복원돼 다시 취소할 수 있다).
  - 오래된 pending 행(워커 정지 등으로 `status` 0/1 유지)은 화면을 열 때마다 "분석 중" 안내와 취소 단추로 복원된다. 같은 report에 pending이 여러 개면 가장 큰 `seq`만 복원된다. `pending_qa`는 `analysis_id`로 거르지 않아 깨우기 삭제 후 재생성 시 옛 pending 행이 복원될 수 있다(추측).
  - 기존 문제: `analysis_qa_item_status`와 `getLLMQaSchedule`이 `user_id`를 확인하지 않아 남의 `llm_qa_schedule_id`를 폴링할 수 있다.
  - 쪽 나누기를 넘길 때마다 `draw`가 불려 임시 말풍선과 안내가 어느 쪽을 보든 맨 아래에 붙는다(미관).
  - 정상 경로 변경점(의도됨): 전송 즉시 입력창을 비움, 대기 중 전송 단추 클릭이 취소 단추로 바뀌어 "답변을 생성하는 중…" 토스트는 Enter 경로에만 남음, 오류(99) 시 입력창이 비어 있으면 질문을 되돌림.
- **저장 직후 취소 틈 보정 (2026-11-13, webserver)**: `analysis_item` 응답에 `last_user_chat_id`(대화의 마지막 질문 번호, 없으면 `""`)를 추가하고, `analysis_qa_item_status`의 ALI + `status=-1` 응답이 현재 대화(`pages`)와 `last_user_chat_id`를 함께 돌려준다. 화면(`ali_analysis_view.js`)은 대화를 읽을 때마다(`loadLLMAnalysisData`, 답 도착) 마지막 질문 번호를 `last_user_chat_id_seen`에 기억하고, `-1` 응답의 번호가 기억한 번호와 다르면(비어 있지 않을 때) 취소 직전에 질문과 답이 이미 저장된 것으로 보고 취소가 아니라 답 도착으로 처리한다(질문을 입력창에 되돌리지 않음). 번호는 워커가 저장 시 `chat_N`으로 매기므로 같은 질문을 두 번 해도 오판하지 않는다. 기억한 번호가 없으면(`null`) 취소로 처리한다. 대화·ES·토큰은 이 틈에서도 모두 저장되므로 서로 어긋나지 않는다.
