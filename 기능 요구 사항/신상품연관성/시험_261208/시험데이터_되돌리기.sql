-- 2026-12-08 상품 연관성 시험 데이터 (농심 DB nongshim). schedule_type = 'pa_test_1208'
-- A·Bot 깨우기 저장분 (llm_vector_insert_log 3 · llm_analysis_process 17 · llm_analysis 3 · llm_schedule 3행)
DELETE FROM llm_vector_insert_log WHERE report_id IN (15786, 15787, 15788);
DELETE FROM llm_analysis_process WHERE report_id IN (15786, 15787, 15788);
DELETE FROM llm_analysis WHERE report_id IN (15786, 15787, 15788);
DELETE FROM llm_schedule WHERE report_id IN (15786, 15787, 15788) AND schedule_type = 'pa_test_1208';
-- 리포트 · 집계 시험 행
DELETE FROM dm_product_association_01 WHERE report_id IN (15786, 15787, 15788);
DELETE FROM report WHERE seq IN (15786, 15787, 15788) AND schedule_type = 'pa_test_1208';
-- Elasticsearch (SQL 아님) : search-vector-store-test · search-title-vector-store-test 두 인덱스에서 delete_by_query
--   {"query": {"terms": {"metadata.report_id": [15786, 15787, 15788]}}}
-- 추가한 컬럼 8개는 배포 때 필요하므로 그대로 둔다. 지워야 하면 '1. 리포트 개발/ddl_vol01_261204.sql' 3) 의 MySQL DROP COLUMN 을 실행한다.
