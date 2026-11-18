# 아이템 마스터(item, item_ns) → ES 동기화

작성: 2026-11-18 / 구현·운영 반영 완료: 2026-11-18 (fip-llm 커밋 `cfe3dcc`)

## 요구사항

`item` 또는 `item_ns`가 변경되면 ES 인덱스 `search-product-vector-store-ns`(`fip-llm/.env`의 `ES_PRODUCT_INDEX`)를 최신 아이템 마스터로 맞춘다.

| 테이블 | 동일 아이템 판정 키 | `data_type` 메타 |
|---|---|---|
| `item_ns` | `channel` + `region` + `pk` | `nielsen` |
| `item` | `channel` + `onoff` + `pk` | `members` (아래 참고) |

| 상황 | ES 처리 |
|---|---|
| 키 동일, 상품명(title = `nm1`) 변경 | **업데이트** (본문·메타를 덮어쓰고 임베딩을 다시 만든다) |
| 마스터에 신규로 생긴 키 | **추가** |
| 마스터에서 사라진 키 | **삭제** |

## 구현

- 코드: `fip-llm/cron/sync_item_master_es.py`, 단위 테스트: `fip-llm/cron/test_sync_item_master_es.py`.
- 마스터와 ES를 키 단위로 직접 비교한다. `item_old` 스냅샷에는 의존하지 않는다.
- 옛 증분 함수(`sync_item_master_vdb.py`의 `deleteVectorData`, `insertVectorData`)와 `item_old` 쿼리는 더 이상 쓰지 않는다. 앞으로는 `sync_item_master_es.py`를 쓴다.

### 문서 ID (키 기준)

| 구분 | 형식 | 예 |
|---|---|---|
| nielsen | `NS-{channel}-{region}-{pk}` | `NS-m08-r01-2000231562243` |
| members | `{M\|S\|K}-{onoff}-{pk}` | `M-OFF-10010873148809778495153` |

- members에서 `onoff`가 비어 있으면 `NONE`을 쓴다. 채널이 마트/슈퍼/편의점이 아니면 ID를 만들 수 없어 제외한다.
- 분류코드·분류명은 ID에 넣지 않고 메타로만 둔다. 분류가 바뀌면 같은 ID를 덮어쓴다.
- 메타: `channel, onoff, (region), 대/중/소분류명, 분류코드 3개, cco_pd_c, cco_pd_sell_c_v, pk, data_type`.

### 동작

1. ES 대상 문서를 scan으로 읽는다. nielsen은 `metadata.data_type.keyword = nielsen`, members는 nielsen이 아니면서 `metadata.pk`가 있는 문서다.
2. 마스터를 `seq` 페이징으로 읽는다. 적재 조건은 `nm1`이 비어 있지 않고 channel·분류명·분류코드가 모두 있는 행이다. 같은 키가 여러 행이면 `seq`가 가장 큰 행을 쓴다.
3. 키 단위로 비교한다.
   - 마스터에만 있다 → 추가
   - 둘 다 있고 text 또는 메타가 다르거나 `_id`가 새 형식이 아니다 → 새 ID로 덮어쓰고 옛 ID를 삭제
   - ES에만 있다 → 삭제
4. text가 같은 문서는 기존 벡터를 `mget`으로 읽어 `add_embeddings`로 재사용한다. 변경이 없으면 OpenAI 임베딩 호출은 0건이다. 벡터를 못 읽은 문서만 임베딩한다.
5. 새 ID로 쓰기에 성공한 배치(500건)의 옛 ID만 지운다. ES에만 있는 문서의 삭제는 맨 끝에 한다.

### 안전장치

- 기본은 **dry-run**이다. `--apply`를 줄 때만 ES를 변경한다.
- 삭제가 해당 대상 기존 문서의 10% 이상이면 중단한다. `--force-delete`가 있어야 진행한다. 옛 ID 정리분은 이 건수에 넣지 않는다.
- 마스터 조회가 실패하거나 0건이면 추가·업데이트·삭제를 모두 건너뛴다.
- 시작할 때 사용 인덱스명과 전체 문서 수를 로그에 남긴다.

## 실행

```bash
cd fip-llm
.venv/bin/python cron/sync_item_master_es.py --target members|nielsen|all             # dry-run (기본)
.venv/bin/python cron/sync_item_master_es.py --target all --apply                     # 반영
.venv/bin/python cron/sync_item_master_es.py --target all --apply --force-delete      # 삭제 10% 이상 허용
.venv/bin/python cron/test_sync_item_master_es.py                                     # 단위 테스트
```

- 마스터(`item`, `item_ns`)가 갱신된 직후에 실행한다. 기존 주석 기준으로는 수요일 23시 cron이다. **cron은 아직 등록하지 않았다.**
- 실행 전 `.env`의 `ES_URL`, `ES_PRODUCT_INDEX`가 가리키는 대상이 맞는지 확인한다.

## 운영 반영 결과 (2026-11-18)

- 인덱스 `search-product-vector-store-ns`에서 members 1,126건과 nielsen 89,855건(총 90,981건)을 새 ID로 옮겼다.
- 추가 0, 삭제 0, OpenAI 임베딩 호출 0(기존 벡터 재사용). 직후 dry-run이 두 대상 모두 0/0/0이었다.
- 반영에 앞서 시험 인덱스에서 추가·업데이트·삭제·벡터 재사용을 검증했다(변형 문서 8건 포함 100건).
- nielsen은 같은 날 `item_ns` 전체를 한 번 다시 적재한 뒤였다(삭제 87,883건, 적재 89,855건).

## 주의

- **members 문서의 `data_type` 메타는 `members`로 유지한다.** fip-llm-qa 검색(`ali_qa_report_builder.py`)이 `metadata.data_type = members`로 거르므로 없애면 members 검색이 깨진다.
- **옛 적재 경로로 넣지 않는다.** `sync_item_master_vdb.py`의 `insertNewVectorData`, `insertNewVectorDataNielsen`은 분류코드 메타를 넣지 않아, 그 경로로 적재하면 다음 동기화에서 메타 불일치로 다시 잡힌다. 동기화 후 이 두 함수는 새 ID 형식을 쓰지만, 일상 동기화는 `sync_item_master_es.py`로 한다.
- **ES 검색 결과 `_source`에는 dense_vector가 기본으로 빠진다.** 벡터가 필요하면 `mget`/`get`에서 `source_includes=['vector']`로 읽어야 한다.
- 인덱스 매핑의 벡터는 3072차원 `bbq_disk`이고, 본문 `text`는 `nori_analyzer`를 쓴다.

## 미결정·후속

- `item`에서 `removal=1`인 20건은 `onoff`가 NULL이고, 기존 적재 조건이 `removal`을 보지 않아 ES에도 들어 있다. 지금은 `K-NONE-...` 식 ID로 계속 동기화된다. 제외할지 결정이 필요하다. 제외하면 이 20건은 삭제 대상이 된다.
- `fip-llm-qa`의 `ali_qa.py`, `ali_qa_graph_manager.py`는 `metadata['_id']`를 중복 제거·매핑에 쓴다. 문자열 형식에는 의존하지 않는 것으로 보이나, 상품 인덱스를 직접 조회하는지는 확인하지 못했다. 반영 후 members/nielsen 상품 검색을 한 번씩 확인한다.
- cron 등록(수요일 23시 `--target all --apply`).
- 마스터 적재 쪽(queue-daemon 등)이 `item`/`item_ns`를 갱신하는 시점과 이 동기화의 실행 시점을 맞추는 일.
- 담당: fip-llm (`fip-llm-dev`).
