# webserver ↔ fip-llm-qa/query_router 동기화

`fip-llm-qa/query_router/README.md`가 원본 문서이다. 여기서는 크로스 프로젝트 관점의 요약만 둔다.

| 맞춰 둔 것 | 원본 | 라우터 쪽 | 점검 도구 |
|---|---|---|---|
| NIQ 마켓·지역 표, 닐슨 기간 용어, LPOINT 유통사·고객 필터 | `webserver/src/main.php`, `webserver/lib/base.php` | `query_router/rules_tables.py` | `web_rules_check.py --web <webserver 경로>` |
| 리포트 빌더 판단 규칙(마켓/지역 별칭, 기본 유통사 등) | fip-llm-qa 내 `nielsen_report_prompt_manager.py`, `ali_report_builder_prompt_manager.py`, `report_setting.py`, `nielsen_codes.py`, `nielsen_report_rules.py`, `report_setting_base.py` | `settings.py`, `builder_rules_snapshot.json` | `builder_rules_check.py` |
| 같은 뜻 사전 | 개발 DB 상품 표 분류 이름 | `settings.py` | `synonym_survey.py` |

## 규칙

- `webserver/src/main.php`나 `lib/base.php`의 마켓/지역/기간/유통사/고객 필터 정의를 바꾸면 `fip-llm-qa-dev`가 `web_rules_check.py`를 돌려 `rules_tables.py`를 맞춘다. 도구는 자동 수정하지 않는다.
- `--update`(스냅샷 갱신)는 라우터를 고친 뒤에만 쓴다. 단독 `--update`는 어긋남을 기준에 묻는다.
- 도구는 `.venv/bin/python -I query_router/<script>.py`로 실행한다. DB 접속 정보는 `.env`에서 읽고 출력하지 않는다.
- 사전 규칙: 낱말 통째로만 일치, 정확히 같은 값이 있으면 사전 미사용, 홑낱말(레드/화이트/마스크)과 상위 묶음은 넣지 않는다.
