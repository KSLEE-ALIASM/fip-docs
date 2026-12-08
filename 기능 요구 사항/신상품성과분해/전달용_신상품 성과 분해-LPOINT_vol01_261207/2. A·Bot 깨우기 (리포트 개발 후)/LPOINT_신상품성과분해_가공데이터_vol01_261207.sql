-- LPOINT 신상품 성과 분해 — A·Bot 깨우기 가공데이터 SQL vol01 (2026-12-06 — 20시대 독립 검토 반영, 2026-12-07 G27 상위그룹 범위 표시 · 판매량 · 평균단가 기준 수량(용량 · 낱개))
-- 입력 : MySQL 결과 표 dm_sales_decompose_01 · dm_sales_decompose_02 만 (report_id 로 거름). 쿼리 7개는 각각 독립 실행
--        맨 앞 bp 단계의 값 5개를 웹서버(깨우기 코드)가 바꿔 넣음 : report_id · per_txt(분석 기간 글자) · p0_m(이전기간 개월 수) · focus_g(체인 초점 관심그룹 Key, 없으면 '') · flt(속성 필터 있음 1 / 없음 0 — G27)
-- 상위그룹 범위 (G27, 2026-12-07) : 집계는 속성 필터(제조사 · 브랜드 등, 4개사Only 포함)를 건 데이터로 상위그룹 · 비교 고객을 만듦 → flt = 1 이면
--        비교 기준 글자 뒤에 ' · 상위그룹 = 속성 필터 대상 합계'(판정 문장 · 분해 문장 · 이름 모음에도), 출처 판정 끝에 ' — 속성 필터 대상 안 출처 기준', 가공데이터-7 Step 2 ~ 5 안내 한 줄씩
-- 실행 전 세션 : SET SESSION group_concat_max_len = 1000000;  (가공데이터-7 이름 모음 — 힌트도 넣음)
-- 전제 : 집계 수정안 vol01_261207(section13 ~ 18, section10 class '제조사', section15 ~ 17 판매량 · section10 단가 = 기준 수량, 스위칭 = 판매액 비교)이 운영에 반영된 뒤 만든 리포트.
-- 기준 수량 (2026-12-07) : 판매량 · 평균단가는 section18 이 알려 주는 기준 — '용량(G)' · '용량(ML)'(상위그룹 판매액의 95% 이상이 같은 단위 용량을 가짐 — 판매량 = 총 g · ml, 평균단가 = 100g · 100ml 당 원)
--        또는 '낱개'(그 밖 — 판매량 = 낱개 수(4입 1개 = 4개), 평균단가 = 1개당 원). section18 이 없으면 낱개로 봄.
--        가공데이터-1 · 4 의 판매량 · 평균단가 효과, 가공데이터-5 의 평균단가(dm_02 amt_per_qnty_1 · 2, 반올림 정수)가 이 기준. 가공데이터-2 '평균 판매가'는 판매 단위 1개 기준(section1 판매량 = 판매 단위)
--        옛 리포트(section15 · 17 이 하나도 없음)는 가공데이터-1 · 3 · 4 · 6 이 0행, 가공데이터-7 은 안내 문장(Step 2 · 3)만 — 깨우기가 '다시 만들면 판정이 나옴' 고정 문장으로 안내
-- 판정 (결정 D3 · W2 · W3, 2026-12-06) : 상위그룹 판매액 순증(%p) = (이후 실제 − 이후 기대) ÷ 이전 × 100, 기대 = 같은 리포트의 다른 관심그룹을 산 비교 고객 기준(section15).
--        관심그룹이 1개인 리포트만 관심그룹 미구매 고객 기준(section17 — 참고 값). 관심그룹이 여러 개인데 section15 가 없는 관심그룹은 판단 보류
--        경계 ±3.0%p · 비교 가능 구매 고객 30명 미만 판단 보류 · 표시 값(소수 1자리)으로 판정(G26) · 부호는 SQL 이 붙임(G21)
-- 비율 : 정수 칸은 DECIMAL(30,8) 로 바꾼 뒤 나눔(서버 div_precision_increment 설정에 덜 기대게)
-- 검증 : MariaDB 10.11 · MySQL 8.0.46(ONLY_FULL_GROUP_BY, 표 utf8mb4, 연결 콜레이션 3가지)에서 파이썬 기준 구현과 모든 칸 글자 단위 대조

-- @@ 가공데이터-1. 관심그룹별 상위그룹 순증 판정 카드
WITH
bp AS (
  SELECT 900001 AS report_id,          -- 리포트 번호 (웹서버가 바꿔 넣음)
         COALESCE('이전기간 → 이후기간', '') AS per_txt, -- 분석 기간 글자 (NULL 이면 판정 문장이 통째로 NULL 이 되므로 COALESCE) (웹서버가 '2025-06-01 ~ 2025-08-31 → 2026-06-01 ~ 2026-08-31' 형식으로 바꿔 넣음)
         12   AS p0_m,                 -- 이전기간 개월 수 (웹서버가 바꿔 넣음) — 6 미만이면 '신규' 비중 과대 가능 표시(결정 D7)
         ''   AS focus_g,              -- 신상품 분석 체인 초점 관심그룹 Key (없으면 '')
         0    AS flt,                  -- 속성 필터(제조사 · 브랜드 · 서브브랜드 등, 4개사Only 포함) 있음 1 / 없음 0 — 웹서버가 리포트 세팅으로 판별 (G27)
         30   AS min_n,                -- 판단 보류 : 비교 가능 구매 고객 이 수 미만
         30   AS cut,                  -- 순증 · 순감 · 저가 대체 경계 = 3.0 (%p · %) 를 1000 배 정수로 (표시 소수 1자리 값으로 판정 — G26)
         10   AS sel_min,              -- 해석 대상 : 판정 가능 관심그룹이 이 수 이하이면 전부
         0.25 AS top_share,            --   넘으면 순감 · 잠식 전부 + 순증 중 관심그룹 판매액 상위 이 비율(올림) + 체인 초점
         5    AS src_n                 -- 스위칭 출처 표 : 관심그룹마다 출처 판매액 상위 이 수
         -- 주의 : 판정 이름 · 사유 · 기준 문구('30명' · '3.0' · '10개 이하' · '상위 n위' · '6개월')는 문자열이므로 위 값을 바꾸면 문구도 함께 고침
),
s AS (         -- 결과 표 dm_sales_decompose_01 (문자 칸은 연결 콜레이션으로 — G16)
  SELECT CAST(m.section AS CHAR) AS sec, CAST(m.class AS CHAR) AS cl,
         CAST(COALESCE(m.target_group, '') AS CHAR) AS g, CAST(m.target_display_nm AS CHAR) AS n,
         m.val_1 AS v1, m.val_2 AS v2, m.val_3 AS v3
  FROM dm_sales_decompose_01 m JOIN bp ON m.report_id = bp.report_id
),
g0 AS (        -- 관심그룹 이후기간 실적 (section1)
  SELECT g, MAX(n) AS n,
         MAX(CASE WHEN cl = '판매액' THEN v2 END) AS sa, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS sc,
         MAX(CASE WHEN cl = '판매량' THEN v2 END) AS sq
  FROM s WHERE sec = 'section1' AND g <> '' GROUP BY g
),
grp AS (       -- 관심그룹_번호 (G14) = 이후기간 관심그룹 판매액 순 한 번만. 같은 이름이면 Key 끝 4자리 병기
  SELECT g, sa, sc, sq,
         CASE WHEN COUNT(*) OVER (PARTITION BY n) > 1 THEN CONCAT(n, ' (', RIGHT(g, 4), ')') ELSE n END AS nm,
         ROW_NUMBER() OVER (ORDER BY COALESCE(sa, 0) DESC, n, g) AS gno
  FROM g0
),
nr AS (        -- 새 집계 리포트 여부 : section15 · 17 이 하나라도 있으면 1 (옛 리포트는 0 — 가공데이터-1 · 3 · 가공데이터-7 판정 이름 모음을 내보내지 않음. 가공데이터-4 · 6 은 비교 행 · 제조사 행이 없어 0행)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM s WHERE sec IN ('section15', 'section17')) THEN 1 ELSE 0 END AS newrep
),
sb AS (        -- 판매량 · 평균단가 기준 (section18 class — '용량(G)' · '용량(ML)' · '낱개', 없으면 낱개) : bq 판매량 앞말 · bu 평균단가 단위 · m 평균단가 배수 · isv 용량 기준 여부
  SELECT CASE WHEN b LIKE '용량(%' THEN LOWER(b) ELSE '낱개' END AS bq,
         CASE WHEN b LIKE '용량(%' THEN CONCAT('100', LOWER(SUBSTRING(b, 4, CHAR_LENGTH(b) - 4)), '당') ELSE '1개당' END AS bu,
         CASE WHEN b LIKE '용량(%' THEN 100 ELSE 1 END AS m,
         CASE WHEN b LIKE '용량(%' THEN 1 ELSE 0 END AS isv,
         h18        -- [3차 검토] section18 행 있음 1 / 없음 0 (낱개 안내 사유를 나눔)
  FROM (SELECT COALESCE(MAX(CASE WHEN sec = 'section18' THEN cl END), '낱개') AS b,
               MAX(CASE WHEN sec = 'section18' THEN 1 ELSE 0 END) AS h18 FROM s) t
),
j0 AS (        -- 순증 비교 : section15(비교군 = 다른 관심그룹 구매 고객) · section17(비교군 = 관심그룹 미구매 고객)
  SELECT g, sec,
         MAX(CASE WHEN cl = '판매액' THEN v1 END) AS a0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS a1, MAX(CASE WHEN cl = '판매액' THEN v3 END) AS ae,
         MAX(CASE WHEN cl = '판매량' THEN v1 END) AS q0, MAX(CASE WHEN cl = '판매량' THEN v2 END) AS q1, MAX(CASE WHEN cl = '판매량' THEN v3 END) AS qe,
         MAX(CASE WHEN cl = '구매 횟수' THEN v1 END) AS o0, MAX(CASE WHEN cl = '구매 횟수' THEN v2 END) AS o1, MAX(CASE WHEN cl = '구매 횟수' THEN v3 END) AS oe,
         MAX(CASE WHEN cl = '고객 수' THEN v1 END) AS nb, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS nall, MAX(CASE WHEN cl = '고객 수' THEN v3 END) AS nc
  FROM s WHERE sec IN ('section15', 'section17') AND g <> '' GROUP BY g, sec
),
j1 AS (        -- section15(다른 관심그룹 구매 고객 비교). 관심그룹이 1개인 리포트만 section17(미구매 고객 비교 — 참고)
  SELECT j.* FROM j0 j
  WHERE j.sec = 'section15' OR (j.sec = 'section17' AND (SELECT COUNT(*) FROM g0) = 1)
),
s16 AS (SELECT g, MAX(v1) AS ta1, MAX(v2) AS net16 FROM s WHERE sec = 'section16' AND cl = '판매액' AND g <> '' GROUP BY g),
j2 AS (        -- 표시 값(소수 1자리)을 1000 배 정수로 : ia 판매액 순증 %p · iq 판매량 순증 %p · ip 평균단가 효과 % (실제 평균단가 ÷ 기대 평균단가 − 1)
  SELECT grp.g, grp.gno, grp.nm, grp.sa, grp.sc, j1.sec, j1.a0, j1.a1, j1.ae, j1.q0, j1.q1, j1.qe, j1.o0, j1.o1, j1.oe,
         COALESCE(j1.nb, 0) AS nb, j1.nall, j1.nc, s16.ta1,
         ROUND(CAST((j1.a1 - j1.ae) * 1000 / NULLIF(j1.a0, 0) AS DECIMAL(30,8)), 0) AS ia,
         ROUND(CAST((j1.q1 - j1.qe) * 1000 / NULLIF(j1.q0, 0) AS DECIMAL(30,8)), 0) AS iq,
         ROUND(CAST(((j1.a1 / NULLIF(j1.q1, 0)) / NULLIF(j1.ae / NULLIF(j1.qe, 0), 0) - 1) * 1000 AS DECIMAL(30,8)), 0) AS ip,
         ROUND(CAST(j1.a1 - j1.ae AS DECIMAL(30,8)), 0) AS net,
         CONCAT(CASE WHEN j1.sec = 'section15' THEN '같은 리포트의 다른 관심그룹 구매 고객 대비'
                     WHEN j1.sec = 'section17' THEN '관심그룹 미구매 고객 대비(참고 — 관심그룹이 1개라 다른 관심그룹 비교 없음)'
                     ELSE '비교 고객 없음' END,
                CASE WHEN bp.flt = 1 THEN ' · 상위그룹 = 속성 필터 대상 합계' ELSE '' END) AS basis
  FROM grp CROSS JOIN bp LEFT JOIN j1 ON j1.g = grp.g LEFT JOIN s16 ON s16.g = grp.g AND j1.sec = 'section15'
  WHERE COALESCE(grp.sa, 0) > 0
),
j3 AS (        -- 유형 판정 (결정 D3)
  SELECT j2.*,
         CASE WHEN j2.sec IS NULL THEN '판단 보류(비교 가능 구매 고객 없음)'
              WHEN j2.nb < bp.min_n THEN '판단 보류(비교 가능 구매 고객 30명 미만)'
              WHEN j2.ia IS NULL OR j2.iq IS NULL OR j2.ip IS NULL THEN '판단 보류(비교 값 없음)'
              WHEN j2.ia > bp.cut AND j2.iq > bp.cut THEN '순증 — 판매량 확대형'
              WHEN j2.ia > bp.cut THEN '순증 — 고가 전환형'
              WHEN j2.ia < -bp.cut AND j2.iq >= -bp.cut AND j2.ip <= -bp.cut THEN '순감 — 저가 대체형'
              WHEN j2.ia < -bp.cut THEN '순감 — 구매 축소형'
              ELSE '잠식 — 중립형' END AS typ
  FROM j2 CROSS JOIN bp
),
j4 AS (        -- 해석 대상 (결정 W2)
  SELECT j3.*,
         CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END AS ok,
         SUM(CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END) OVER () AS nok,
         SUM(CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END) OVER () AS npos,
         ROW_NUMBER() OVER (PARTITION BY CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END ORDER BY sa DESC, gno) AS prk
  FROM j3
),
jd AS (
  SELECT j4.*,
         CASE WHEN ok = 0 THEN 'N'
              WHEN nok <= bp.sel_min OR g = bp.focus_g OR typ LIKE '순감%' OR typ LIKE '잠식%' OR prk <= CEIL(npos * bp.top_share) THEN 'Y'
              ELSE 'N' END AS yn,
         CASE WHEN ok = 0 THEN '판단 보류'
              WHEN nok <= bp.sel_min THEN '판정 가능 10개 이하 — 전부'
              WHEN g = bp.focus_g THEN '체인 초점 상품'
              WHEN typ LIKE '순감%' OR typ LIKE '잠식%' THEN '순감 · 잠식 — 전부'
              WHEN prk <= CEIL(npos * bp.top_share) THEN CONCAT('순증 중 관심그룹 판매액 상위 ', prk, '위')
              ELSE CONCAT('순증 중 관심그룹 판매액 ', prk, '위') END AS why,
         CONCAT(CASE WHEN ia > 0 THEN '+' ELSE '' END, CAST(ia / 10 AS DECIMAL(12,1))) AS t_ia,
         CONCAT(CASE WHEN iq > 0 THEN '+' ELSE '' END, CAST(iq / 10 AS DECIMAL(12,1))) AS t_iq,
         CONCAT(CASE WHEN ip > 0 THEN '+' ELSE '' END, CAST(ip / 10 AS DECIMAL(12,1))) AS t_ip
  FROM j4 CROSS JOIN bp
)
SELECT gno AS `관심그룹_번호`, nm AS `관심그룹`, typ AS `상위그룹 순증 판정`,
       CASE WHEN ok = 1 THEN t_ia ELSE '-' END AS `상위그룹 판매액 순증(%p)`,
       CASE WHEN ok = 1 THEN t_iq ELSE '-' END AS `상위그룹 판매량 순증(%p)`,
       CASE WHEN ok = 1 THEN t_ip ELSE '-' END AS `평균단가 효과(%)`,
       CONCAT(sb.bq, ' 판매량 · 평균단가 ', sb.bu) AS `판매량 · 평균단가 기준`,
       CASE WHEN ok = 1 THEN CONCAT(CASE WHEN CAST(ROUND(CAST(net AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) > 0 THEN '+' ELSE '' END, CAST(ROUND(CAST(net AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1))) ELSE '-' END AS `순증 금액(만 원)`,
       FORMAT(nb, 0) AS `비교 가능 구매 고객 수`, basis AS `비교 기준`, per_txt AS `분석 기간`,
       yn AS `해석_대상`, why AS `해석_사유`,
       CASE WHEN ok = 0 THEN CONCAT(nm, ' — ', typ, ', ', basis, ', ', per_txt)
            ELSE CONCAT(nm, ' — ', typ, '(상위그룹 판매액 ', t_ia, '%p · ', sb.bq, ' 판매량 ', t_iq, '%p · 평균단가(', sb.bu, ') ', t_ip, '%, ',
                        basis, ', ', per_txt, ', 비교 가능 구매 고객 ', FORMAT(nb, 0), '명)') END AS `판정_문장`,
       CASE WHEN yn = 'Y' THEN gno END AS `해석_순서`
FROM jd CROSS JOIN bp CROSS JOIN nr CROSS JOIN sb WHERE nr.newrep = 1 ORDER BY gno;

-- @@ 가공데이터-2. 성과 개괄 — 관심그룹 판매 · 상위그룹 흐름
WITH
bp AS (
  SELECT 900001 AS report_id,          -- 리포트 번호 (웹서버가 바꿔 넣음)
         COALESCE('이전기간 → 이후기간', '') AS per_txt, -- 분석 기간 글자 (NULL 이면 판정 문장이 통째로 NULL 이 되므로 COALESCE) (웹서버가 '2025-06-01 ~ 2025-08-31 → 2026-06-01 ~ 2026-08-31' 형식으로 바꿔 넣음)
         12   AS p0_m,                 -- 이전기간 개월 수 (웹서버가 바꿔 넣음) — 6 미만이면 '신규' 비중 과대 가능 표시(결정 D7)
         ''   AS focus_g,              -- 신상품 분석 체인 초점 관심그룹 Key (없으면 '')
         0    AS flt,                  -- 속성 필터(제조사 · 브랜드 · 서브브랜드 등, 4개사Only 포함) 있음 1 / 없음 0 — 웹서버가 리포트 세팅으로 판별 (G27)
         30   AS min_n,                -- 판단 보류 : 비교 가능 구매 고객 이 수 미만
         30   AS cut,                  -- 순증 · 순감 · 저가 대체 경계 = 3.0 (%p · %) 를 1000 배 정수로 (표시 소수 1자리 값으로 판정 — G26)
         10   AS sel_min,              -- 해석 대상 : 판정 가능 관심그룹이 이 수 이하이면 전부
         0.25 AS top_share,            --   넘으면 순감 · 잠식 전부 + 순증 중 관심그룹 판매액 상위 이 비율(올림) + 체인 초점
         5    AS src_n                 -- 스위칭 출처 표 : 관심그룹마다 출처 판매액 상위 이 수
         -- 주의 : 판정 이름 · 사유 · 기준 문구('30명' · '3.0' · '10개 이하' · '상위 n위' · '6개월')는 문자열이므로 위 값을 바꾸면 문구도 함께 고침
),
s AS (         -- 결과 표 dm_sales_decompose_01 (문자 칸은 연결 콜레이션으로 — G16)
  SELECT CAST(m.section AS CHAR) AS sec, CAST(m.class AS CHAR) AS cl,
         CAST(COALESCE(m.target_group, '') AS CHAR) AS g, CAST(m.target_display_nm AS CHAR) AS n,
         m.val_1 AS v1, m.val_2 AS v2, m.val_3 AS v3
  FROM dm_sales_decompose_01 m JOIN bp ON m.report_id = bp.report_id
),
g0 AS (        -- 관심그룹 이후기간 실적 (section1)
  SELECT g, MAX(n) AS n,
         MAX(CASE WHEN cl = '판매액' THEN v2 END) AS sa, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS sc,
         MAX(CASE WHEN cl = '판매량' THEN v2 END) AS sq
  FROM s WHERE sec = 'section1' AND g <> '' GROUP BY g
),
grp AS (       -- 관심그룹_번호 (G14) = 이후기간 관심그룹 판매액 순 한 번만. 같은 이름이면 Key 끝 4자리 병기
  SELECT g, sa, sc, sq,
         CASE WHEN COUNT(*) OVER (PARTITION BY n) > 1 THEN CONCAT(n, ' (', RIGHT(g, 4), ')') ELSE n END AS nm,
         ROW_NUMBER() OVER (ORDER BY COALESCE(sa, 0) DESC, n, g) AS gno
  FROM g0
),
nr AS (        -- 새 집계 리포트 여부 : section15 · 17 이 하나라도 있으면 1 (옛 리포트는 0 — 가공데이터-1 · 3 · 가공데이터-7 판정 이름 모음을 내보내지 않음. 가공데이터-4 · 6 은 비교 행 · 제조사 행이 없어 0행)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM s WHERE sec IN ('section15', 'section17')) THEN 1 ELSE 0 END AS newrep
),
sb AS (        -- 판매량 · 평균단가 기준 (section18 class — '용량(G)' · '용량(ML)' · '낱개', 없으면 낱개) : bq 판매량 앞말 · bu 평균단가 단위 · m 평균단가 배수 · isv 용량 기준 여부
  SELECT CASE WHEN b LIKE '용량(%' THEN LOWER(b) ELSE '낱개' END AS bq,
         CASE WHEN b LIKE '용량(%' THEN CONCAT('100', LOWER(SUBSTRING(b, 4, CHAR_LENGTH(b) - 4)), '당') ELSE '1개당' END AS bu,
         CASE WHEN b LIKE '용량(%' THEN 100 ELSE 1 END AS m,
         CASE WHEN b LIKE '용량(%' THEN 1 ELSE 0 END AS isv,
         h18        -- [3차 검토] section18 행 있음 1 / 없음 0 (낱개 안내 사유를 나눔)
  FROM (SELECT COALESCE(MAX(CASE WHEN sec = 'section18' THEN cl END), '낱개') AS b,
               MAX(CASE WHEN sec = 'section18' THEN 1 ELSE 0 END) AS h18 FROM s) t
),
j0 AS (        -- 순증 비교 : section15(비교군 = 다른 관심그룹 구매 고객) · section17(비교군 = 관심그룹 미구매 고객)
  SELECT g, sec,
         MAX(CASE WHEN cl = '판매액' THEN v1 END) AS a0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS a1, MAX(CASE WHEN cl = '판매액' THEN v3 END) AS ae,
         MAX(CASE WHEN cl = '판매량' THEN v1 END) AS q0, MAX(CASE WHEN cl = '판매량' THEN v2 END) AS q1, MAX(CASE WHEN cl = '판매량' THEN v3 END) AS qe,
         MAX(CASE WHEN cl = '구매 횟수' THEN v1 END) AS o0, MAX(CASE WHEN cl = '구매 횟수' THEN v2 END) AS o1, MAX(CASE WHEN cl = '구매 횟수' THEN v3 END) AS oe,
         MAX(CASE WHEN cl = '고객 수' THEN v1 END) AS nb, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS nall, MAX(CASE WHEN cl = '고객 수' THEN v3 END) AS nc
  FROM s WHERE sec IN ('section15', 'section17') AND g <> '' GROUP BY g, sec
),
j1 AS (        -- section15(다른 관심그룹 구매 고객 비교). 관심그룹이 1개인 리포트만 section17(미구매 고객 비교 — 참고)
  SELECT j.* FROM j0 j
  WHERE j.sec = 'section15' OR (j.sec = 'section17' AND (SELECT COUNT(*) FROM g0) = 1)
),
s16 AS (SELECT g, MAX(v1) AS ta1, MAX(v2) AS net16 FROM s WHERE sec = 'section16' AND cl = '판매액' AND g <> '' GROUP BY g),
j2 AS (        -- 표시 값(소수 1자리)을 1000 배 정수로 : ia 판매액 순증 %p · iq 판매량 순증 %p · ip 평균단가 효과 % (실제 평균단가 ÷ 기대 평균단가 − 1)
  SELECT grp.g, grp.gno, grp.nm, grp.sa, grp.sc, j1.sec, j1.a0, j1.a1, j1.ae, j1.q0, j1.q1, j1.qe, j1.o0, j1.o1, j1.oe,
         COALESCE(j1.nb, 0) AS nb, j1.nall, j1.nc, s16.ta1,
         ROUND(CAST((j1.a1 - j1.ae) * 1000 / NULLIF(j1.a0, 0) AS DECIMAL(30,8)), 0) AS ia,
         ROUND(CAST((j1.q1 - j1.qe) * 1000 / NULLIF(j1.q0, 0) AS DECIMAL(30,8)), 0) AS iq,
         ROUND(CAST(((j1.a1 / NULLIF(j1.q1, 0)) / NULLIF(j1.ae / NULLIF(j1.qe, 0), 0) - 1) * 1000 AS DECIMAL(30,8)), 0) AS ip,
         ROUND(CAST(j1.a1 - j1.ae AS DECIMAL(30,8)), 0) AS net,
         CONCAT(CASE WHEN j1.sec = 'section15' THEN '같은 리포트의 다른 관심그룹 구매 고객 대비'
                     WHEN j1.sec = 'section17' THEN '관심그룹 미구매 고객 대비(참고 — 관심그룹이 1개라 다른 관심그룹 비교 없음)'
                     ELSE '비교 고객 없음' END,
                CASE WHEN bp.flt = 1 THEN ' · 상위그룹 = 속성 필터 대상 합계' ELSE '' END) AS basis
  FROM grp CROSS JOIN bp LEFT JOIN j1 ON j1.g = grp.g LEFT JOIN s16 ON s16.g = grp.g AND j1.sec = 'section15'
  WHERE COALESCE(grp.sa, 0) > 0
),
j3 AS (        -- 유형 판정 (결정 D3)
  SELECT j2.*,
         CASE WHEN j2.sec IS NULL THEN '판단 보류(비교 가능 구매 고객 없음)'
              WHEN j2.nb < bp.min_n THEN '판단 보류(비교 가능 구매 고객 30명 미만)'
              WHEN j2.ia IS NULL OR j2.iq IS NULL OR j2.ip IS NULL THEN '판단 보류(비교 값 없음)'
              WHEN j2.ia > bp.cut AND j2.iq > bp.cut THEN '순증 — 판매량 확대형'
              WHEN j2.ia > bp.cut THEN '순증 — 고가 전환형'
              WHEN j2.ia < -bp.cut AND j2.iq >= -bp.cut AND j2.ip <= -bp.cut THEN '순감 — 저가 대체형'
              WHEN j2.ia < -bp.cut THEN '순감 — 구매 축소형'
              ELSE '잠식 — 중립형' END AS typ
  FROM j2 CROSS JOIN bp
),
j4 AS (        -- 해석 대상 (결정 W2)
  SELECT j3.*,
         CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END AS ok,
         SUM(CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END) OVER () AS nok,
         SUM(CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END) OVER () AS npos,
         ROW_NUMBER() OVER (PARTITION BY CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END ORDER BY sa DESC, gno) AS prk
  FROM j3
),
jd AS (
  SELECT j4.*,
         CASE WHEN ok = 0 THEN 'N'
              WHEN nok <= bp.sel_min OR g = bp.focus_g OR typ LIKE '순감%' OR typ LIKE '잠식%' OR prk <= CEIL(npos * bp.top_share) THEN 'Y'
              ELSE 'N' END AS yn,
         CASE WHEN ok = 0 THEN '판단 보류'
              WHEN nok <= bp.sel_min THEN '판정 가능 10개 이하 — 전부'
              WHEN g = bp.focus_g THEN '체인 초점 상품'
              WHEN typ LIKE '순감%' OR typ LIKE '잠식%' THEN '순감 · 잠식 — 전부'
              WHEN prk <= CEIL(npos * bp.top_share) THEN CONCAT('순증 중 관심그룹 판매액 상위 ', prk, '위')
              ELSE CONCAT('순증 중 관심그룹 판매액 ', prk, '위') END AS why,
         CONCAT(CASE WHEN ia > 0 THEN '+' ELSE '' END, CAST(ia / 10 AS DECIMAL(12,1))) AS t_ia,
         CONCAT(CASE WHEN iq > 0 THEN '+' ELSE '' END, CAST(iq / 10 AS DECIMAL(12,1))) AS t_iq,
         CONCAT(CASE WHEN ip > 0 THEN '+' ELSE '' END, CAST(ip / 10 AS DECIMAL(12,1))) AS t_ip
  FROM j4 CROSS JOIN bp
)
,
s3 AS (SELECT MAX(CASE WHEN cl = '판매액' THEN v1 END) AS a0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS a1,
                  MAX(CASE WHEN cl = '고객 수' THEN v1 END) AS c0, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS c1
           FROM s WHERE sec = 'section3' AND g = ''),
s2 AS (SELECT g, MAX(CASE WHEN cl = '판매액' THEN v1 END) AS b0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS b1
       FROM s WHERE sec = 'section2' AND g <> '' GROUP BY g)
SELECT 0 AS `관심그룹_번호`, CASE WHEN bp.flt = 1 THEN '상위그룹 전체(속성 필터 대상 합계)' ELSE '상위그룹 전체' END AS `관심그룹`,
       CAST(ROUND(CAST(s3.a1 AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS `이후 판매액(만 원)`, FORMAT(s3.c1, 0) AS `이후 고객 수`, '-' AS `평균 판매가(판매 단위 1개, 원)`, '-' AS `상위그룹 판매액 중 비중(%)`,
       CAST(ROUND(CAST(s3.a0 AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS `상위그룹 이전 판매액(만 원)`, CASE WHEN ROUND(CAST(CAST(s3.a1 - s3.a0 AS DECIMAL(30,8)) * 1000 / NULLIF(s3.a0, 0) AS DECIMAL(30,8)), 0) IS NULL THEN '-' ELSE CONCAT(CASE WHEN ROUND(CAST(CAST(s3.a1 - s3.a0 AS DECIMAL(30,8)) * 1000 / NULLIF(s3.a0, 0) AS DECIMAL(30,8)), 0) > 0 THEN '+' ELSE '' END, CAST(ROUND(CAST(CAST(s3.a1 - s3.a0 AS DECIMAL(30,8)) * 1000 / NULLIF(s3.a0, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1))) END AS `상위그룹 판매액 증감(%)`,
       '-' AS `구매 고객의 상위그룹 판매액 증감(%) — 참고`, '기준' AS `해석_대상`, NULL AS `해석_순서`
FROM s3 CROSS JOIN bp
UNION ALL
SELECT gno, nm, CAST(ROUND(CAST(jd.sa AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)), FORMAT(jd.sc, 0),
       CASE WHEN COALESCE(g0.sq, 0) > 0 THEN FORMAT(ROUND(CAST(jd.sa AS DECIMAL(30,4)) / g0.sq, 0), 0) ELSE '-' END,
       CAST(CAST(ROUND(CAST(CAST(jd.sa AS DECIMAL(30,8)) * 1000 / NULLIF(s3.a1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS CHAR),
       '-', '-', CASE WHEN ROUND(CAST(CAST(s2.b1 - s2.b0 AS DECIMAL(30,8)) * 1000 / NULLIF(s2.b0, 0) AS DECIMAL(30,8)), 0) IS NULL THEN '-' ELSE CONCAT(CASE WHEN ROUND(CAST(CAST(s2.b1 - s2.b0 AS DECIMAL(30,8)) * 1000 / NULLIF(s2.b0, 0) AS DECIMAL(30,8)), 0) > 0 THEN '+' ELSE '' END, CAST(ROUND(CAST(CAST(s2.b1 - s2.b0 AS DECIMAL(30,8)) * 1000 / NULLIF(s2.b0, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1))) END, yn, CASE WHEN yn = 'Y' THEN gno END
FROM jd JOIN g0 ON g0.g = jd.g CROSS JOIN s3 LEFT JOIN s2 ON s2.g = jd.g
ORDER BY 1;

-- @@ 가공데이터-3. 고객 구성 — 신규 · 추가 · 유지 · 스위칭
WITH
bp AS (
  SELECT 900001 AS report_id,          -- 리포트 번호 (웹서버가 바꿔 넣음)
         COALESCE('이전기간 → 이후기간', '') AS per_txt, -- 분석 기간 글자 (NULL 이면 판정 문장이 통째로 NULL 이 되므로 COALESCE) (웹서버가 '2025-06-01 ~ 2025-08-31 → 2026-06-01 ~ 2026-08-31' 형식으로 바꿔 넣음)
         12   AS p0_m,                 -- 이전기간 개월 수 (웹서버가 바꿔 넣음) — 6 미만이면 '신규' 비중 과대 가능 표시(결정 D7)
         ''   AS focus_g,              -- 신상품 분석 체인 초점 관심그룹 Key (없으면 '')
         0    AS flt,                  -- 속성 필터(제조사 · 브랜드 · 서브브랜드 등, 4개사Only 포함) 있음 1 / 없음 0 — 웹서버가 리포트 세팅으로 판별 (G27)
         30   AS min_n,                -- 판단 보류 : 비교 가능 구매 고객 이 수 미만
         30   AS cut,                  -- 순증 · 순감 · 저가 대체 경계 = 3.0 (%p · %) 를 1000 배 정수로 (표시 소수 1자리 값으로 판정 — G26)
         10   AS sel_min,              -- 해석 대상 : 판정 가능 관심그룹이 이 수 이하이면 전부
         0.25 AS top_share,            --   넘으면 순감 · 잠식 전부 + 순증 중 관심그룹 판매액 상위 이 비율(올림) + 체인 초점
         5    AS src_n                 -- 스위칭 출처 표 : 관심그룹마다 출처 판매액 상위 이 수
         -- 주의 : 판정 이름 · 사유 · 기준 문구('30명' · '3.0' · '10개 이하' · '상위 n위' · '6개월')는 문자열이므로 위 값을 바꾸면 문구도 함께 고침
),
s AS (         -- 결과 표 dm_sales_decompose_01 (문자 칸은 연결 콜레이션으로 — G16)
  SELECT CAST(m.section AS CHAR) AS sec, CAST(m.class AS CHAR) AS cl,
         CAST(COALESCE(m.target_group, '') AS CHAR) AS g, CAST(m.target_display_nm AS CHAR) AS n,
         m.val_1 AS v1, m.val_2 AS v2, m.val_3 AS v3
  FROM dm_sales_decompose_01 m JOIN bp ON m.report_id = bp.report_id
),
g0 AS (        -- 관심그룹 이후기간 실적 (section1)
  SELECT g, MAX(n) AS n,
         MAX(CASE WHEN cl = '판매액' THEN v2 END) AS sa, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS sc,
         MAX(CASE WHEN cl = '판매량' THEN v2 END) AS sq
  FROM s WHERE sec = 'section1' AND g <> '' GROUP BY g
),
grp AS (       -- 관심그룹_번호 (G14) = 이후기간 관심그룹 판매액 순 한 번만. 같은 이름이면 Key 끝 4자리 병기
  SELECT g, sa, sc, sq,
         CASE WHEN COUNT(*) OVER (PARTITION BY n) > 1 THEN CONCAT(n, ' (', RIGHT(g, 4), ')') ELSE n END AS nm,
         ROW_NUMBER() OVER (ORDER BY COALESCE(sa, 0) DESC, n, g) AS gno
  FROM g0
),
nr AS (        -- 새 집계 리포트 여부 : section15 · 17 이 하나라도 있으면 1 (옛 리포트는 0 — 가공데이터-1 · 3 · 가공데이터-7 판정 이름 모음을 내보내지 않음. 가공데이터-4 · 6 은 비교 행 · 제조사 행이 없어 0행)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM s WHERE sec IN ('section15', 'section17')) THEN 1 ELSE 0 END AS newrep
),
sb AS (        -- 판매량 · 평균단가 기준 (section18 class — '용량(G)' · '용량(ML)' · '낱개', 없으면 낱개) : bq 판매량 앞말 · bu 평균단가 단위 · m 평균단가 배수 · isv 용량 기준 여부
  SELECT CASE WHEN b LIKE '용량(%' THEN LOWER(b) ELSE '낱개' END AS bq,
         CASE WHEN b LIKE '용량(%' THEN CONCAT('100', LOWER(SUBSTRING(b, 4, CHAR_LENGTH(b) - 4)), '당') ELSE '1개당' END AS bu,
         CASE WHEN b LIKE '용량(%' THEN 100 ELSE 1 END AS m,
         CASE WHEN b LIKE '용량(%' THEN 1 ELSE 0 END AS isv,
         h18        -- [3차 검토] section18 행 있음 1 / 없음 0 (낱개 안내 사유를 나눔)
  FROM (SELECT COALESCE(MAX(CASE WHEN sec = 'section18' THEN cl END), '낱개') AS b,
               MAX(CASE WHEN sec = 'section18' THEN 1 ELSE 0 END) AS h18 FROM s) t
),
j0 AS (        -- 순증 비교 : section15(비교군 = 다른 관심그룹 구매 고객) · section17(비교군 = 관심그룹 미구매 고객)
  SELECT g, sec,
         MAX(CASE WHEN cl = '판매액' THEN v1 END) AS a0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS a1, MAX(CASE WHEN cl = '판매액' THEN v3 END) AS ae,
         MAX(CASE WHEN cl = '판매량' THEN v1 END) AS q0, MAX(CASE WHEN cl = '판매량' THEN v2 END) AS q1, MAX(CASE WHEN cl = '판매량' THEN v3 END) AS qe,
         MAX(CASE WHEN cl = '구매 횟수' THEN v1 END) AS o0, MAX(CASE WHEN cl = '구매 횟수' THEN v2 END) AS o1, MAX(CASE WHEN cl = '구매 횟수' THEN v3 END) AS oe,
         MAX(CASE WHEN cl = '고객 수' THEN v1 END) AS nb, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS nall, MAX(CASE WHEN cl = '고객 수' THEN v3 END) AS nc
  FROM s WHERE sec IN ('section15', 'section17') AND g <> '' GROUP BY g, sec
),
j1 AS (        -- section15(다른 관심그룹 구매 고객 비교). 관심그룹이 1개인 리포트만 section17(미구매 고객 비교 — 참고)
  SELECT j.* FROM j0 j
  WHERE j.sec = 'section15' OR (j.sec = 'section17' AND (SELECT COUNT(*) FROM g0) = 1)
),
s16 AS (SELECT g, MAX(v1) AS ta1, MAX(v2) AS net16 FROM s WHERE sec = 'section16' AND cl = '판매액' AND g <> '' GROUP BY g),
j2 AS (        -- 표시 값(소수 1자리)을 1000 배 정수로 : ia 판매액 순증 %p · iq 판매량 순증 %p · ip 평균단가 효과 % (실제 평균단가 ÷ 기대 평균단가 − 1)
  SELECT grp.g, grp.gno, grp.nm, grp.sa, grp.sc, j1.sec, j1.a0, j1.a1, j1.ae, j1.q0, j1.q1, j1.qe, j1.o0, j1.o1, j1.oe,
         COALESCE(j1.nb, 0) AS nb, j1.nall, j1.nc, s16.ta1,
         ROUND(CAST((j1.a1 - j1.ae) * 1000 / NULLIF(j1.a0, 0) AS DECIMAL(30,8)), 0) AS ia,
         ROUND(CAST((j1.q1 - j1.qe) * 1000 / NULLIF(j1.q0, 0) AS DECIMAL(30,8)), 0) AS iq,
         ROUND(CAST(((j1.a1 / NULLIF(j1.q1, 0)) / NULLIF(j1.ae / NULLIF(j1.qe, 0), 0) - 1) * 1000 AS DECIMAL(30,8)), 0) AS ip,
         ROUND(CAST(j1.a1 - j1.ae AS DECIMAL(30,8)), 0) AS net,
         CONCAT(CASE WHEN j1.sec = 'section15' THEN '같은 리포트의 다른 관심그룹 구매 고객 대비'
                     WHEN j1.sec = 'section17' THEN '관심그룹 미구매 고객 대비(참고 — 관심그룹이 1개라 다른 관심그룹 비교 없음)'
                     ELSE '비교 고객 없음' END,
                CASE WHEN bp.flt = 1 THEN ' · 상위그룹 = 속성 필터 대상 합계' ELSE '' END) AS basis
  FROM grp CROSS JOIN bp LEFT JOIN j1 ON j1.g = grp.g LEFT JOIN s16 ON s16.g = grp.g AND j1.sec = 'section15'
  WHERE COALESCE(grp.sa, 0) > 0
),
j3 AS (        -- 유형 판정 (결정 D3)
  SELECT j2.*,
         CASE WHEN j2.sec IS NULL THEN '판단 보류(비교 가능 구매 고객 없음)'
              WHEN j2.nb < bp.min_n THEN '판단 보류(비교 가능 구매 고객 30명 미만)'
              WHEN j2.ia IS NULL OR j2.iq IS NULL OR j2.ip IS NULL THEN '판단 보류(비교 값 없음)'
              WHEN j2.ia > bp.cut AND j2.iq > bp.cut THEN '순증 — 판매량 확대형'
              WHEN j2.ia > bp.cut THEN '순증 — 고가 전환형'
              WHEN j2.ia < -bp.cut AND j2.iq >= -bp.cut AND j2.ip <= -bp.cut THEN '순감 — 저가 대체형'
              WHEN j2.ia < -bp.cut THEN '순감 — 구매 축소형'
              ELSE '잠식 — 중립형' END AS typ
  FROM j2 CROSS JOIN bp
),
j4 AS (        -- 해석 대상 (결정 W2)
  SELECT j3.*,
         CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END AS ok,
         SUM(CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END) OVER () AS nok,
         SUM(CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END) OVER () AS npos,
         ROW_NUMBER() OVER (PARTITION BY CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END ORDER BY sa DESC, gno) AS prk
  FROM j3
),
jd AS (
  SELECT j4.*,
         CASE WHEN ok = 0 THEN 'N'
              WHEN nok <= bp.sel_min OR g = bp.focus_g OR typ LIKE '순감%' OR typ LIKE '잠식%' OR prk <= CEIL(npos * bp.top_share) THEN 'Y'
              ELSE 'N' END AS yn,
         CASE WHEN ok = 0 THEN '판단 보류'
              WHEN nok <= bp.sel_min THEN '판정 가능 10개 이하 — 전부'
              WHEN g = bp.focus_g THEN '체인 초점 상품'
              WHEN typ LIKE '순감%' OR typ LIKE '잠식%' THEN '순감 · 잠식 — 전부'
              WHEN prk <= CEIL(npos * bp.top_share) THEN CONCAT('순증 중 관심그룹 판매액 상위 ', prk, '위')
              ELSE CONCAT('순증 중 관심그룹 판매액 ', prk, '위') END AS why,
         CONCAT(CASE WHEN ia > 0 THEN '+' ELSE '' END, CAST(ia / 10 AS DECIMAL(12,1))) AS t_ia,
         CONCAT(CASE WHEN iq > 0 THEN '+' ELSE '' END, CAST(iq / 10 AS DECIMAL(12,1))) AS t_iq,
         CONCAT(CASE WHEN ip > 0 THEN '+' ELSE '' END, CAST(ip / 10 AS DECIMAL(12,1))) AS t_ip
  FROM j4 CROSS JOIN bp
)
,
cm AS (SELECT g, MAX(CASE WHEN sec = 'section1' AND cl = '고객 수' THEN v2 END) AS c_section1,
         MAX(CASE WHEN sec = 'section4' AND cl = '고객 수' THEN v2 END) AS c_section4,
         MAX(CASE WHEN sec = 'section5' AND cl = '고객 수' THEN v2 END) AS c_section5,
         MAX(CASE WHEN sec = 'section6' AND cl = '고객 수' THEN v2 END) AS c_section6,
         MAX(CASE WHEN sec = 'section7' AND cl = '고객 수' THEN v2 END) AS c_section7,
         MAX(CASE WHEN sec = 'section13' AND cl = '고객 수' THEN v2 END) AS c_section13,
         MAX(CASE WHEN sec = 'section14' AND cl = '고객 수' THEN v2 END) AS c_section14,
         MAX(CASE WHEN sec = 'section1' AND cl = '판매액' THEN v2 END) AS a_section1,
         MAX(CASE WHEN sec = 'section4' AND cl = '판매액' THEN v2 END) AS a_section4,
         MAX(CASE WHEN sec = 'section5' AND cl = '판매액' THEN v2 END) AS a_section5,
         MAX(CASE WHEN sec = 'section6' AND cl = '판매액' THEN v2 END) AS a_section6,
         MAX(CASE WHEN sec = 'section7' AND cl = '판매액' THEN v2 END) AS a_section7,
         MAX(CASE WHEN sec = 'section13' AND cl = '판매액' THEN v2 END) AS a_section13,
         MAX(CASE WHEN sec = 'section14' AND cl = '판매액' THEN v2 END) AS a_section14
       FROM s WHERE g <> '' AND sec IN ('section1','section4','section5','section6','section7','section13','section14') GROUP BY g),
c2 AS (SELECT c.*, ROUND(CAST(CAST(COALESCE(c.a_section4, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) + ROUND(CAST(CAST(COALESCE(c.a_section5, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) AS i_new, ROUND(CAST(CAST(COALESCE(c.a_section13, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) + ROUND(CAST(CAST(COALESCE(c.a_section14, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) AS i_add, ROUND(CAST(CAST(COALESCE(c.a_section7, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) AS i_sw FROM cm c)
SELECT jd.gno AS `관심그룹_번호`, jd.nm AS `관심그룹`, FORMAT(c.c_section1, 0) AS `구매 고객 수`,
       CAST(ROUND(CAST(CAST(COALESCE(c.c_section4, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.c_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `상위그룹 신규(고객 수 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.c_section5, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.c_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `매장 신규(고객 수 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.c_section13, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.c_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `추가 · 유지 구매 — 유지(고객 수 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.c_section14, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.c_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `추가 · 유지 구매 — 첫 구매(고객 수 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.c_section7, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.c_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `스위칭(고객 수 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.a_section4, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `상위그룹 신규(판매액 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.a_section5, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `매장 신규(판매액 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.a_section13, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `추가 · 유지 구매 — 유지(판매액 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.a_section14, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `추가 · 유지 구매 — 첫 구매(판매액 %)`,
       CAST(ROUND(CAST(CAST(COALESCE(c.a_section7, 0) AS DECIMAL(30,8)) * 1000 / NULLIF(c.a_section1, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1)) AS `스위칭(판매액 %)`,
       CONCAT(CASE WHEN c.i_new >= c.i_sw AND c.i_new >= c.i_add THEN '신규 고객 유입 중심'
                   WHEN c.i_sw >= c.i_add THEN '스위칭 유입 중심'
                   ELSE '기존 고객 추가 · 유지 구매 중심' END, ' (판매액 기준)',
              CASE WHEN bp.p0_m < 6 AND c.i_new >= c.i_sw AND c.i_new >= c.i_add THEN ' — 이전기간 6개월 미만이라 신규 비중이 크게 나올 수 있음' ELSE '' END) AS `고객 구성 판정`,
       jd.yn AS `해석_대상`, CASE WHEN jd.yn = 'Y' THEN jd.gno END AS `해석_순서`
FROM jd JOIN c2 c ON c.g = jd.g CROSS JOIN bp CROSS JOIN nr
WHERE COALESCE(c.c_section1, 0) > 0 AND nr.newrep = 1
ORDER BY jd.gno;

-- @@ 가공데이터-4. 상위그룹 순증 분해 — 판매량 · 평균단가
WITH
bp AS (
  SELECT 900001 AS report_id,          -- 리포트 번호 (웹서버가 바꿔 넣음)
         COALESCE('이전기간 → 이후기간', '') AS per_txt, -- 분석 기간 글자 (NULL 이면 판정 문장이 통째로 NULL 이 되므로 COALESCE) (웹서버가 '2025-06-01 ~ 2025-08-31 → 2026-06-01 ~ 2026-08-31' 형식으로 바꿔 넣음)
         12   AS p0_m,                 -- 이전기간 개월 수 (웹서버가 바꿔 넣음) — 6 미만이면 '신규' 비중 과대 가능 표시(결정 D7)
         ''   AS focus_g,              -- 신상품 분석 체인 초점 관심그룹 Key (없으면 '')
         0    AS flt,                  -- 속성 필터(제조사 · 브랜드 · 서브브랜드 등, 4개사Only 포함) 있음 1 / 없음 0 — 웹서버가 리포트 세팅으로 판별 (G27)
         30   AS min_n,                -- 판단 보류 : 비교 가능 구매 고객 이 수 미만
         30   AS cut,                  -- 순증 · 순감 · 저가 대체 경계 = 3.0 (%p · %) 를 1000 배 정수로 (표시 소수 1자리 값으로 판정 — G26)
         10   AS sel_min,              -- 해석 대상 : 판정 가능 관심그룹이 이 수 이하이면 전부
         0.25 AS top_share,            --   넘으면 순감 · 잠식 전부 + 순증 중 관심그룹 판매액 상위 이 비율(올림) + 체인 초점
         5    AS src_n                 -- 스위칭 출처 표 : 관심그룹마다 출처 판매액 상위 이 수
         -- 주의 : 판정 이름 · 사유 · 기준 문구('30명' · '3.0' · '10개 이하' · '상위 n위' · '6개월')는 문자열이므로 위 값을 바꾸면 문구도 함께 고침
),
s AS (         -- 결과 표 dm_sales_decompose_01 (문자 칸은 연결 콜레이션으로 — G16)
  SELECT CAST(m.section AS CHAR) AS sec, CAST(m.class AS CHAR) AS cl,
         CAST(COALESCE(m.target_group, '') AS CHAR) AS g, CAST(m.target_display_nm AS CHAR) AS n,
         m.val_1 AS v1, m.val_2 AS v2, m.val_3 AS v3
  FROM dm_sales_decompose_01 m JOIN bp ON m.report_id = bp.report_id
),
g0 AS (        -- 관심그룹 이후기간 실적 (section1)
  SELECT g, MAX(n) AS n,
         MAX(CASE WHEN cl = '판매액' THEN v2 END) AS sa, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS sc,
         MAX(CASE WHEN cl = '판매량' THEN v2 END) AS sq
  FROM s WHERE sec = 'section1' AND g <> '' GROUP BY g
),
grp AS (       -- 관심그룹_번호 (G14) = 이후기간 관심그룹 판매액 순 한 번만. 같은 이름이면 Key 끝 4자리 병기
  SELECT g, sa, sc, sq,
         CASE WHEN COUNT(*) OVER (PARTITION BY n) > 1 THEN CONCAT(n, ' (', RIGHT(g, 4), ')') ELSE n END AS nm,
         ROW_NUMBER() OVER (ORDER BY COALESCE(sa, 0) DESC, n, g) AS gno
  FROM g0
),
nr AS (        -- 새 집계 리포트 여부 : section15 · 17 이 하나라도 있으면 1 (옛 리포트는 0 — 가공데이터-1 · 3 · 가공데이터-7 판정 이름 모음을 내보내지 않음. 가공데이터-4 · 6 은 비교 행 · 제조사 행이 없어 0행)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM s WHERE sec IN ('section15', 'section17')) THEN 1 ELSE 0 END AS newrep
),
sb AS (        -- 판매량 · 평균단가 기준 (section18 class — '용량(G)' · '용량(ML)' · '낱개', 없으면 낱개) : bq 판매량 앞말 · bu 평균단가 단위 · m 평균단가 배수 · isv 용량 기준 여부
  SELECT CASE WHEN b LIKE '용량(%' THEN LOWER(b) ELSE '낱개' END AS bq,
         CASE WHEN b LIKE '용량(%' THEN CONCAT('100', LOWER(SUBSTRING(b, 4, CHAR_LENGTH(b) - 4)), '당') ELSE '1개당' END AS bu,
         CASE WHEN b LIKE '용량(%' THEN 100 ELSE 1 END AS m,
         CASE WHEN b LIKE '용량(%' THEN 1 ELSE 0 END AS isv,
         h18        -- [3차 검토] section18 행 있음 1 / 없음 0 (낱개 안내 사유를 나눔)
  FROM (SELECT COALESCE(MAX(CASE WHEN sec = 'section18' THEN cl END), '낱개') AS b,
               MAX(CASE WHEN sec = 'section18' THEN 1 ELSE 0 END) AS h18 FROM s) t
),
j0 AS (        -- 순증 비교 : section15(비교군 = 다른 관심그룹 구매 고객) · section17(비교군 = 관심그룹 미구매 고객)
  SELECT g, sec,
         MAX(CASE WHEN cl = '판매액' THEN v1 END) AS a0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS a1, MAX(CASE WHEN cl = '판매액' THEN v3 END) AS ae,
         MAX(CASE WHEN cl = '판매량' THEN v1 END) AS q0, MAX(CASE WHEN cl = '판매량' THEN v2 END) AS q1, MAX(CASE WHEN cl = '판매량' THEN v3 END) AS qe,
         MAX(CASE WHEN cl = '구매 횟수' THEN v1 END) AS o0, MAX(CASE WHEN cl = '구매 횟수' THEN v2 END) AS o1, MAX(CASE WHEN cl = '구매 횟수' THEN v3 END) AS oe,
         MAX(CASE WHEN cl = '고객 수' THEN v1 END) AS nb, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS nall, MAX(CASE WHEN cl = '고객 수' THEN v3 END) AS nc
  FROM s WHERE sec IN ('section15', 'section17') AND g <> '' GROUP BY g, sec
),
j1 AS (        -- section15(다른 관심그룹 구매 고객 비교). 관심그룹이 1개인 리포트만 section17(미구매 고객 비교 — 참고)
  SELECT j.* FROM j0 j
  WHERE j.sec = 'section15' OR (j.sec = 'section17' AND (SELECT COUNT(*) FROM g0) = 1)
),
s16 AS (SELECT g, MAX(v1) AS ta1, MAX(v2) AS net16 FROM s WHERE sec = 'section16' AND cl = '판매액' AND g <> '' GROUP BY g),
j2 AS (        -- 표시 값(소수 1자리)을 1000 배 정수로 : ia 판매액 순증 %p · iq 판매량 순증 %p · ip 평균단가 효과 % (실제 평균단가 ÷ 기대 평균단가 − 1)
  SELECT grp.g, grp.gno, grp.nm, grp.sa, grp.sc, j1.sec, j1.a0, j1.a1, j1.ae, j1.q0, j1.q1, j1.qe, j1.o0, j1.o1, j1.oe,
         COALESCE(j1.nb, 0) AS nb, j1.nall, j1.nc, s16.ta1,
         ROUND(CAST((j1.a1 - j1.ae) * 1000 / NULLIF(j1.a0, 0) AS DECIMAL(30,8)), 0) AS ia,
         ROUND(CAST((j1.q1 - j1.qe) * 1000 / NULLIF(j1.q0, 0) AS DECIMAL(30,8)), 0) AS iq,
         ROUND(CAST(((j1.a1 / NULLIF(j1.q1, 0)) / NULLIF(j1.ae / NULLIF(j1.qe, 0), 0) - 1) * 1000 AS DECIMAL(30,8)), 0) AS ip,
         ROUND(CAST(j1.a1 - j1.ae AS DECIMAL(30,8)), 0) AS net,
         CONCAT(CASE WHEN j1.sec = 'section15' THEN '같은 리포트의 다른 관심그룹 구매 고객 대비'
                     WHEN j1.sec = 'section17' THEN '관심그룹 미구매 고객 대비(참고 — 관심그룹이 1개라 다른 관심그룹 비교 없음)'
                     ELSE '비교 고객 없음' END,
                CASE WHEN bp.flt = 1 THEN ' · 상위그룹 = 속성 필터 대상 합계' ELSE '' END) AS basis
  FROM grp CROSS JOIN bp LEFT JOIN j1 ON j1.g = grp.g LEFT JOIN s16 ON s16.g = grp.g AND j1.sec = 'section15'
  WHERE COALESCE(grp.sa, 0) > 0
),
j3 AS (        -- 유형 판정 (결정 D3)
  SELECT j2.*,
         CASE WHEN j2.sec IS NULL THEN '판단 보류(비교 가능 구매 고객 없음)'
              WHEN j2.nb < bp.min_n THEN '판단 보류(비교 가능 구매 고객 30명 미만)'
              WHEN j2.ia IS NULL OR j2.iq IS NULL OR j2.ip IS NULL THEN '판단 보류(비교 값 없음)'
              WHEN j2.ia > bp.cut AND j2.iq > bp.cut THEN '순증 — 판매량 확대형'
              WHEN j2.ia > bp.cut THEN '순증 — 고가 전환형'
              WHEN j2.ia < -bp.cut AND j2.iq >= -bp.cut AND j2.ip <= -bp.cut THEN '순감 — 저가 대체형'
              WHEN j2.ia < -bp.cut THEN '순감 — 구매 축소형'
              ELSE '잠식 — 중립형' END AS typ
  FROM j2 CROSS JOIN bp
),
j4 AS (        -- 해석 대상 (결정 W2)
  SELECT j3.*,
         CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END AS ok,
         SUM(CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END) OVER () AS nok,
         SUM(CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END) OVER () AS npos,
         ROW_NUMBER() OVER (PARTITION BY CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END ORDER BY sa DESC, gno) AS prk
  FROM j3
),
jd AS (
  SELECT j4.*,
         CASE WHEN ok = 0 THEN 'N'
              WHEN nok <= bp.sel_min OR g = bp.focus_g OR typ LIKE '순감%' OR typ LIKE '잠식%' OR prk <= CEIL(npos * bp.top_share) THEN 'Y'
              ELSE 'N' END AS yn,
         CASE WHEN ok = 0 THEN '판단 보류'
              WHEN nok <= bp.sel_min THEN '판정 가능 10개 이하 — 전부'
              WHEN g = bp.focus_g THEN '체인 초점 상품'
              WHEN typ LIKE '순감%' OR typ LIKE '잠식%' THEN '순감 · 잠식 — 전부'
              WHEN prk <= CEIL(npos * bp.top_share) THEN CONCAT('순증 중 관심그룹 판매액 상위 ', prk, '위')
              ELSE CONCAT('순증 중 관심그룹 판매액 ', prk, '위') END AS why,
         CONCAT(CASE WHEN ia > 0 THEN '+' ELSE '' END, CAST(ia / 10 AS DECIMAL(12,1))) AS t_ia,
         CONCAT(CASE WHEN iq > 0 THEN '+' ELSE '' END, CAST(iq / 10 AS DECIMAL(12,1))) AS t_iq,
         CONCAT(CASE WHEN ip > 0 THEN '+' ELSE '' END, CAST(ip / 10 AS DECIMAL(12,1))) AS t_ip
  FROM j4 CROSS JOIN bp
)
SELECT gno AS `관심그룹_번호`, nm AS `관심그룹`, typ AS `상위그룹 순증 판정`,
       CAST(ROUND(CAST(a0 AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS `이전 상위그룹 판매액(만 원)`, CAST(ROUND(CAST(a1 AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS `이후 실제(만 원)`, CAST(ROUND(CAST(ae AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS `이후 기대(만 원)`,
       CONCAT(CASE WHEN CAST(ROUND(CAST(net AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) > 0 THEN '+' ELSE '' END, CAST(ROUND(CAST(net AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1))) AS `순증 금액(만 원)`,
       FORMAT(q0, 0) AS `이전 판매량`, FORMAT(q1, 0) AS `이후 실제 판매량`, FORMAT(ROUND(CAST(qe AS DECIMAL(30,4)), 0), 0) AS `이후 기대 판매량`,
       FORMAT(ROUND(CAST(a0 AS DECIMAL(30,4)) * sb.m / NULLIF(q0, 0), 0), 0) AS `이전 평균단가(원)`,
       FORMAT(ROUND(CAST(a1 AS DECIMAL(30,4)) * sb.m / NULLIF(q1, 0), 0), 0) AS `이후 실제 평균단가(원)`,
       FORMAT(ROUND(CAST(ae AS DECIMAL(30,4)) * sb.m / NULLIF(CAST(qe AS DECIMAL(30,4)), 0), 0), 0) AS `이후 기대 평균단가(원)`,
       CONCAT(sb.bq, ' 판매량 · 평균단가 ', sb.bu) AS `판매량 · 평균단가 기준`,
       CASE WHEN ROUND(CAST(CAST(o1 - oe AS DECIMAL(30,8)) * 1000 / NULLIF(o0, 0) AS DECIMAL(30,8)), 0) IS NULL THEN '-' ELSE CONCAT(CASE WHEN ROUND(CAST(CAST(o1 - oe AS DECIMAL(30,8)) * 1000 / NULLIF(o0, 0) AS DECIMAL(30,8)), 0) > 0 THEN '+' ELSE '' END, CAST(ROUND(CAST(CAST(o1 - oe AS DECIMAL(30,8)) * 1000 / NULLIF(o0, 0) AS DECIMAL(30,8)), 0) / 10 AS DECIMAL(12,1))) END AS `구매 횟수 순증(%p)`,
       FORMAT(nb, 0) AS `비교 가능 구매 고객 수`, FORMAT(nc, 0) AS `비교 고객 수`, basis AS `비교 기준`,
       CASE WHEN ok = 0 THEN CONCAT(nm, ' — ', typ, ', ', basis, ', ', per_txt)
            ELSE CONCAT(nm, ' — 기대 대비 ', sb.bq, ' 판매량 ', t_iq, '%p · 평균단가(', sb.bu, ') ', t_ip, '% → 상위그룹 판매액 ', t_ia, '%p, ', typ, ' (', basis, ', ', per_txt, ')') END AS `분해_문장`,
       yn AS `해석_대상`, CASE WHEN yn = 'Y' THEN gno END AS `해석_순서`
FROM jd CROSS JOIN bp CROSS JOIN sb WHERE sec IS NOT NULL ORDER BY gno;

-- @@ 가공데이터-5. 스위칭 출처 상위 단품 · 평균단가 차이
WITH
bp AS (
  SELECT 900001 AS report_id,          -- 리포트 번호 (웹서버가 바꿔 넣음)
         COALESCE('이전기간 → 이후기간', '') AS per_txt, -- 분석 기간 글자 (NULL 이면 판정 문장이 통째로 NULL 이 되므로 COALESCE) (웹서버가 '2025-06-01 ~ 2025-08-31 → 2026-06-01 ~ 2026-08-31' 형식으로 바꿔 넣음)
         12   AS p0_m,                 -- 이전기간 개월 수 (웹서버가 바꿔 넣음) — 6 미만이면 '신규' 비중 과대 가능 표시(결정 D7)
         ''   AS focus_g,              -- 신상품 분석 체인 초점 관심그룹 Key (없으면 '')
         0    AS flt,                  -- 속성 필터(제조사 · 브랜드 · 서브브랜드 등, 4개사Only 포함) 있음 1 / 없음 0 — 웹서버가 리포트 세팅으로 판별 (G27)
         30   AS min_n,                -- 판단 보류 : 비교 가능 구매 고객 이 수 미만
         30   AS cut,                  -- 순증 · 순감 · 저가 대체 경계 = 3.0 (%p · %) 를 1000 배 정수로 (표시 소수 1자리 값으로 판정 — G26)
         10   AS sel_min,              -- 해석 대상 : 판정 가능 관심그룹이 이 수 이하이면 전부
         0.25 AS top_share,            --   넘으면 순감 · 잠식 전부 + 순증 중 관심그룹 판매액 상위 이 비율(올림) + 체인 초점
         5    AS src_n                 -- 스위칭 출처 표 : 관심그룹마다 출처 판매액 상위 이 수
         -- 주의 : 판정 이름 · 사유 · 기준 문구('30명' · '3.0' · '10개 이하' · '상위 n위' · '6개월')는 문자열이므로 위 값을 바꾸면 문구도 함께 고침
),
s AS (         -- 결과 표 dm_sales_decompose_01 (문자 칸은 연결 콜레이션으로 — G16)
  SELECT CAST(m.section AS CHAR) AS sec, CAST(m.class AS CHAR) AS cl,
         CAST(COALESCE(m.target_group, '') AS CHAR) AS g, CAST(m.target_display_nm AS CHAR) AS n,
         m.val_1 AS v1, m.val_2 AS v2, m.val_3 AS v3
  FROM dm_sales_decompose_01 m JOIN bp ON m.report_id = bp.report_id
),
g0 AS (        -- 관심그룹 이후기간 실적 (section1)
  SELECT g, MAX(n) AS n,
         MAX(CASE WHEN cl = '판매액' THEN v2 END) AS sa, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS sc,
         MAX(CASE WHEN cl = '판매량' THEN v2 END) AS sq
  FROM s WHERE sec = 'section1' AND g <> '' GROUP BY g
),
grp AS (       -- 관심그룹_번호 (G14) = 이후기간 관심그룹 판매액 순 한 번만. 같은 이름이면 Key 끝 4자리 병기
  SELECT g, sa, sc, sq,
         CASE WHEN COUNT(*) OVER (PARTITION BY n) > 1 THEN CONCAT(n, ' (', RIGHT(g, 4), ')') ELSE n END AS nm,
         ROW_NUMBER() OVER (ORDER BY COALESCE(sa, 0) DESC, n, g) AS gno
  FROM g0
),
nr AS (        -- 새 집계 리포트 여부 : section15 · 17 이 하나라도 있으면 1 (옛 리포트는 0 — 가공데이터-1 · 3 · 가공데이터-7 판정 이름 모음을 내보내지 않음. 가공데이터-4 · 6 은 비교 행 · 제조사 행이 없어 0행)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM s WHERE sec IN ('section15', 'section17')) THEN 1 ELSE 0 END AS newrep
),
sb AS (        -- 판매량 · 평균단가 기준 (section18 class — '용량(G)' · '용량(ML)' · '낱개', 없으면 낱개) : bq 판매량 앞말 · bu 평균단가 단위 · m 평균단가 배수 · isv 용량 기준 여부
  SELECT CASE WHEN b LIKE '용량(%' THEN LOWER(b) ELSE '낱개' END AS bq,
         CASE WHEN b LIKE '용량(%' THEN CONCAT('100', LOWER(SUBSTRING(b, 4, CHAR_LENGTH(b) - 4)), '당') ELSE '1개당' END AS bu,
         CASE WHEN b LIKE '용량(%' THEN 100 ELSE 1 END AS m,
         CASE WHEN b LIKE '용량(%' THEN 1 ELSE 0 END AS isv,
         h18        -- [3차 검토] section18 행 있음 1 / 없음 0 (낱개 안내 사유를 나눔)
  FROM (SELECT COALESCE(MAX(CASE WHEN sec = 'section18' THEN cl END), '낱개') AS b,
               MAX(CASE WHEN sec = 'section18' THEN 1 ELSE 0 END) AS h18 FROM s) t
),
j0 AS (        -- 순증 비교 : section15(비교군 = 다른 관심그룹 구매 고객) · section17(비교군 = 관심그룹 미구매 고객)
  SELECT g, sec,
         MAX(CASE WHEN cl = '판매액' THEN v1 END) AS a0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS a1, MAX(CASE WHEN cl = '판매액' THEN v3 END) AS ae,
         MAX(CASE WHEN cl = '판매량' THEN v1 END) AS q0, MAX(CASE WHEN cl = '판매량' THEN v2 END) AS q1, MAX(CASE WHEN cl = '판매량' THEN v3 END) AS qe,
         MAX(CASE WHEN cl = '구매 횟수' THEN v1 END) AS o0, MAX(CASE WHEN cl = '구매 횟수' THEN v2 END) AS o1, MAX(CASE WHEN cl = '구매 횟수' THEN v3 END) AS oe,
         MAX(CASE WHEN cl = '고객 수' THEN v1 END) AS nb, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS nall, MAX(CASE WHEN cl = '고객 수' THEN v3 END) AS nc
  FROM s WHERE sec IN ('section15', 'section17') AND g <> '' GROUP BY g, sec
),
j1 AS (        -- section15(다른 관심그룹 구매 고객 비교). 관심그룹이 1개인 리포트만 section17(미구매 고객 비교 — 참고)
  SELECT j.* FROM j0 j
  WHERE j.sec = 'section15' OR (j.sec = 'section17' AND (SELECT COUNT(*) FROM g0) = 1)
),
s16 AS (SELECT g, MAX(v1) AS ta1, MAX(v2) AS net16 FROM s WHERE sec = 'section16' AND cl = '판매액' AND g <> '' GROUP BY g),
j2 AS (        -- 표시 값(소수 1자리)을 1000 배 정수로 : ia 판매액 순증 %p · iq 판매량 순증 %p · ip 평균단가 효과 % (실제 평균단가 ÷ 기대 평균단가 − 1)
  SELECT grp.g, grp.gno, grp.nm, grp.sa, grp.sc, j1.sec, j1.a0, j1.a1, j1.ae, j1.q0, j1.q1, j1.qe, j1.o0, j1.o1, j1.oe,
         COALESCE(j1.nb, 0) AS nb, j1.nall, j1.nc, s16.ta1,
         ROUND(CAST((j1.a1 - j1.ae) * 1000 / NULLIF(j1.a0, 0) AS DECIMAL(30,8)), 0) AS ia,
         ROUND(CAST((j1.q1 - j1.qe) * 1000 / NULLIF(j1.q0, 0) AS DECIMAL(30,8)), 0) AS iq,
         ROUND(CAST(((j1.a1 / NULLIF(j1.q1, 0)) / NULLIF(j1.ae / NULLIF(j1.qe, 0), 0) - 1) * 1000 AS DECIMAL(30,8)), 0) AS ip,
         ROUND(CAST(j1.a1 - j1.ae AS DECIMAL(30,8)), 0) AS net,
         CONCAT(CASE WHEN j1.sec = 'section15' THEN '같은 리포트의 다른 관심그룹 구매 고객 대비'
                     WHEN j1.sec = 'section17' THEN '관심그룹 미구매 고객 대비(참고 — 관심그룹이 1개라 다른 관심그룹 비교 없음)'
                     ELSE '비교 고객 없음' END,
                CASE WHEN bp.flt = 1 THEN ' · 상위그룹 = 속성 필터 대상 합계' ELSE '' END) AS basis
  FROM grp CROSS JOIN bp LEFT JOIN j1 ON j1.g = grp.g LEFT JOIN s16 ON s16.g = grp.g AND j1.sec = 'section15'
  WHERE COALESCE(grp.sa, 0) > 0
),
j3 AS (        -- 유형 판정 (결정 D3)
  SELECT j2.*,
         CASE WHEN j2.sec IS NULL THEN '판단 보류(비교 가능 구매 고객 없음)'
              WHEN j2.nb < bp.min_n THEN '판단 보류(비교 가능 구매 고객 30명 미만)'
              WHEN j2.ia IS NULL OR j2.iq IS NULL OR j2.ip IS NULL THEN '판단 보류(비교 값 없음)'
              WHEN j2.ia > bp.cut AND j2.iq > bp.cut THEN '순증 — 판매량 확대형'
              WHEN j2.ia > bp.cut THEN '순증 — 고가 전환형'
              WHEN j2.ia < -bp.cut AND j2.iq >= -bp.cut AND j2.ip <= -bp.cut THEN '순감 — 저가 대체형'
              WHEN j2.ia < -bp.cut THEN '순감 — 구매 축소형'
              ELSE '잠식 — 중립형' END AS typ
  FROM j2 CROSS JOIN bp
),
j4 AS (        -- 해석 대상 (결정 W2)
  SELECT j3.*,
         CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END AS ok,
         SUM(CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END) OVER () AS nok,
         SUM(CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END) OVER () AS npos,
         ROW_NUMBER() OVER (PARTITION BY CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END ORDER BY sa DESC, gno) AS prk
  FROM j3
),
jd AS (
  SELECT j4.*,
         CASE WHEN ok = 0 THEN 'N'
              WHEN nok <= bp.sel_min OR g = bp.focus_g OR typ LIKE '순감%' OR typ LIKE '잠식%' OR prk <= CEIL(npos * bp.top_share) THEN 'Y'
              ELSE 'N' END AS yn,
         CASE WHEN ok = 0 THEN '판단 보류'
              WHEN nok <= bp.sel_min THEN '판정 가능 10개 이하 — 전부'
              WHEN g = bp.focus_g THEN '체인 초점 상품'
              WHEN typ LIKE '순감%' OR typ LIKE '잠식%' THEN '순감 · 잠식 — 전부'
              WHEN prk <= CEIL(npos * bp.top_share) THEN CONCAT('순증 중 관심그룹 판매액 상위 ', prk, '위')
              ELSE CONCAT('순증 중 관심그룹 판매액 ', prk, '위') END AS why,
         CONCAT(CASE WHEN ia > 0 THEN '+' ELSE '' END, CAST(ia / 10 AS DECIMAL(12,1))) AS t_ia,
         CONCAT(CASE WHEN iq > 0 THEN '+' ELSE '' END, CAST(iq / 10 AS DECIMAL(12,1))) AS t_iq,
         CONCAT(CASE WHEN ip > 0 THEN '+' ELSE '' END, CAST(ip / 10 AS DECIMAL(12,1))) AS t_ip
  FROM j4 CROSS JOIN bp
)
,
d2 AS (        -- 결과 표 dm_sales_decompose_02 (스위칭 출처 — 출처 표에는 완전 전환 쌍도 포함 · section7 과 정의 다름)
  SELECT CAST(m.class AS CHAR) AS cl, CAST(m.target_group AS CHAR) AS g, CAST(m.comp_group AS CHAR) AS cg,
         CAST(m.comp_display_c AS CHAR) AS cc, CAST(m.comp_display_nm AS CHAR) AS cn,
         m.amt_1 AS t_amt, m.amt_2 AS c_amt, m.qnty_1 AS t_q, m.qnty_2 AS c_q,
         m.amt_per_qnty_1 AS t_u, m.amt_per_qnty_2 AS c_u   -- 기준 수량당 원(100g · 100ml 당 또는 낱개 1개당 — section18) · 반올림 정수 (집계 vol01_261207)
  FROM dm_sales_decompose_02 m JOIN bp ON m.report_id = bp.report_id
),
d5 AS (SELECT d2.*, ROW_NUMBER() OVER (PARTITION BY g ORDER BY c_amt DESC, cn, cg) AS rk FROM d2 WHERE cl = 'UPC' AND COALESCE(c_amt, 0) > 0),
d6 AS (SELECT d5.*,   -- 평균단가 차이 = 화면에 보이는 기준 수량당 단가(정수)끼리 (G26). 옛 리포트(nr.newrep = 0)는 기준 수량 단가가 없어 비교하지 않음
              CASE WHEN nr.newrep = 1 THEN ROUND(CAST(CAST(t_u AS DECIMAL(30,8)) * 1000 / NULLIF(c_u, 0) AS DECIMAL(30,8)), 0) - 1000 END AS ipd,
              CASE WHEN nr.newrep = 1 THEN t_u END AS tu, CASE WHEN nr.newrep = 1 THEN c_u END AS cu
       FROM d5 CROSS JOIN bp CROSS JOIN nr WHERE rk <= bp.src_n)
SELECT jd.gno AS `관심그룹_번호`, jd.nm AS `관심그룹`, d6.rk AS `출처 순위`, d6.cn AS `스위칭 출처 상품`,
       CAST(ROUND(CAST(d6.c_amt AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS `출처 이전 판매액(만 원)`, CAST(ROUND(CAST(d6.t_amt AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS `관심그룹 이후 판매액(만 원)`,
       CONCAT(CASE WHEN CAST(ROUND(CAST(d6.t_amt - d6.c_amt AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) > 0 THEN '+' ELSE '' END, CAST(ROUND(CAST(d6.t_amt - d6.c_amt AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1))) AS `판매액 차이(만 원)`,
       COALESCE(FORMAT(d6.cu, 0), '-') AS `출처 평균단가(원)`,
       COALESCE(FORMAT(d6.tu, 0), '-') AS `관심그룹 평균단가(원)`,
       CASE WHEN nr.newrep = 1 THEN sb.bu ELSE '-' END AS `평균단가 기준`,
       CASE WHEN d6.ipd IS NULL THEN '-' ELSE CONCAT(CASE WHEN d6.ipd > 0 THEN '+' ELSE '' END, CAST(d6.ipd / 10 AS DECIMAL(12,1))) END AS `평균단가 차이(%)`,
       CASE WHEN d6.ipd IS NULL THEN '비교 불가'
            WHEN d6.ipd <= -bp.cut THEN '관심그룹이 출처보다 저가'
            WHEN d6.ipd >= bp.cut THEN '관심그룹이 출처보다 고가'
            ELSE '비슷한 평균단가(±3.0% 미만)' END AS `평균단가 비교`,
       jd.yn AS `해석_대상`, CASE WHEN jd.yn = 'Y' THEN jd.gno END AS `해석_순서`
FROM d6 JOIN jd ON jd.g = d6.g CROSS JOIN bp CROSS JOIN nr CROSS JOIN sb
ORDER BY jd.gno, d6.rk;

-- @@ 가공데이터-6. 스위칭 출처 자사 · 타사
WITH
bp AS (
  SELECT 900001 AS report_id,          -- 리포트 번호 (웹서버가 바꿔 넣음)
         COALESCE('이전기간 → 이후기간', '') AS per_txt, -- 분석 기간 글자 (NULL 이면 판정 문장이 통째로 NULL 이 되므로 COALESCE) (웹서버가 '2025-06-01 ~ 2025-08-31 → 2026-06-01 ~ 2026-08-31' 형식으로 바꿔 넣음)
         12   AS p0_m,                 -- 이전기간 개월 수 (웹서버가 바꿔 넣음) — 6 미만이면 '신규' 비중 과대 가능 표시(결정 D7)
         ''   AS focus_g,              -- 신상품 분석 체인 초점 관심그룹 Key (없으면 '')
         0    AS flt,                  -- 속성 필터(제조사 · 브랜드 · 서브브랜드 등, 4개사Only 포함) 있음 1 / 없음 0 — 웹서버가 리포트 세팅으로 판별 (G27)
         30   AS min_n,                -- 판단 보류 : 비교 가능 구매 고객 이 수 미만
         30   AS cut,                  -- 순증 · 순감 · 저가 대체 경계 = 3.0 (%p · %) 를 1000 배 정수로 (표시 소수 1자리 값으로 판정 — G26)
         10   AS sel_min,              -- 해석 대상 : 판정 가능 관심그룹이 이 수 이하이면 전부
         0.25 AS top_share,            --   넘으면 순감 · 잠식 전부 + 순증 중 관심그룹 판매액 상위 이 비율(올림) + 체인 초점
         5    AS src_n                 -- 스위칭 출처 표 : 관심그룹마다 출처 판매액 상위 이 수
         -- 주의 : 판정 이름 · 사유 · 기준 문구('30명' · '3.0' · '10개 이하' · '상위 n위' · '6개월')는 문자열이므로 위 값을 바꾸면 문구도 함께 고침
),
s AS (         -- 결과 표 dm_sales_decompose_01 (문자 칸은 연결 콜레이션으로 — G16)
  SELECT CAST(m.section AS CHAR) AS sec, CAST(m.class AS CHAR) AS cl,
         CAST(COALESCE(m.target_group, '') AS CHAR) AS g, CAST(m.target_display_nm AS CHAR) AS n,
         m.val_1 AS v1, m.val_2 AS v2, m.val_3 AS v3
  FROM dm_sales_decompose_01 m JOIN bp ON m.report_id = bp.report_id
),
g0 AS (        -- 관심그룹 이후기간 실적 (section1)
  SELECT g, MAX(n) AS n,
         MAX(CASE WHEN cl = '판매액' THEN v2 END) AS sa, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS sc,
         MAX(CASE WHEN cl = '판매량' THEN v2 END) AS sq
  FROM s WHERE sec = 'section1' AND g <> '' GROUP BY g
),
grp AS (       -- 관심그룹_번호 (G14) = 이후기간 관심그룹 판매액 순 한 번만. 같은 이름이면 Key 끝 4자리 병기
  SELECT g, sa, sc, sq,
         CASE WHEN COUNT(*) OVER (PARTITION BY n) > 1 THEN CONCAT(n, ' (', RIGHT(g, 4), ')') ELSE n END AS nm,
         ROW_NUMBER() OVER (ORDER BY COALESCE(sa, 0) DESC, n, g) AS gno
  FROM g0
),
nr AS (        -- 새 집계 리포트 여부 : section15 · 17 이 하나라도 있으면 1 (옛 리포트는 0 — 가공데이터-1 · 3 · 가공데이터-7 판정 이름 모음을 내보내지 않음. 가공데이터-4 · 6 은 비교 행 · 제조사 행이 없어 0행)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM s WHERE sec IN ('section15', 'section17')) THEN 1 ELSE 0 END AS newrep
),
sb AS (        -- 판매량 · 평균단가 기준 (section18 class — '용량(G)' · '용량(ML)' · '낱개', 없으면 낱개) : bq 판매량 앞말 · bu 평균단가 단위 · m 평균단가 배수 · isv 용량 기준 여부
  SELECT CASE WHEN b LIKE '용량(%' THEN LOWER(b) ELSE '낱개' END AS bq,
         CASE WHEN b LIKE '용량(%' THEN CONCAT('100', LOWER(SUBSTRING(b, 4, CHAR_LENGTH(b) - 4)), '당') ELSE '1개당' END AS bu,
         CASE WHEN b LIKE '용량(%' THEN 100 ELSE 1 END AS m,
         CASE WHEN b LIKE '용량(%' THEN 1 ELSE 0 END AS isv,
         h18        -- [3차 검토] section18 행 있음 1 / 없음 0 (낱개 안내 사유를 나눔)
  FROM (SELECT COALESCE(MAX(CASE WHEN sec = 'section18' THEN cl END), '낱개') AS b,
               MAX(CASE WHEN sec = 'section18' THEN 1 ELSE 0 END) AS h18 FROM s) t
),
j0 AS (        -- 순증 비교 : section15(비교군 = 다른 관심그룹 구매 고객) · section17(비교군 = 관심그룹 미구매 고객)
  SELECT g, sec,
         MAX(CASE WHEN cl = '판매액' THEN v1 END) AS a0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS a1, MAX(CASE WHEN cl = '판매액' THEN v3 END) AS ae,
         MAX(CASE WHEN cl = '판매량' THEN v1 END) AS q0, MAX(CASE WHEN cl = '판매량' THEN v2 END) AS q1, MAX(CASE WHEN cl = '판매량' THEN v3 END) AS qe,
         MAX(CASE WHEN cl = '구매 횟수' THEN v1 END) AS o0, MAX(CASE WHEN cl = '구매 횟수' THEN v2 END) AS o1, MAX(CASE WHEN cl = '구매 횟수' THEN v3 END) AS oe,
         MAX(CASE WHEN cl = '고객 수' THEN v1 END) AS nb, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS nall, MAX(CASE WHEN cl = '고객 수' THEN v3 END) AS nc
  FROM s WHERE sec IN ('section15', 'section17') AND g <> '' GROUP BY g, sec
),
j1 AS (        -- section15(다른 관심그룹 구매 고객 비교). 관심그룹이 1개인 리포트만 section17(미구매 고객 비교 — 참고)
  SELECT j.* FROM j0 j
  WHERE j.sec = 'section15' OR (j.sec = 'section17' AND (SELECT COUNT(*) FROM g0) = 1)
),
s16 AS (SELECT g, MAX(v1) AS ta1, MAX(v2) AS net16 FROM s WHERE sec = 'section16' AND cl = '판매액' AND g <> '' GROUP BY g),
j2 AS (        -- 표시 값(소수 1자리)을 1000 배 정수로 : ia 판매액 순증 %p · iq 판매량 순증 %p · ip 평균단가 효과 % (실제 평균단가 ÷ 기대 평균단가 − 1)
  SELECT grp.g, grp.gno, grp.nm, grp.sa, grp.sc, j1.sec, j1.a0, j1.a1, j1.ae, j1.q0, j1.q1, j1.qe, j1.o0, j1.o1, j1.oe,
         COALESCE(j1.nb, 0) AS nb, j1.nall, j1.nc, s16.ta1,
         ROUND(CAST((j1.a1 - j1.ae) * 1000 / NULLIF(j1.a0, 0) AS DECIMAL(30,8)), 0) AS ia,
         ROUND(CAST((j1.q1 - j1.qe) * 1000 / NULLIF(j1.q0, 0) AS DECIMAL(30,8)), 0) AS iq,
         ROUND(CAST(((j1.a1 / NULLIF(j1.q1, 0)) / NULLIF(j1.ae / NULLIF(j1.qe, 0), 0) - 1) * 1000 AS DECIMAL(30,8)), 0) AS ip,
         ROUND(CAST(j1.a1 - j1.ae AS DECIMAL(30,8)), 0) AS net,
         CONCAT(CASE WHEN j1.sec = 'section15' THEN '같은 리포트의 다른 관심그룹 구매 고객 대비'
                     WHEN j1.sec = 'section17' THEN '관심그룹 미구매 고객 대비(참고 — 관심그룹이 1개라 다른 관심그룹 비교 없음)'
                     ELSE '비교 고객 없음' END,
                CASE WHEN bp.flt = 1 THEN ' · 상위그룹 = 속성 필터 대상 합계' ELSE '' END) AS basis
  FROM grp CROSS JOIN bp LEFT JOIN j1 ON j1.g = grp.g LEFT JOIN s16 ON s16.g = grp.g AND j1.sec = 'section15'
  WHERE COALESCE(grp.sa, 0) > 0
),
j3 AS (        -- 유형 판정 (결정 D3)
  SELECT j2.*,
         CASE WHEN j2.sec IS NULL THEN '판단 보류(비교 가능 구매 고객 없음)'
              WHEN j2.nb < bp.min_n THEN '판단 보류(비교 가능 구매 고객 30명 미만)'
              WHEN j2.ia IS NULL OR j2.iq IS NULL OR j2.ip IS NULL THEN '판단 보류(비교 값 없음)'
              WHEN j2.ia > bp.cut AND j2.iq > bp.cut THEN '순증 — 판매량 확대형'
              WHEN j2.ia > bp.cut THEN '순증 — 고가 전환형'
              WHEN j2.ia < -bp.cut AND j2.iq >= -bp.cut AND j2.ip <= -bp.cut THEN '순감 — 저가 대체형'
              WHEN j2.ia < -bp.cut THEN '순감 — 구매 축소형'
              ELSE '잠식 — 중립형' END AS typ
  FROM j2 CROSS JOIN bp
),
j4 AS (        -- 해석 대상 (결정 W2)
  SELECT j3.*,
         CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END AS ok,
         SUM(CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END) OVER () AS nok,
         SUM(CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END) OVER () AS npos,
         ROW_NUMBER() OVER (PARTITION BY CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END ORDER BY sa DESC, gno) AS prk
  FROM j3
),
jd AS (
  SELECT j4.*,
         CASE WHEN ok = 0 THEN 'N'
              WHEN nok <= bp.sel_min OR g = bp.focus_g OR typ LIKE '순감%' OR typ LIKE '잠식%' OR prk <= CEIL(npos * bp.top_share) THEN 'Y'
              ELSE 'N' END AS yn,
         CASE WHEN ok = 0 THEN '판단 보류'
              WHEN nok <= bp.sel_min THEN '판정 가능 10개 이하 — 전부'
              WHEN g = bp.focus_g THEN '체인 초점 상품'
              WHEN typ LIKE '순감%' OR typ LIKE '잠식%' THEN '순감 · 잠식 — 전부'
              WHEN prk <= CEIL(npos * bp.top_share) THEN CONCAT('순증 중 관심그룹 판매액 상위 ', prk, '위')
              ELSE CONCAT('순증 중 관심그룹 판매액 ', prk, '위') END AS why,
         CONCAT(CASE WHEN ia > 0 THEN '+' ELSE '' END, CAST(ia / 10 AS DECIMAL(12,1))) AS t_ia,
         CONCAT(CASE WHEN iq > 0 THEN '+' ELSE '' END, CAST(iq / 10 AS DECIMAL(12,1))) AS t_iq,
         CONCAT(CASE WHEN ip > 0 THEN '+' ELSE '' END, CAST(ip / 10 AS DECIMAL(12,1))) AS t_ip
  FROM j4 CROSS JOIN bp
)
,
d2 AS (        -- 결과 표 dm_sales_decompose_02 (스위칭 출처 — 출처 표에는 완전 전환 쌍도 포함 · section7 과 정의 다름)
  SELECT CAST(m.class AS CHAR) AS cl, CAST(m.target_group AS CHAR) AS g, CAST(m.comp_group AS CHAR) AS cg,
         CAST(m.comp_display_c AS CHAR) AS cc, CAST(m.comp_display_nm AS CHAR) AS cn,
         m.amt_1 AS t_amt, m.amt_2 AS c_amt, m.qnty_1 AS t_q, m.qnty_2 AS c_q,
         m.amt_per_qnty_1 AS t_u, m.amt_per_qnty_2 AS c_u   -- 기준 수량당 원(100g · 100ml 당 또는 낱개 1개당 — section18) · 반올림 정수 (집계 vol01_261207)
  FROM dm_sales_decompose_02 m JOIN bp ON m.report_id = bp.report_id
),
m0 AS (SELECT g, cc, cg, SUM(COALESCE(c_amt, 0)) AS amt FROM d2 WHERE cl = '제조사' GROUP BY g, cc, cg),
m1 AS (SELECT g, SUM(CASE WHEN cc = '자사' THEN amt ELSE 0 END) AS own, SUM(CASE WHEN cc = '타사' THEN amt ELSE 0 END) AS oth,
              SUM(CASE WHEN cc = '미상' THEN amt ELSE 0 END) AS unk,   -- 관심그룹 제조사 정보 없음(원천 제조사 빈 값 · '기타') — 자사 · 타사 판단 보류
              MAX(CASE WHEN cc = '자사' THEN cg END) AS own_nm FROM m0 GROUP BY g),
m2 AS (SELECT g, cg, ROW_NUMBER() OVER (PARTITION BY g ORDER BY amt DESC, cg) AS rk FROM m0 WHERE cc = '타사' AND amt > 0),
m3 AS (SELECT m1.*, ROUND(CAST(own * 1000 / NULLIF(own + oth, 0) AS DECIMAL(30,8)), 0) AS io FROM m1 WHERE own + oth + unk > 0)
SELECT jd.gno AS `관심그룹_번호`, jd.nm AS `관심그룹`,
       CASE WHEN m3.unk > 0 THEN '관심그룹 제조사 정보 없음' ELSE COALESCE(m3.own_nm, '-') END AS `자사(관심그룹 제조사)`,
       CASE WHEN m3.unk > 0 THEN '-' ELSE CAST(CAST(ROUND(CAST(m3.own AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS CHAR) END AS `자사 상품 출처 판매액(만 원)`,
       CASE WHEN m3.unk > 0 THEN '-' ELSE CAST(CAST(ROUND(CAST(m3.oth AS DECIMAL(30,4)) / 10000, 1) AS DECIMAL(20,1)) AS CHAR) END AS `타사 상품 출처 판매액(만 원)`,
       CASE WHEN m3.unk > 0 OR m3.io IS NULL THEN '-' ELSE CAST(CAST(m3.io / 10 AS DECIMAL(12,1)) AS CHAR) END AS `자사 비중(%)`,
       CASE WHEN m3.unk > 0 THEN '-' ELSE COALESCE(m2.cg, '-') END AS `가장 큰 타사 출처 제조사`,
       CASE WHEN m3.unk > 0 THEN '판단 보류(관심그룹 제조사 정보 없음 — 자사 · 타사 구분 불가)'
            ELSE CONCAT(CASE WHEN m3.io >= 500 THEN '자사 상품에서 주로 옮겨 옴(자기잠식 성격)' ELSE '타사 상품에서 주로 옮겨 옴(경쟁 획득 성격)' END,
                        CASE WHEN bp.flt = 1 THEN ' — 속성 필터 대상 안 출처 기준' ELSE '' END) END AS `출처 판정`,
       jd.yn AS `해석_대상`, CASE WHEN jd.yn = 'Y' THEN jd.gno END AS `해석_순서`
FROM m3 JOIN jd ON jd.g = m3.g LEFT JOIN m2 ON m2.g = m3.g AND m2.rk = 1 CROSS JOIN bp
ORDER BY jd.gno;

-- @@ 가공데이터-7. 그 밖의 관심그룹 이름 모음 · 안내 문장
WITH
bp AS (
  SELECT 900001 AS report_id,          -- 리포트 번호 (웹서버가 바꿔 넣음)
         COALESCE('이전기간 → 이후기간', '') AS per_txt, -- 분석 기간 글자 (NULL 이면 판정 문장이 통째로 NULL 이 되므로 COALESCE) (웹서버가 '2025-06-01 ~ 2025-08-31 → 2026-06-01 ~ 2026-08-31' 형식으로 바꿔 넣음)
         12   AS p0_m,                 -- 이전기간 개월 수 (웹서버가 바꿔 넣음) — 6 미만이면 '신규' 비중 과대 가능 표시(결정 D7)
         ''   AS focus_g,              -- 신상품 분석 체인 초점 관심그룹 Key (없으면 '')
         0    AS flt,                  -- 속성 필터(제조사 · 브랜드 · 서브브랜드 등, 4개사Only 포함) 있음 1 / 없음 0 — 웹서버가 리포트 세팅으로 판별 (G27)
         30   AS min_n,                -- 판단 보류 : 비교 가능 구매 고객 이 수 미만
         30   AS cut,                  -- 순증 · 순감 · 저가 대체 경계 = 3.0 (%p · %) 를 1000 배 정수로 (표시 소수 1자리 값으로 판정 — G26)
         10   AS sel_min,              -- 해석 대상 : 판정 가능 관심그룹이 이 수 이하이면 전부
         0.25 AS top_share,            --   넘으면 순감 · 잠식 전부 + 순증 중 관심그룹 판매액 상위 이 비율(올림) + 체인 초점
         5    AS src_n                 -- 스위칭 출처 표 : 관심그룹마다 출처 판매액 상위 이 수
         -- 주의 : 판정 이름 · 사유 · 기준 문구('30명' · '3.0' · '10개 이하' · '상위 n위' · '6개월')는 문자열이므로 위 값을 바꾸면 문구도 함께 고침
),
s AS (         -- 결과 표 dm_sales_decompose_01 (문자 칸은 연결 콜레이션으로 — G16)
  SELECT CAST(m.section AS CHAR) AS sec, CAST(m.class AS CHAR) AS cl,
         CAST(COALESCE(m.target_group, '') AS CHAR) AS g, CAST(m.target_display_nm AS CHAR) AS n,
         m.val_1 AS v1, m.val_2 AS v2, m.val_3 AS v3
  FROM dm_sales_decompose_01 m JOIN bp ON m.report_id = bp.report_id
),
g0 AS (        -- 관심그룹 이후기간 실적 (section1)
  SELECT g, MAX(n) AS n,
         MAX(CASE WHEN cl = '판매액' THEN v2 END) AS sa, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS sc,
         MAX(CASE WHEN cl = '판매량' THEN v2 END) AS sq
  FROM s WHERE sec = 'section1' AND g <> '' GROUP BY g
),
grp AS (       -- 관심그룹_번호 (G14) = 이후기간 관심그룹 판매액 순 한 번만. 같은 이름이면 Key 끝 4자리 병기
  SELECT g, sa, sc, sq,
         CASE WHEN COUNT(*) OVER (PARTITION BY n) > 1 THEN CONCAT(n, ' (', RIGHT(g, 4), ')') ELSE n END AS nm,
         ROW_NUMBER() OVER (ORDER BY COALESCE(sa, 0) DESC, n, g) AS gno
  FROM g0
),
nr AS (        -- 새 집계 리포트 여부 : section15 · 17 이 하나라도 있으면 1 (옛 리포트는 0 — 가공데이터-1 · 3 · 가공데이터-7 판정 이름 모음을 내보내지 않음. 가공데이터-4 · 6 은 비교 행 · 제조사 행이 없어 0행)
  SELECT CASE WHEN EXISTS (SELECT 1 FROM s WHERE sec IN ('section15', 'section17')) THEN 1 ELSE 0 END AS newrep
),
sb AS (        -- 판매량 · 평균단가 기준 (section18 class — '용량(G)' · '용량(ML)' · '낱개', 없으면 낱개) : bq 판매량 앞말 · bu 평균단가 단위 · m 평균단가 배수 · isv 용량 기준 여부
  SELECT CASE WHEN b LIKE '용량(%' THEN LOWER(b) ELSE '낱개' END AS bq,
         CASE WHEN b LIKE '용량(%' THEN CONCAT('100', LOWER(SUBSTRING(b, 4, CHAR_LENGTH(b) - 4)), '당') ELSE '1개당' END AS bu,
         CASE WHEN b LIKE '용량(%' THEN 100 ELSE 1 END AS m,
         CASE WHEN b LIKE '용량(%' THEN 1 ELSE 0 END AS isv,
         h18        -- [3차 검토] section18 행 있음 1 / 없음 0 (낱개 안내 사유를 나눔)
  FROM (SELECT COALESCE(MAX(CASE WHEN sec = 'section18' THEN cl END), '낱개') AS b,
               MAX(CASE WHEN sec = 'section18' THEN 1 ELSE 0 END) AS h18 FROM s) t
),
j0 AS (        -- 순증 비교 : section15(비교군 = 다른 관심그룹 구매 고객) · section17(비교군 = 관심그룹 미구매 고객)
  SELECT g, sec,
         MAX(CASE WHEN cl = '판매액' THEN v1 END) AS a0, MAX(CASE WHEN cl = '판매액' THEN v2 END) AS a1, MAX(CASE WHEN cl = '판매액' THEN v3 END) AS ae,
         MAX(CASE WHEN cl = '판매량' THEN v1 END) AS q0, MAX(CASE WHEN cl = '판매량' THEN v2 END) AS q1, MAX(CASE WHEN cl = '판매량' THEN v3 END) AS qe,
         MAX(CASE WHEN cl = '구매 횟수' THEN v1 END) AS o0, MAX(CASE WHEN cl = '구매 횟수' THEN v2 END) AS o1, MAX(CASE WHEN cl = '구매 횟수' THEN v3 END) AS oe,
         MAX(CASE WHEN cl = '고객 수' THEN v1 END) AS nb, MAX(CASE WHEN cl = '고객 수' THEN v2 END) AS nall, MAX(CASE WHEN cl = '고객 수' THEN v3 END) AS nc
  FROM s WHERE sec IN ('section15', 'section17') AND g <> '' GROUP BY g, sec
),
j1 AS (        -- section15(다른 관심그룹 구매 고객 비교). 관심그룹이 1개인 리포트만 section17(미구매 고객 비교 — 참고)
  SELECT j.* FROM j0 j
  WHERE j.sec = 'section15' OR (j.sec = 'section17' AND (SELECT COUNT(*) FROM g0) = 1)
),
s16 AS (SELECT g, MAX(v1) AS ta1, MAX(v2) AS net16 FROM s WHERE sec = 'section16' AND cl = '판매액' AND g <> '' GROUP BY g),
j2 AS (        -- 표시 값(소수 1자리)을 1000 배 정수로 : ia 판매액 순증 %p · iq 판매량 순증 %p · ip 평균단가 효과 % (실제 평균단가 ÷ 기대 평균단가 − 1)
  SELECT grp.g, grp.gno, grp.nm, grp.sa, grp.sc, j1.sec, j1.a0, j1.a1, j1.ae, j1.q0, j1.q1, j1.qe, j1.o0, j1.o1, j1.oe,
         COALESCE(j1.nb, 0) AS nb, j1.nall, j1.nc, s16.ta1,
         ROUND(CAST((j1.a1 - j1.ae) * 1000 / NULLIF(j1.a0, 0) AS DECIMAL(30,8)), 0) AS ia,
         ROUND(CAST((j1.q1 - j1.qe) * 1000 / NULLIF(j1.q0, 0) AS DECIMAL(30,8)), 0) AS iq,
         ROUND(CAST(((j1.a1 / NULLIF(j1.q1, 0)) / NULLIF(j1.ae / NULLIF(j1.qe, 0), 0) - 1) * 1000 AS DECIMAL(30,8)), 0) AS ip,
         ROUND(CAST(j1.a1 - j1.ae AS DECIMAL(30,8)), 0) AS net,
         CONCAT(CASE WHEN j1.sec = 'section15' THEN '같은 리포트의 다른 관심그룹 구매 고객 대비'
                     WHEN j1.sec = 'section17' THEN '관심그룹 미구매 고객 대비(참고 — 관심그룹이 1개라 다른 관심그룹 비교 없음)'
                     ELSE '비교 고객 없음' END,
                CASE WHEN bp.flt = 1 THEN ' · 상위그룹 = 속성 필터 대상 합계' ELSE '' END) AS basis
  FROM grp CROSS JOIN bp LEFT JOIN j1 ON j1.g = grp.g LEFT JOIN s16 ON s16.g = grp.g AND j1.sec = 'section15'
  WHERE COALESCE(grp.sa, 0) > 0
),
j3 AS (        -- 유형 판정 (결정 D3)
  SELECT j2.*,
         CASE WHEN j2.sec IS NULL THEN '판단 보류(비교 가능 구매 고객 없음)'
              WHEN j2.nb < bp.min_n THEN '판단 보류(비교 가능 구매 고객 30명 미만)'
              WHEN j2.ia IS NULL OR j2.iq IS NULL OR j2.ip IS NULL THEN '판단 보류(비교 값 없음)'
              WHEN j2.ia > bp.cut AND j2.iq > bp.cut THEN '순증 — 판매량 확대형'
              WHEN j2.ia > bp.cut THEN '순증 — 고가 전환형'
              WHEN j2.ia < -bp.cut AND j2.iq >= -bp.cut AND j2.ip <= -bp.cut THEN '순감 — 저가 대체형'
              WHEN j2.ia < -bp.cut THEN '순감 — 구매 축소형'
              ELSE '잠식 — 중립형' END AS typ
  FROM j2 CROSS JOIN bp
),
j4 AS (        -- 해석 대상 (결정 W2)
  SELECT j3.*,
         CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END AS ok,
         SUM(CASE WHEN typ LIKE '판단 보류%' THEN 0 ELSE 1 END) OVER () AS nok,
         SUM(CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END) OVER () AS npos,
         ROW_NUMBER() OVER (PARTITION BY CASE WHEN typ LIKE '순증%' THEN 1 ELSE 0 END ORDER BY sa DESC, gno) AS prk
  FROM j3
),
jd AS (
  SELECT j4.*,
         CASE WHEN ok = 0 THEN 'N'
              WHEN nok <= bp.sel_min OR g = bp.focus_g OR typ LIKE '순감%' OR typ LIKE '잠식%' OR prk <= CEIL(npos * bp.top_share) THEN 'Y'
              ELSE 'N' END AS yn,
         CASE WHEN ok = 0 THEN '판단 보류'
              WHEN nok <= bp.sel_min THEN '판정 가능 10개 이하 — 전부'
              WHEN g = bp.focus_g THEN '체인 초점 상품'
              WHEN typ LIKE '순감%' OR typ LIKE '잠식%' THEN '순감 · 잠식 — 전부'
              WHEN prk <= CEIL(npos * bp.top_share) THEN CONCAT('순증 중 관심그룹 판매액 상위 ', prk, '위')
              ELSE CONCAT('순증 중 관심그룹 판매액 ', prk, '위') END AS why,
         CONCAT(CASE WHEN ia > 0 THEN '+' ELSE '' END, CAST(ia / 10 AS DECIMAL(12,1))) AS t_ia,
         CONCAT(CASE WHEN iq > 0 THEN '+' ELSE '' END, CAST(iq / 10 AS DECIMAL(12,1))) AS t_iq,
         CONCAT(CASE WHEN ip > 0 THEN '+' ELSE '' END, CAST(ip / 10 AS DECIMAL(12,1))) AS t_ip
  FROM j4 CROSS JOIN bp
)
,
nm1 AS (SELECT CONCAT('상위그룹 순증 판정(', basis, ', ', per_txt, ') — ', typ) AS k, typ, gno, nm
        FROM jd CROSS JOIN bp CROSS JOIN nr WHERE yn = 'N' AND nr.newrep = 1),
nm2 AS (SELECT k, MIN(gno) AS o, COUNT(*) AS c,
               GROUP_CONCAT(nm ORDER BY gno SEPARATOR ', ') AS names FROM nm1 GROUP BY k)
SELECT /*+ SET_VAR(group_concat_max_len=1000000) */ '1' AS `Step`, k AS `구분`, c AS `관심그룹 수`, names AS `이름`, o AS `정렬`
FROM nm2
UNION ALL
SELECT '2', '상위그룹 범위 안내 — 속성 필터', NULL,
       '속성 필터(제조사 · 브랜드 등)가 있어 상위그룹 = 필터 대상 합계 — 상위그룹 판매액 · 상위그룹 순증 · 스위칭 출처 · 자사 · 타사가 모두 필터 대상 안 값이며 카테고리 전체 값이 아님', -1
FROM bp WHERE flt = 1
UNION ALL
SELECT '2', '참고 칸 안내 — 구매 고객의 상위그룹 판매액 증감', NULL,
       '이후기간 관심그룹 구매 고객만 본 값이라 거의 늘 증가로 보임 — 상위그룹 순증 판단은 상위그룹 순증 판정(판정 카드의 비교 기준 대비)으로 함', 0
FROM bp
UNION ALL
SELECT '3', '상위그룹 범위 안내 — 속성 필터', NULL,
       '속성 필터 리포트 — 상위그룹 신규 · 추가 · 유지 구매 · 스위칭은 필터 대상(상위그룹) 안 구매 기준', -1
FROM bp WHERE flt = 1
UNION ALL
SELECT '4', '상위그룹 범위 안내 — 속성 필터', NULL,
       '속성 필터 리포트 — 이전 · 이후 실제 · 이후 기대는 필터 대상(상위그룹) 안 판매액 · 판매량 기준', -1
FROM bp WHERE flt = 1
UNION ALL
SELECT '5', '상위그룹 범위 안내 — 속성 필터', NULL,
       '속성 필터 리포트 — 스위칭 출처는 필터 대상 안 단품만', -1
FROM bp WHERE flt = 1
UNION ALL
SELECT '4', CONCAT('판매량 · 평균단가 기준 안내 — ', sb.bq), NULL,
       CASE WHEN sb.isv = 1 THEN CONCAT('판매량 · 평균단가는 ', sb.bq, ' 기준(평균단가 ', sb.bu, ') — 묶음 · 낱개 · 큰 용량 · 작은 용량 사이 이동이 판매량 · 평균단가 변화로 잘못 잡히지 않게 함, 용량을 모르거나 기준 단위가 아닌 상품(예 ml 기준 상위그룹의 g 상품)은 낱개 수 × 상위그룹 낱개 평균 용량으로 셈')
            WHEN sb.h18 = 0 THEN '판매량 · 평균단가는 낱개(입수 환산 — 4입 1개 = 4개) 기준 — 용량 기준 집계 전 리포트(기준 행 section18 없음)라 낱개로 셈, 용량(g · ml) 차이는 반영하지 않음'
            ELSE '판매량 · 평균단가는 낱개(입수 환산 — 4입 1개 = 4개) 기준 — 상위그룹 판매액 중 같은 단위 용량 정보가 있는 비중이 95% 미만이라 용량 대신 낱개로 셈, 용량(g · ml) 차이는 반영하지 않음' END, 0
FROM nr CROSS JOIN sb WHERE nr.newrep = 1
UNION ALL
SELECT '5', CASE WHEN nr.newrep = 1 THEN CONCAT('평균단가 기준 안내 — ', sb.bu) ELSE '평균단가 기준 안내 — 옛 리포트' END, NULL,
       CASE WHEN nr.newrep = 1 AND sb.isv = 1 THEN CONCAT('평균단가는 ', sb.bu, ' — 묶음 · 낱개 · 용량이 다른 상품을 같은 기준으로 비교')
            WHEN nr.newrep = 1 THEN '평균단가는 낱개(입수 환산) 1개당 — 묶음 상품과 낱개 상품을 같은 기준으로 비교, 용량(g · ml) 차이는 반영하지 않음'
            ELSE '옛 집계 리포트라 기준 수량 평균단가가 없어 평균단가를 비교하지 않음 — 리포트를 다시 만들면 나옴' END, 0
FROM nr CROSS JOIN sb
UNION ALL
SELECT '3', '고객 구성 안내 — 이전기간 6개월 미만', NULL,
       CONCAT('이전기간 ', p0_m, '개월이라 이전에 사지 않은 고객이 많이 잡혀 매장 신규 · 상위그룹 신규 비중이 크게 나올 수 있음 — 신규 판단은 보류함'), 0
FROM bp WHERE p0_m < 6
ORDER BY 1, 5, 2;
