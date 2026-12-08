import os, sys, json, time
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(os.path.dirname(__file__)))))
from include.log import write_log, blog
from include.query_stmt import QueryStmt
from include.migration import redshift_to_mysql
from channel.mysql.mysql_connect import updateReportStatus, updateReportProgress
from channel.redshift.redshift_connect import redshift_isExistTable, redshift_set_data
from include.convert_json_setting import convert_json_setting
from include.cls_make_query import cls_make_query_v2
from include.config_json import json_info
from config import ConfigDB
from dateutil.relativedelta import relativedelta
import pandas as pd
from include.make_query import MkMyData
from include.make_query import MkMyQuery_from_DF as mk_query

from include.settings_to_redshift import transform_json, save_csv_gzip, upload_to_s3, execute_redshift_copy





'''
신상품 성과분해  [vol01 261207 — section13 ~ 17 · section10 제조사 · 제조사 칸 통과 · 단가와 순증 판매량은 기준 수량(용량 또는 낱개 — section18)]
--------------
단계
----
    1. 데이터 추출
    2. 고객 스위칭 확인 : process2_switching
    3. 고객 상세 구분 : process6_cst_grp
        * 상위그룹 신규, 매장 신규, 관심상품 신규 구매, 관심상품으로 스위칭
    4. 신상품 성과 분해 초기 화면 : process3_SALES_DECOMPOSE_01
        * 정의
            - 관심 상품 구매 (section = section1) : 관심그룹 구매 고객 매출
            - 관심상품 구매 고객, 상위그룹 구매 (section2) : 관심그룹을 구매한 고객 중 상위그룹에 대한 매출
            - 상위그룹 전체 구매 (section3) : 상위그룹 매출
            - 상위그룹 신규 (section4) : 관심그룹 구매 고객 중 이전기간 동안 관심그룹이 속한 상위그룹을 구매하지 않은 고객의 매출
            - 매장 신규 (section5) : 관심그룹 구매 고객 중 이전기간 동안 해당 채널에서 구매이력이 없는 고객의 매출
            - 관심상품으로 스위칭 (section7) : 이전기간 동안 관심그룹이 속한 상위그룹을 구매한 이력이 있으며 관심그룹으로 스위칭된 고객의 매출
              [vol01 261207] 스위칭 판정(process2 GAIN_CROSS)은 관심그룹 · 출처 상품의 기간별 판매액(지출) 비교 — 판매 단위 수량 비교는 4입 1개와 5입 1개를 같은 양으로 봄
            - [vol01 261207] section10 단가(amt_per_qnty_1 · 2)와 section15 ~ 17 판매량은 '기준 수량'(std_qty) — 화면 '판매량' 지표(section1 ~ 14)는 판매 단위 그대로
              기준 수량 = 용량 기준(상위그룹 판매액의 95% 이상이 같은 단위(G · ML) 용량을 가지면) : 판매 단위 × 입수 × 낱개 용량(volume)
                          — 단가는 100G(ML)당, 용량 없는 행은 낱개 수 × 상위그룹 낱개 평균 용량
                        / 그 밖에는 낱개 기준 : 판매 단위 × 입수(4입 1개 = 4개) — 단가는 1개당
              어느 기준인지는 section18 한 행(class = '용량(G)' · '용량(ML)' · '낱개', val_1 = 단가 단위 수 100 · 1, val_3 = 기준 단위 용량이 있는 판매액 비중)
            - 관심상품 신규 구매 (section6) : 이전기간 동안 관심그룹이 속한 상위그룹을 구매한 이력이 있으나 관심그룹으로 스위칭되지 않은 고객의 매출
            - 상위그룹 신규 고객 - 관심상품 구매 (section8) : 이전기간 동안 상위그룹을 구매한 이력이 없는 고객의 매출
            - 상위그룹 기존 고객 - 관심상품 구매 (section9) : 이전기간 동안 상위그룹을 구매한 이력이 있는 고객의 매출
특이사항
-------
    1. 매장 신규 (관심상품 구매 고객 중 이전기간 동안 어떠한 카테고리도 구매하지 않은 고객)를 파악하기 위하여 구매 고객의 채널 내 모든 구매 이력을 확인 함
'''
def decodeJSONData(json_data):
    try:
        decoded_data = json.loads(json_data)
        return decoded_data
    except json.JSONDecodeError as e:
        # JSON 디코딩 오류 발생 시 예외 처리
        blog.error(f"Failed to decode JSON data. -- {e}")
        return None

def process1_tmp_load_data(cls_query, query_conditions):
    '''
    setting에 맞게 데이터 추출
    '''
    str_dm_schema, str_table = 'temp', f'tmp_sales_decompose_dt_{cls_query.report_id}'
    blog.info(f'임시테이블 {str_table} 생성')
    prefix_query = f'create table {str_dm_schema}.{str_table} as'

    # 리포트 세팅에서 설정되지 않은 스위칭 그룹 이름/코드 노출을 위한 컬럼 지정 ////////////////////////////////// 20250414 수정
    if cls_query.col_target_group == 'pk' :     
        # 유통사-단품(PK)일 경우 : 온/오프라인 노출코드는 컬럼이 달라 case문 사용
        col_target_display_c = """case when cco_pd_sell_c_v is null or cco_pd_sell_c_v = '' 
                then cco_pd_c
                else cco_pd_sell_c_v
                end """
        col_target_display_nm = cls_query.col_target_display_nm

    else :  
        # 기타 : cls_query에 있는 값 사용
        col_target_display_c = cls_query.col_target_display_c 
        col_target_display_nm = cls_query.col_target_display_nm


    # create table
    q = f'''
with dt_b0 as (
select real_buy_am, buy_ct, cno, rct_seq, pc, m_vol, m_unit, nm_core
    , buy_ct * pc as pc_qty   -- [vol01 261207] 낱개 환산 수량(판매 단위 × 입수) — 단가 · 순증 판매량에만 씀, 화면 '판매량' 지표는 buy_ct 그대로

    , comp.comp_group
    , comp.comp_display_c
    , comp.comp_display_nm
    , case when flag_target_group = 1 then target.target_group else target_key end as target_group  
    , case when flag_target_group = 1 then target.target_display_c else _target_display_c end as target_display_c
    , case when flag_target_group = 1 then target.target_display_nm else _target_display_nm end as target_display_nm

    , flag_target_group, period_group, cco_pd_mnft_bra_nm1
    , cco_pd_mnft_enpnm      -- [vol01 261206] 제조사 (출처 자사 · 타사, section10 '제조사')
from (
    select real_buy_am, buy_ct, cno, rct_seq
        , case   -- [vol01 261207] 입수 : 상품명 'N입' → 상품명 끝 '*N'(예 '110G*6') → 입수 칸(piece) → 1, 1 ~ 100 만 씀
                 --   (상품 마스터 입수 칸이 1 로 잘못 든 묶음 상품이 있음 — 원천 확인 : 편의점 '얼큰한너구리5입' · 마트 '왕뚜껑 4+2 기획 110G*6' 등)
            when regexp_substr(nm1, '[0-9]+입') <> '' and cast(nullif(replace(regexp_substr(nm1, '[0-9]+입'), '입', ''), '') as bigint) between 1 and 100
                then cast(nullif(replace(regexp_substr(nm1, '[0-9]+입'), '입', ''), '') as bigint)
            when regexp_substr(nm1, '[*][0-9]+[ ]*$') <> '' and cast(nullif(replace(trim(regexp_substr(nm1, '[*][0-9]+[ ]*$')), '*', ''), '') as bigint) between 1 and 100
                then cast(nullif(replace(trim(regexp_substr(nm1, '[*][0-9]+[ ]*$')), '*', ''), '') as bigint)
            when nullif(trim(cast(piece as varchar)), '') is not null and cast(cast(piece as varchar) as decimal(20, 6)) between 1 and 100
                then cast(cast(cast(piece as varchar) as decimal(20, 6)) as bigint)
            else 1
          end as pc
        , case   -- [vol01 261207] 상품 마스터 낱개 용량(volume — 0 · 888 · 999 · 빈 값은 없음, 용량 포트폴리오 · CDH 와 같은 규칙). 총용량(tot_volume)은 입수 칸 오류가 있어 쓰지 않음
            when nullif(trim(cast(volume as varchar)), '') is not null and upper(trim(cast(unit as varchar))) in ('G', 'ML', 'L', 'KG', 'CC')   -- [vol01 261207 3차 검토] 용량 단위만(EA 등은 상품명으로), CC = ML
                 and cast(cast(volume as varchar) as decimal(20, 6)) > 0 and cast(cast(volume as varchar) as decimal(20, 6)) not in (888, 999)
                then cast(cast(volume as varchar) as decimal(20, 6))
          end as m_vol
        , case when upper(trim(cast(unit as varchar))) = 'CC' then 'ML' else upper(trim(cast(unit as varchar))) end as m_unit
        , regexp_substr(regexp_substr(replace(upper(nm1), ',', ''), '(^|^ |[^0-9. ]|[^0-9.] )[0-9]+([.][0-9]+)? *(ML|L|KG|G)([^A-Z]|$)'), '[0-9]+([.][0-9]+)? *(ML|KG|L|G)') as nm_core
              -- [vol01 261207] 마스터 용량이 없으면 상품명 첫 용량 표기(예 '1.5L' · '500ML' · '120G') — 숫자 바로 앞이 숫자 · 점이거나 '숫자 + 빈칸'이면 쓰지 않음('1 5L' 같은 오기 방지)
        , {cls_query.col_comp_group} as comp_key
        , {cls_query.col_target_group} as target_key
        , case when {cls_query.col_target_group} in ({cls_query.str_q_target_list}) then 1 else 0 end as flag_target_group
        , {query_conditions['period_case']} AS period_group
        , cco_pd_mnft_bra_nm1
        , cco_pd_mnft_enpnm      -- [vol01 261206]
        
        -- 스위칭 그룹 이름/코드 노출을 위해 _target_display_nm, _target_display_c 조회
        , {col_target_display_c} as _target_display_c
        , {col_target_display_nm} as _target_display_nm


    from {cls_query.dynamic_data}

    WHERE 1=1 
        -- 1. 기간
        {query_conditions['period_condition']}

        -- 2. channel
        {query_conditions['channel_where']}

        -- 3. 비교 그룹
        {query_conditions['comp_where']} 
        

        -- 4. 관심 그룹
        -- 필터링 X

        -- 5. 기타 필터
        {query_conditions['filter_where']}      

        -- 6. 기존점/전점
        {query_conditions['all_store_sentence']}
    
    ) dd  
    LEFT JOIN (
        SELECT value
            , target_group 
            , target_display_c 
            , target_display_nm 
        FROM temp.temp_conditions_{cls_query.report_id}
        WHERE role = 'target'
    ) target 
    ON dd.target_key = target.value

    LEFT JOIN (
        SELECT value
            , target_group as comp_group
            , target_display_c as comp_display_c
            , target_display_nm as comp_display_nm
        FROM temp.temp_conditions_{cls_query.report_id}
        WHERE role = 'compare'
    ) comp
    ON dd.comp_key = comp.value
)
    , dt_b1 as (   -- [vol01 261207] 낱개 용량 · 단위 : 마스터 → 상품명, L · KG 는 1000 배 해 ML · G 로
        select *
            , case
                when m_vol is not null and m_unit in ('L', 'KG') then m_vol * 1000
                when m_vol is not null then m_vol
                when cast(nullif(regexp_substr(nm_core, '[0-9]+([.][0-9]+)?'), '') as decimal(20, 6)) > 0 and regexp_substr(nm_core, '(ML|KG|L|G)$') in ('L', 'KG') then cast(regexp_substr(nm_core, '[0-9]+([.][0-9]+)?') as decimal(20, 6)) * 1000
                when cast(nullif(regexp_substr(nm_core, '[0-9]+([.][0-9]+)?'), '') as decimal(20, 6)) > 0 then cast(regexp_substr(nm_core, '[0-9]+([.][0-9]+)?') as decimal(20, 6))
              end as vol
            , case
                when m_vol is not null and m_unit = 'L' then 'ML'
                when m_vol is not null and m_unit = 'KG' then 'G'
                when m_vol is not null then m_unit
                when cast(nullif(regexp_substr(nm_core, '[0-9]+([.][0-9]+)?'), '') as decimal(20, 6)) > 0 and regexp_substr(nm_core, '(ML|KG|L|G)$') in ('L', 'ML') then 'ML'
                when cast(nullif(regexp_substr(nm_core, '[0-9]+([.][0-9]+)?'), '') as decimal(20, 6)) > 0 then 'G'   -- [vol01 261207 3차 검토] 용량 0 이면 단위도 비움
              end as vol_unit
        from dt_b0
    )
    , dt_b as (
        select *
            , case when vol > 0 then pc_qty * vol end as vol_qty   -- 용량 수량 = 낱개 수 × 낱개 용량
        from dt_b1
    )
    , dt_u as (   -- [vol01 261207] 기준 단위 = 용량이 있는 판매액이 가장 큰 단위
        select vol_unit from (
            select vol_unit, row_number() over (order by sum(real_buy_am::bigint) desc, vol_unit) as rn
            from dt_b where vol_unit is not null group by vol_unit
        ) t where rn = 1
    )
    , dt_st as (   -- [vol01 261207] 기준 단위 용량 비중(판매액) · 낱개 평균 용량
        select max(u.vol_unit) as std_unit
            , sum(case when b.vol_unit = u.vol_unit then b.real_buy_am::bigint else 0 end)::float8 / nullif(sum(b.real_buy_am::bigint), 0)::float8 as std_cov
            , sum(case when b.vol_unit = u.vol_unit then b.vol_qty end) / nullif(sum(case when b.vol_unit = u.vol_unit then b.pc_qty end), 0) as avg_vol
        from dt_b b
        left join dt_u u on 1 = 1
    )
select b.*
    , cast(case   -- [vol01 261207] 기준 수량 : 기준 단위 용량 비중 95% 이상이면 용량, 아니면 낱개
        when st.std_cov >= 0.95 and b.vol_unit = st.std_unit then b.vol_qty
        when st.std_cov >= 0.95 then b.pc_qty * st.avg_vol
        else b.pc_qty
      end as decimal(28, 6)) as std_qty
    , case when st.std_cov >= 0.95 then 100 else 1 end as std_mult   -- 단가 단위 수 (100G(ML)당 · 1개당)
    , case when st.std_cov >= 0.95 then '용량(' || st.std_unit || ')' else '낱개' end as std_basis
    , st.std_cov
from dt_b b
cross join dt_st st
;
'''
    # 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    # blog.info(result_query)
    # sys.exit()
    redshift_set_data(result_query)

def process2_switching(cls_query):
    '''
    스위칭 고객 선별
    ---------------
    신상품 구매 고객 중 신상품으로의 스위칭
    '''
    str_dm_schema, str_table = 'temp', f'tmp_sales_decompose_dt_sw_cst_{cls_query.report_id}'
    blog.info(f'임시테이블 {str_table} 생성')
    prefix_query = f'create table {str_dm_schema}.{str_table} as'
    
    # 집계
    q = f'''
with
    dt_npd_cst as( -- 신상품 구매 고객
        select distinct cno
            , comp_group, comp_display_c, comp_display_nm
            , target_group, target_display_c, target_display_nm
            , period_group, flag_target_group
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        where flag_target_group = 1
    )
    -- 신상품을 구매한 고객의 이전/이후 판매
    , dt_retention as (
        select *
        from (
            select 
                  cno
                , sum(case when period_group = 'p0' then real_buy_am::bigint end) as cate_amt_1
                , sum(case when period_group = 'p1' then real_buy_am::bigint end) as cate_amt_2
            from temp.tmp_sales_decompose_dt_{cls_query.report_id}
            where 1=1
            and cno in (select distinct cno from temp.tmp_sales_decompose_dt_{cls_query.report_id} where flag_target_group = 1)
            group by cno
        ) t1
        where cate_amt_1 > 0 and cate_amt_2 > 0
    )
    , dt_sw_cst_1 as (
        select
              t1.cno
            , t1.target_group, t1.target_display_c, t1.target_display_nm, t1.cco_pd_mnft_bra_nm1, t1.flag_target_group
            , sum(case when t1.period_group = 'p0' then t1.real_buy_am::bigint else 0 end) as amt_1
            , sum(case when t1.period_group = 'p1' then t1.real_buy_am::bigint else 0 end) as amt_2
            , sum(case when t1.period_group = 'p0' then t1.buy_ct::bigint else 0 end) as qnty_1
            , sum(case when t1.period_group = 'p1' then t1.buy_ct::bigint else 0 end) as qnty_2
            , sum(case when t1.period_group = 'p0' then t1.std_qty else 0 end) as pc_qnty_1   -- [vol01 261207] 기준 수량(용량 또는 낱개 — process1)
            , sum(case when t1.period_group = 'p1' then t1.std_qty else 0 end) as pc_qnty_2
        from temp.tmp_sales_decompose_dt_{cls_query.report_id} t1
        inner join dt_retention t2
            on t1.cno = t2.cno
        where 1=1
        group by t1.cno
            , t1.target_group, t1.target_display_c, t1.target_display_nm
            , t1.cco_pd_mnft_bra_nm1, t1.flag_target_group
    )
    , dt_sw_cst_2 as (
        select 
              t1.cno as af_cst_id
            , t2.cno as bf_cst_id
            , coalesce(t1.cno, t2.cno) as stnd_cst_id

            , t1.target_group as af_target_group, t2.target_group as bf_target_group
            , t1.target_display_c as af_target_display_c, t2.target_display_c as bf_target_display_c
            , t1.target_display_nm as af_target_display_nm, t2.target_display_nm as bf_target_display_nm
            , t1.flag_target_group as af_flag_target_group, t2.flag_target_group as bf_flag_target_group

            , t1.cco_pd_mnft_bra_nm1 as af_brd, t2.cco_pd_mnft_bra_nm1 as bf_brd

            , t1.amt_1 as af_amt_1, t2.amt_1 as bf_amt_1
            , t1.amt_2 as af_amt_2, t2.amt_2 as bf_amt_2

            , t1.qnty_1 as af_qnty_1, t2.qnty_1 as bf_qnty_1
            , t1.qnty_2 as af_qnty_2, t2.qnty_2 as bf_qnty_2
            , t1.pc_qnty_2 as af_pc_qnty_2, t2.pc_qnty_1 as bf_pc_qnty_1   -- [vol01 261207]
        from dt_sw_cst_1 t1
        left join dt_sw_cst_1 t2
            on t1.cno = t2.cno
    )
    , dt_sw_cst_3 as (
        select 
              stnd_cst_id, af_target_group, bf_target_group, af_target_display_c, bf_target_display_c
            , af_target_display_nm, bf_target_display_nm, af_flag_target_group
            , bf_flag_target_group, af_brd, bf_brd, af_amt_1, bf_amt_1
            , af_amt_2, bf_amt_2, af_qnty_1, af_qnty_2, bf_qnty_1, bf_qnty_2
            , af_pc_qnty_2, bf_pc_qnty_1   -- [vol01 261207]
            , case
                when (af_amt_1 = 0) and (bf_amt_1 > 0) and (af_amt_2 > 0) and (bf_amt_2 = 0) then 'GAIN_ONLY'
                when (af_amt_1 > 0) and (bf_amt_1 = 0) and (af_amt_2 = 0) and (bf_amt_2 > 0) then 'LOSS_ONLY'

                when (af_target_group = bf_target_group) and (af_amt_1 = 0) and (af_amt_2 > 0) then 'ELSE'
                when (af_target_group = bf_target_group) and (af_amt_1 > 0) and (af_amt_2 = 0) then 'ELSE'
                when (af_target_group = bf_target_group) and (af_amt_1 > 0) and (af_amt_2 > 0) then 'RETENTION'

                when (af_amt_1 = 0) and (bf_amt_1 = 0) and (af_amt_2 > 0) then 'OUT'
                when (af_amt_2 = 0) and (bf_amt_2 = 0) and (af_amt_1 > 0) then 'IN'
              end as a_gb
              , case
                  when af_amt_2 > 0 then 1
                  else 0
                end as flag_npd -- 신상품 신규 구매 고객 flag
        from dt_sw_cst_2
        where af_flag_target_group = 1
    )
    , dt_sw_cst_4 as (
        select *
            , case   -- [vol01 261207] 스위칭 판정 = 지출(판매액) 비교(사용자 결정 12-07 — 판매 단위 수량은 4입 1개와 5입 1개를 같은 양으로 봄)
                when af_amt_1 > bf_amt_1 then 'A'
                when af_amt_1 = bf_amt_1 then 'R'
                when af_amt_1 < bf_amt_1 then 'B'
            end as prd1_gb
            , case
                when af_amt_2 > bf_amt_2 then 'A'
                when af_amt_2 = bf_amt_2 then 'R'
                when af_amt_2 < bf_amt_2 then 'B'
            end as prd2_gb
        from dt_sw_cst_3
        where a_gb is null
    )
    , dt_sw_cst_5 as (
        select *
            , case
                when prd1_gb = 'A' and prd2_gb = 'B' then 'LOSS_CROSS'
                when prd1_gb = 'R' and prd2_gb = 'B' then 'LOSS_CROSS'
                when prd1_gb = 'A' and prd2_gb = 'R' then 'LOSS_CROSS'

                when prd1_gb = 'B' and prd2_gb = 'A' then 'GAIN_CROSS'
                when prd1_gb = 'R' and prd2_gb = 'A' then 'GAIN_CROSS'
                when prd1_gb = 'B' and prd2_gb = 'R' then 'GAIN_CROSS'

                when prd1_gb = 'R' and prd2_gb = 'R' then 'SAME'

                when prd1_gb = 'A' and prd2_gb = 'A' then 'A_DOM'
                when prd1_gb = 'B' and prd2_gb = 'B' then 'B_DOM'
            end as gb
        from dt_sw_cst_4    
    )
    , dt_sw_cst as (
        -- switching customer
        select
              {cls_query.report_id} as report_id, stnd_cst_id
            , af_target_group, af_target_display_c, af_target_display_nm
            , bf_target_group, bf_target_display_c, bf_target_display_nm
            , bf_brd
            , (((cast(af_amt_1 as decimal)+ cast(af_amt_2 as decimal)) / nullif((cast(af_qnty_1 as decimal) + cast(af_qnty_2 as decimal)), 0))
                -
                ((cast(bf_amt_1 as decimal) + cast(bf_amt_2 as decimal)) / nullif((cast(bf_qnty_1  as decimal) + cast(bf_qnty_2 as decimal)), 0))
              ) as gap

            , af_amt_2 as amt_1 -- 관심그룹 이후기간 판매액
            , bf_amt_1 as amt_2 -- 스위칭그룹 이전기간 판매액
            , (af_amt_2 - bf_amt_1) as amt_gap
            , af_qnty_2 as qnty_1 -- 관심그룹 이후기간 판매량
            , bf_qnty_1 as qnty_2 -- 스위칭그룹 이전 기간 판매량
            , (af_qnty_2 - bf_qnty_1) as qnty_gap
            , af_pc_qnty_2 as pc_qnty_1   -- [vol01 261207] 관심그룹 이후기간 기준 수량
            , bf_pc_qnty_1 as pc_qnty_2   -- [vol01 261207] 스위칭그룹 이전기간 기준 수량

            , a_gb
            , flag_npd
            , case
                when a_gb in ('GAIN_ONLY') then 1
                else 0
              end flag_switching -- 스위칭 고객 flag
        from dt_sw_cst_3
        -- where a_gb in ('GAIN_ONLY')
        
        union all
        select
              {cls_query.report_id} as report_id, stnd_cst_id
            , af_target_group, af_target_display_c, af_target_display_nm
            , bf_target_group, bf_target_display_c, bf_target_display_nm
            , bf_brd
            , (((cast(af_amt_1 as decimal) + cast(af_amt_2 as decimal)) / nullif((cast(af_qnty_1 as decimal) + cast(af_qnty_2 as decimal)), 0))
                -
                ((cast(bf_amt_1 as decimal) + cast(bf_amt_2 as decimal)) / nullif((cast(bf_qnty_1 as decimal) + cast(bf_qnty_2 as decimal)), 0))
              ) as gap

            , af_amt_2 as amt_1 -- 관심그룹 이후기간 판매액
            , bf_amt_1 as amt_2 -- 스위칭그룹 이전기간 판매액
            , (af_amt_2 - bf_amt_1) as amt_gap

            , af_qnty_2 as qnty_1 -- 관심그룹 이후기간 판매량
            , bf_qnty_1 as qnty_2 -- 스위칭그룹 이전 기간 판매량
            , (af_qnty_2 - bf_qnty_1) as qnty_gap
            , af_pc_qnty_2 as pc_qnty_1   -- [vol01 261207]
            , bf_pc_qnty_1 as pc_qnty_2
            , gb as a_gb 
            , cast(null as bigint) as flag_npd
            , 1 as flag_switching -- 스위칭 고객 flag
        from dt_sw_cst_5 
        where gb in ('GAIN_CROSS')
    )
    select * from dt_sw_cst ; '''
    # 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    # blog.info(result_query)
    redshift_set_data(result_query)
    

def process6_cst_grp(cls_query, query_conditions):
    '''
    고객 분류
    '''
    str_dm_schema, str_table = 'temp', f'tmp_sales_decompose_cst_grp_{cls_query.report_id}'
    blog.info(f'임시테이블 {str_table} 생성')
    prefix_query = f'create table {str_dm_schema}.{str_table} as'

    # 리포트 세팅에서 설정되지 않은 스위칭 그룹 이름/코드 노출을 위한 컬럼 지정 ////////////////////////////////// 20250414 수정
    if cls_query.col_target_group == 'pk' :     
        # 유통사-단품(PK)일 경우 : 온/오프라인 노출코드는 컬럼이 달라 case문 사용
        col_target_display_c = """case when cco_pd_sell_c_v is null or cco_pd_sell_c_v = '' 
                then cco_pd_c
                else cco_pd_sell_c_v
                end """
        col_target_display_nm = cls_query.col_target_display_nm

    else :  
        # 기타 : cls_query에 있는 값 사용
        col_target_display_c = cls_query.col_target_display_c 
        col_target_display_nm = cls_query.col_target_display_nm


    # create table
    q = f'''
with 
    /* ==================
        고객 분류
        고객 이력 데이터는 dynamic_data에서 가져옴
            : 기타 필터(속성 등)가 적용되지 않은 데이터 중 사용자가 정의한 p0, p1 기간 내 최초 구매 시점을 구함
                (리포트 설정에서 라면군을 상위그룹으로 설정하였지만, 과자류를 구매한 케이스 고려)    
    ================== */
    dt_npd_cst as( -- 신상품 구매 고객
        select distinct cno, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group, flag_target_group
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        where flag_target_group = 1
    )
    , dt_cst_buy_list as (
        select cno, de_dt
            , comp.comp_group 
            , comp.comp_display_c 
            , comp.comp_display_nm 
            , case when flag_target_group = 1 then target.target_group else target_key end as target_group  
            , case when flag_target_group = 1 then target.target_display_c else _target_display_c end as target_display_c
            , case when flag_target_group = 1 then target.target_display_nm else _target_display_nm end as target_display_nm

            , flag_target_group
        from (
            select cno, de_dt
                , {cls_query.col_comp_group} as comp_key
                , {cls_query.col_target_group} as target_key
                , case when {cls_query.col_target_group} in ({cls_query.str_q_target_list}) then 1 else 0 end as flag_target_group
                
                -- 스위칭 그룹 이름/코드 노출을 위해 _target_display_nm, _target_display_c 조회
                , {col_target_display_c} as _target_display_c
                , {col_target_display_nm} as _target_display_nm
            from {cls_query.dynamic_data}

            WHERE 1=1 
                -- 1. 기간
                {query_conditions['period_condition']}

                -- 2. channel
                {query_conditions['channel_where']}

                -- 신상품 구매 고객 목록
                and cno in ( 
                    select distinct cno
                    from temp.tmp_sales_decompose_dt_{cls_query.report_id}
                    where flag_target_group = 1
                )
        ) dd  
        LEFT JOIN (
            SELECT value
                , target_group 
                , target_display_c 
                , target_display_nm 
            FROM temp.temp_conditions_{cls_query.report_id}
            WHERE role = 'target'
        ) target 
        ON dd.target_key = target.value

        LEFT JOIN (
            SELECT value
                , target_group as comp_group
                , target_display_c as comp_display_c
                , target_display_nm as comp_display_nm
            FROM temp.temp_conditions_{cls_query.report_id}
            WHERE role = 'compare'
        ) comp
        ON dd.comp_key = comp.value
    )
    , dt_cst_group as ( -- 고객 구분
        select
              base.cno
            , base.target_group, base.target_display_c, base.target_display_nm
            , base.comp_group, base.comp_display_c, base.comp_display_nm
            , ch.first_date_channel -- 첫 구매일
            , ct.first_date_cate -- 상품군 첫 구매일
            , npd.first_date_npd -- 신상품 첫 구매일
            , o_npd.flag_npd -- 신상품 신규 구매 고객
            , sw.flag_sw -- 스위칭 여부
            , case
                when -- [section4.상품군 신규] : 이전기간에 매장에서 구매한 이력이 있고 상위그룹을 구매한 이력이 없으며 이후기간에 신상품을 구매한 고객
                    (ch.first_date_channel <= \'{cls_query.json_rpt_info['period']['p0']['end_date']}\')
                    and (\'{cls_query.json_rpt_info['period']['p1']['start_date']}\' <= ct.first_date_cate)
                    and ('{cls_query.json_rpt_info['period']['p1']['start_date']}' <= npd.first_date_npd)
                    then cast('section4' as text)
                
                when -- [section5.매장 신규] : 이전기간에 매장에서 구매한 이력이 없으며 이후기간에 신상품을 구매한 고객
                    (\'{cls_query.json_rpt_info['period']['p1']['start_date']}\' <= ch.first_date_channel)
                    and (\'{cls_query.json_rpt_info['period']['p1']['start_date']}\' <= npd.first_date_npd)
                    then cast('section5' as text)
                
                when -- [section6.신상품 신규 구매] : 신상품이 속한 상품군을 구매한 이력이 있으며 신상품을 구매한 고객
                    (o_npd.flag_npd = 1)
                    and (sw.flag_sw is null)
                    then cast('section6' as text)
                
                when -- [section7.신상품으로 스위칭] : 신상품으로 스위칭한 고객
                    sw.flag_sw = 1 
                    then cast('section7' as text)
              end as section
        from (select * from dt_npd_cst where period_group = 'p1') base

        left join ( -- 고객 첫 구매일 : 선택된 이전/이후기간으로만 계산
            select cno, min(de_dt) as first_date_channel
            from dt_cst_buy_list
            group by cno
        ) ch
            on 1=1
            and base.cno = ch.cno

        left join ( -- 상품군 첫 구매일 : 선택된 이전/이후기간으로만 계산
            select cno, comp_group, comp_display_c, comp_display_nm, min(de_dt) as first_date_cate
            from dt_cst_buy_list
            group by cno, comp_group, comp_display_c, comp_display_nm
        ) ct
            on 1=1
            and base.cno = ct.cno
            and base.comp_group = ct.comp_group
            and base.comp_display_c = ct.comp_display_c
            and base.comp_display_nm = ct.comp_display_nm

        left join ( -- 신상품 첫 구매일 : 선택된 이전/이후기간으로만 계산
            select cno, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, min(de_dt) as first_date_npd
            from dt_cst_buy_list
            where flag_target_group = 1
            group by cno, target_group, target_display_c, target_display_nm, comp_group, comp_display_c, comp_display_nm
        ) npd
            on 1=1
            and base.cno = npd.cno
            and base.comp_group = npd.comp_group
            and base.comp_display_c = npd.comp_display_c
            and base.comp_display_nm = npd.comp_display_nm
            and base.target_group = npd.target_group
            and base.target_display_c = npd.target_display_c
            and base.target_display_nm = npd.target_display_nm

        left join ( -- 신상품 신규 :
            select distinct cno
                , target_group, target_display_c, target_display_nm
                , 1 as flag_npd
            from temp.tmp_sales_decompose_dt_{cls_query.report_id}
            where flag_target_group = 1
        ) o_npd
            on 1=1
            and base.cno = o_npd.cno
            and base.target_group = o_npd.target_group
            and base.target_display_c = o_npd.target_display_c
            and base.target_display_nm = o_npd.target_display_nm

        left join ( -- 스위칭
            select distinct stnd_cst_id
                , af_target_group, af_target_display_c, af_target_display_nm
                , 1 as flag_sw
            from temp.tmp_sales_decompose_dt_sw_cst_{cls_query.report_id}
            where flag_switching = 1
            and a_gb = 'GAIN_CROSS'   -- [vol01 261206] 원래 정의 유지(결정 D8 철회 — 완전 전환을 넣으면 추가 구매가 거의 사라짐). section10 출처 표는 완전 전환 쌍도 포함
        ) sw
            on 1=1
            and base.cno = sw.stnd_cst_id
            and base.target_group = sw.af_target_group
            and base.target_display_c = sw.af_target_display_c
            and base.target_display_nm = sw.af_target_display_nm
    )
    select * from dt_cst_group
    '''
    # 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    # blog.info(result_query)
    # sys.exit()
    redshift_set_data(result_query)

def process3_SALES_DECOMPOSE_01(cls_query, query_conditions):
    '''
    신상품 성과분해
    --------------------
    1. 고객의 이전기간의 거래 내역을 확인
        1) dynamic_data_combine의 이전이후기간 중 관심그룹, 상위그룹을 막론하고 다른 구매이력이 있는지 확인 필요
    2. 고객 분류
    3. 섹션 별 집계
    '''
    # str_dm_schema, str_table = 'data_mart', 'sales_decompose_01'
    str_dm_schema, str_table = 'temp', f'tmp_sales_decompose_01_{cls_query.report_id}'

    blog.info(f'redshift {str_table} table 존재 확인...')
    prefix_query = f'create table {str_dm_schema}.{str_table} (like data_mart.sales_decompose_01) ;'
    redshift_set_data(prefix_query)

    prefix_query = ''
    if redshift_isExistTable(str_dm_schema, str_table) == False:
        prefix_query = f'create table {str_dm_schema}.{str_table} as'
        blog.info('create table prefix')
    else:
        prefix_query = f'''insert into {str_dm_schema}.{str_table} (
    report_id, section, cate_c, target_group, target_display_c, target_display_nm, class, val_1, val_2, val_3
)'''


    # 리포트 세팅에서 설정되지 않은 스위칭 그룹 이름/코드 노출을 위한 컬럼 지정 ////////////////////////////////// 20250414 수정
    if cls_query.col_target_group == 'pk' :     
        # 유통사-단품(PK)일 경우 : 온/오프라인 노출코드는 컬럼이 달라 case문 사용
        col_target_display_c = """case when cco_pd_sell_c_v is null or cco_pd_sell_c_v = '' 
                then cco_pd_c
                else cco_pd_sell_c_v
                end """
        col_target_display_nm = cls_query.col_target_display_nm

    else :  
        # 기타 : cls_query에 있는 값 사용
        col_target_display_c = cls_query.col_target_display_c 
        col_target_display_nm = cls_query.col_target_display_nm

    q = f'''
with 
    /* ==================
        고객 분류
        고객 이력 데이터는 dynamic_data에서 가져옴
            : 기타 필터(속성 등)가 적용되지 않은 데이터 중 사용자가 정의한 p0, p1 기간 내 최초 구매 시점을 구함
                (리포트 설정에서 라면군을 상위그룹으로 설정하였지만, 과자류를 구매한 케이스 고려)    
    ================== */
    dt_npd_cst as( -- 신상품 구매 고객
        select distinct cno, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group, flag_target_group
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        where flag_target_group = 1
    )
    , dt_cst_buy_list as (
        select cno, de_dt
            , comp.comp_group 
            , comp.comp_display_c 
            , comp.comp_display_nm 
            , case when flag_target_group = 1 then target.target_group else target_key end as target_group  
            , case when flag_target_group = 1 then target.target_display_c else _target_display_c end as target_display_c
            , case when flag_target_group = 1 then target.target_display_nm else _target_display_nm end as target_display_nm
            , flag_target_group

        from (
            select cno, de_dt
                , {cls_query.col_comp_group} as comp_key
                , {cls_query.col_target_group} as target_key
                , case when {cls_query.col_target_group} in ({cls_query.str_q_target_list}) then 1 else 0 end as flag_target_group
                
                -- 스위칭 그룹 이름/코드 노출을 위해 _target_display_nm, _target_display_c 조회
                , {col_target_display_c} as _target_display_c
                , {col_target_display_nm} as _target_display_nm

            from {cls_query.dynamic_data}

            WHERE 1=1 
                -- 1. 기간
                {query_conditions['period_condition']}

                -- 2. channel
                {query_conditions['channel_where']}

                -- 신상품 구매 고객 목록
                and cno in ( 
                    select distinct cno
                    from temp.tmp_sales_decompose_dt_{cls_query.report_id}
                    where flag_target_group = 1
                )
        ) dd  
        LEFT JOIN (
            SELECT value
                , target_group 
                , target_display_c 
                , target_display_nm 
            FROM temp.temp_conditions_{cls_query.report_id}
            WHERE role = 'target'
        ) target 
        ON dd.target_key = target.value

        LEFT JOIN (
            SELECT value
                , target_group as comp_group
                , target_display_c as comp_display_c
                , target_display_nm as comp_display_nm
            FROM temp.temp_conditions_{cls_query.report_id}
            WHERE role = 'compare'
        ) comp
        ON dd.comp_key = comp.value
    )
    
    /* ==================
        [section1] 신상품 구매 고객, 관심 상품 구매
    ================== */	
    , dt_agg_section1 as (
        select
              comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group
            , sum(real_buy_am) as amt
            , count(distinct cno) as cst_cnt
            , sum(buy_ct) as qnty
            , count(distinct rct_seq) as ord_cnt
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        where 1=1
        and flag_target_group = 1
        group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group
    )
    , dt_section1 as (
        select 
            cast('section1' as text) as section
            , cast('판매액' as text) as class
            , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , max(case when period_group = 'p0' then amt::bigint end) as val_1
            , max(case when period_group = 'p1' then amt::bigint end) as val_2
            , cast(null as decimal) as val_3
        from dt_agg_section1
        group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

        union all
        select 
            cast('section1' as text) as section
            , cast('고객 수' as text) as class
            , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , max(case when period_group = 'p0' then cst_cnt::bigint end) as val_1
            , max(case when period_group = 'p1' then cst_cnt::bigint end) as val_2
            , cast(null as decimal) as val_3
        from dt_agg_section1
        group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
        
        union all
        select 
              cast('section1' as text) as section
            , cast('판매량' as text) as class
            , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , max(case when period_group = 'p0' then qnty::bigint end) as val_1
            , max(case when period_group = 'p1' then qnty::bigint end) as val_2
            , cast(null as decimal) as val_3
        from dt_agg_section1
        group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
        
        union all
        select 
              cast('section1' as text) as section
            , cast('구매 횟수' as text) as class
            , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , max(case when period_group = 'p0' then ord_cnt::bigint end) as val_1
            , max(case when period_group = 'p1' then ord_cnt::bigint end) as val_2
            , cast(null as decimal) as val_3
        from dt_agg_section1
        group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
    )
    /* ==================
        [section2] 신상품 구매 고객, 상품군 구매
    ================== */
    , dt_agg_cate_section2 as (
        select t1.cno, t1.comp_group, t1.comp_display_c, t1.comp_display_nm, t1.period_group
            , sum(t1.real_buy_am) as amt
            , count(distinct t1.cno) as cst_cnt
            , sum(t1.buy_ct) as qnty
            , count(distinct t1.rct_seq) as ord_cnt
        from temp.tmp_sales_decompose_dt_{cls_query.report_id} t1
        inner join (select distinct cno, comp_group, comp_display_c, comp_display_nm from dt_npd_cst) t2
            on t1.cno = t2.cno
                and t1.comp_group = t2.comp_group
                and t1.comp_display_c = t2.comp_display_c
                and t1.comp_display_nm = t2.comp_display_nm
        group by t1.cno, t1.comp_group, t1.comp_display_c, t1.comp_display_nm, t1.period_group
    )
    , dt_agg_section2 as (
        select
              cast('section2' as text) as section
            , cast('판매액' as text) as class
            , cno, comp_group, comp_display_c, comp_display_nm
            , max(case when period_group = 'p0' then amt::bigint end) as val_1
            , max(case when period_group = 'p1' then amt::bigint end) as val_2
        from dt_agg_cate_section2
        group by cno, comp_group, comp_display_c, comp_display_nm

        union all
        select
              cast('section2' as text) as section
            , cast('판매량' as text) as class
            , cno, comp_group, comp_display_c, comp_display_nm
            , max(case when period_group = 'p0' then qnty::bigint end) as val_1
            , max(case when period_group = 'p1' then qnty::bigint end) as val_2
        from dt_agg_cate_section2
        group by cno, comp_group, comp_display_c, comp_display_nm

        union all
        select
              cast('section2' as text) as section
            , cast('구매 횟수' as text) as class
            , cno, comp_group, comp_display_c, comp_display_nm
            , max(case when period_group = 'p0' then ord_cnt::bigint end) as val_1
            , max(case when period_group = 'p1' then ord_cnt::bigint end) as val_2
        from dt_agg_cate_section2
        group by cno, comp_group, comp_display_c, comp_display_nm
    )
    , dt_section2 as (
        select
              cast('section2' as text) as section
            , class
            , comp_group, comp_display_c, comp_display_nm
            , target_group, target_display_c, target_display_nm
            , sum(val_1::bigint) as val_1, sum(val_2::bigint) as val_2
            , case
                when (sum(val_1) = 0 ) or (sum(val_1) is null) then null
                else (cast(sum(val_2) as decimal) / cast(sum(val_1) as decimal)) - 1
              end as val_3
        from (
            select nc.*, cg.class, cg.val_1, cg.val_2
            from (
                select distinct
                  cno
                , comp_group, comp_display_c, comp_display_nm
                , target_group, target_display_c, target_display_nm
            from dt_npd_cst) nc
            inner join dt_agg_section2 cg
                on 1=1
                and nc.cno = cg.cno
                and nc.comp_group = cg.comp_group
                and nc.comp_display_c = cg.comp_display_c
                and nc.comp_display_nm = cg.comp_display_nm
        ) d
        group by class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

        union all
        select
              cast('section2' as text) as section
            , cast('고객 수' as text )as class
            , comp_group, comp_display_c, comp_display_nm
            , target_group, target_display_c, target_display_nm
            , sum(val_1::bigint) as val_1, sum(val_2::bigint) as val_2
            , case
                when (sum(val_1) = 0 ) or (sum(val_1) is null) then null
                else (cast(sum(val_2) as decimal) / cast(sum(val_1) as decimal)) - 1
              end as val_3
       from (
              select comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                     , max(CASE when period_group = 'p0' then val else 0 end) as val_1
                     , max(CASE when period_group = 'p1' then val else 0 end) as val_2
              from (
                     select comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group, count(distinct cno) as val
                     from dt_npd_cst
                     group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group
              ) dc_1
              group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm 
       ) dc
       group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
    )
    /* ==================
        [section3] 상품군 구매 전체 고객
    ================== */
    , dt_agg_section3 as (
        select
              cast('section3' as text) as section
            , comp_group, comp_display_c, comp_display_nm
            , period_group
            , sum(real_buy_am) as amt
            , count(distinct cno) as cst_cnt
            , sum(buy_ct) as qnty
            , count(distinct rct_seq) as ord_cnt
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        group by comp_group, comp_display_c, comp_display_nm, period_group
    )
    , dt_section3 as (
        select section, class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , val_1, val_2
            , case
                when (val_1 = 0) or (val_1 is null) then null
                else (cast(val_2 as decimal) / cast(val_1 as decimal)) - 1
              end as val_3
        from (
            select
                  section
                , cast('판매액' as text) as class
                , comp_group, comp_display_c, comp_display_nm
                , '' as target_group, '' as target_display_c, '' as target_display_nm
                , max(case when period_group = 'p0' then amt::bigint end) as val_1
                , max(case when period_group = 'p1' then amt::bigint end) as val_2
            from dt_agg_section3
            group by section, comp_group, comp_display_c, comp_display_nm

            union all
            select
                  section
                , cast('고객 수' as text) as class
                , comp_group, comp_display_c, comp_display_nm
                , '' as target_group, '' as target_display_c, '' as target_display_nm
                , max(case when period_group = 'p0' then cst_cnt::bigint end) as val_1
                , max(case when period_group = 'p1' then cst_cnt::bigint end) as val_2
            from dt_agg_section3
            group by section, comp_group, comp_display_c, comp_display_nm
            
            union all
            select
                  section
                , cast('판매량' as text) as class
                , comp_group, comp_display_c, comp_display_nm
                , '' as target_group, '' as target_display_c, '' as target_display_nm
                , max(case when period_group = 'p0' then qnty::bigint end) as val_1
                , max(case when period_group = 'p1' then qnty::bigint end) as val_2
            from dt_agg_section3
            group by section, comp_group, comp_display_c, comp_display_nm
            
            union all
            select
                  section
                , cast('구매 횟수' as text) as class
                , comp_group, comp_display_c, comp_display_nm
                , '' as target_group, '' as target_display_c, '' as target_display_nm
                , max(case when period_group = 'p0' then ord_cnt::bigint end) as val_1
                , max(case when period_group = 'p1' then ord_cnt::bigint end) as val_2
            from dt_agg_section3
            group by section, comp_group, comp_display_c, comp_display_nm
        ) t1
    )
    /* ==================
        [section4-7] 상품군 신규/기존 고객 - 관심 상품 구매
    ================== */
    , dt_agg_section4_7 as ( -- 개선 필요
        select
              t2.section
            , t1.comp_group, t1.comp_display_c, t1.comp_display_nm
            , t1.target_group, t1.target_display_c, t1.target_display_nm
            , t1.period_group
            , sum(t1.real_buy_am) as amt
            , count(distinct t1.cno) as cst_cnt
            , sum(buy_ct) as qnty
            , count(distinct rct_seq) as ord_cnt
        from temp.tmp_sales_decompose_dt_{cls_query.report_id} t1
        inner join temp.tmp_sales_decompose_cst_grp_{cls_query.report_id} t2
            on 1=1
                and t1.cno = t2.cno
                and t1.comp_group = t2.comp_group
                and t1.comp_display_c = t2.comp_display_c
                and t1.comp_display_nm = t2.comp_display_nm
                and t1.target_group = t2.target_group
                and t1.target_display_c = t2.target_display_c
                and t1.target_display_nm = t2.target_display_nm
        group by t2.section, t1.comp_group, t1.comp_display_c, t1.comp_display_nm, t1.target_group, t1.target_display_c, t1.target_display_nm
            , t1.period_group
    )
    , dt_section4_7 as (
        select 
            t1.section, t1.class
            , t1.comp_group, t1.comp_display_c, t1.comp_display_nm
            , t1.target_group, t1.target_display_c, t1.target_display_nm
            , t1.val_1, t1.val_2
            , (cast(t1.val_2 as decimal) / cast(nullif(t2.val_2, 0) as decimal)) as val_3
        from (
            select
                section, cast('판매액' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then amt::bigint end) as val_1
                , max(case when period_group = 'p1' then amt::bigint end) as val_2
            from dt_agg_section4_7
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

            union all
            select
                section, cast('고객 수' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then cst_cnt::bigint end) as val_1
                , max(case when period_group = 'p1' then cst_cnt::bigint end) as val_2
            from dt_agg_section4_7
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            
            union all
            select
                section, cast('판매량' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then qnty::bigint end) as val_1
                , max(case when period_group = 'p1' then qnty::bigint end) as val_2
            from dt_agg_section4_7
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            
            union all
            select
                section, cast('구매 횟수' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then ord_cnt::bigint end) as val_1
                , max(case when period_group = 'p1' then ord_cnt::bigint end) as val_2
            from dt_agg_section4_7
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
        ) t1
        left join dt_section1 t2
            on t1.class = t2.class
            and t1.comp_group = t2.comp_group and t1.comp_display_c = t2.comp_display_c and t1.comp_display_nm = t2.comp_display_nm
            and t1.target_group = t2.target_group and t1.target_display_c = t2.target_display_c and t1.target_display_nm = t2.target_display_nm

    )
    , dt_section8_9 as (
        select
            t1.section8_9 as section
            , t1.class, t1.comp_group, t1.comp_display_c, t1.comp_display_nm, t1.target_group, t1.target_display_c, t1.target_display_nm
            , cast(null as bigint) as val_1
            , t1.val_2
            , case
                when (t1.val_2 = 0) or (t1.val_2 is null) then null
                else (cast(t1.val_2 as decimal) / cast(t2.val_2 as decimal))
              end as val_3
        from (
            select section8_9, class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , sum(val_2::bigint) as val_2
            from (
                select *
                , case
                    when section in ('section4', 'section5') then 'section8'
                    when section in ('section6', 'section7') then 'section9'
                  end section8_9
            from dt_section4_7
            ) t1
            group by section8_9, class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
        ) t1
        left join (
            select class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, sum(val_2) as val_2
            from dt_section4_7
            group by class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
        ) t2
        on 1=1
            and t1.class = t2.class
            and t1.comp_group = t2.comp_group
            and t1.comp_display_c = t2.comp_display_c
            and t1.comp_display_nm = t2.comp_display_nm
            and t1.target_group = t2.target_group
            and t1.target_display_c = t2.target_display_c
            and t1.target_display_nm = t2.target_display_nm
    )
    /* ==================
        [section11] 신상품 신규 구매 고객의 상품군 구매
        1. 신상품 신규 구매 고객의 신상품이 속한 상품군의 이전이후 기간 판매액, 판매량, 구매 횟수
        2. 1의 결과를 신상품 별 join
    ================== */
    , dt_section11_cst_1 as ( -- [section11] 신상품 신규 구매 고객의 이전이후 tar기간 매출
        select cno, comp_group, comp_display_c, comp_display_nm, period_group
            , sum(real_buy_am) as amt
            , sum(buy_ct) as qnty
            , count(distinct rct_seq) as ord_cnt
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        where 1=1
            and cno in (select cno from temp.tmp_sales_decompose_cst_grp_{cls_query.report_id} where section = 'section6')
        group by cno, comp_group, comp_display_c, comp_display_nm, period_group
    )
    , dt_section11_cst_2 as ( -- 신상품 별 join
        select t1.*, t2.period_group, t2.amt, t2.qnty, t2.ord_cnt
        from (
            select distinct cno, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            from temp.tmp_sales_decompose_cst_grp_{cls_query.report_id}
            where section = 'section6'
        ) t1
        inner join dt_section11_cst_1 t2
            on t1.cno = t2.cno
            and t1.comp_group = t2.comp_group
            and t1.comp_display_c = t2.comp_display_c
            and t1.comp_display_nm = t2.comp_display_nm
    )
    , dt_agg_section11 as ( -- 집계
        select 
              cast('section11' as text) as section
            , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group
            , sum(amt) as amt
            , count(distinct cno) as cst_cnt
            , sum(qnty) as qnty
            , sum(ord_cnt) as ord_cnt
        from dt_section11_cst_2
        group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group
    )
    , dt_section11 as (
        select section, class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , val_1, val_2
            , case
                when (val_1 = 0) or (val_1 is null) then null
                else (cast(val_2 as decimal) / cast(val_1 as decimal)) - 1
              end as val_3
        from ( 
            select
                  section, cast('판매액' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then amt::bigint end) as val_1
                , max(case when period_group = 'p1' then amt::bigint end) as val_2
            from dt_agg_section11
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

            union all
            select
                  section, cast('고객 수' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then cst_cnt::bigint end) as val_1
                , max(case when period_group = 'p1' then cst_cnt::bigint end) as val_2
            from dt_agg_section11
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

            union all
            select
                  section, cast('판매량' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then qnty::bigint end) as val_1
                , max(case when period_group = 'p1' then qnty::bigint end) as val_2
            from dt_agg_section11
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

            union all
            select
                  section, cast('구매 횟수' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then ord_cnt::bigint end) as val_1
                , max(case when period_group = 'p1' then ord_cnt::bigint end) as val_2
            from dt_agg_section11
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
        ) t1
    )
    /* ==================
        [section12] 관심그룹으로 스위칭 고객의 상위그룹 구매
        1. 관심상품으로 스위칭 고객이 신상품이 속한 상품군의 이전이후 기간 판매액, 판매량, 구매 횟수
        2. 1의 결과를 신상품 별 join
    ================== */    
    , dt_section12_cst_1 as (
        -- [section12] 신상품 신규 구매 고객의 이전이후 기간 매출
        select 
              cno
            , comp_group
            , period_group
            , sum(real_buy_am) as amt
            , sum(buy_ct) as qnty
            , count(distinct rct_seq) as ord_cnt
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        where 1=1
            and cno in (select cno from temp.tmp_sales_decompose_cst_grp_{cls_query.report_id} where section = 'section7')
        group by
              cno
            , comp_group
            , period_group        
    )
    , dt_section12_cst_2 as (
        -- 신상품별 join
        select t1.*, t2.period_group, t2.amt, t2.qnty, t2.ord_cnt
        from (
            select distinct cno, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            from temp.tmp_sales_decompose_cst_grp_{cls_query.report_id}
            where section = 'section7'
        ) t1
        inner join dt_section12_cst_1 t2
            on t1.cno = t2.cno
            and t1.comp_group = t2.comp_group
    )
    , dt_agg_section12 as ( -- 집계
        select 
            cast('section12' as text) as section
            , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group
            , sum(amt) as amt
            , count(distinct cno) as cst_cnt
            , sum(qnty) as qnty
            , sum(ord_cnt) as ord_cnt
        from dt_section12_cst_2
        group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, period_group
    )
    , dt_section12 as (
        select section, class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , val_1, val_2
            , case
                when (val_1 = 0) or (val_1 is null) then null
                else (cast(val_2 as decimal) / cast(val_1 as decimal)) - 1
            end as val_3
        from ( 
            select
                section, cast('판매액' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then amt::bigint end) as val_1
                , max(case when period_group = 'p1' then amt::bigint end) as val_2
            from dt_agg_section12
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

            union all
            select
                section, cast('고객 수' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then cst_cnt::bigint end) as val_1
                , max(case when period_group = 'p1' then cst_cnt::bigint end) as val_2
            from dt_agg_section12
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

            union all
            select
                section, cast('판매량' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then qnty::bigint end) as val_1
                , max(case when period_group = 'p1' then qnty::bigint end) as val_2
            from dt_agg_section12
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm

            union all
            select
                section, cast('구매 횟수' as text) as class
                , comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then ord_cnt::bigint end) as val_1
                , max(case when period_group = 'p1' then ord_cnt::bigint end) as val_2
            from dt_agg_section12
            group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
        ) t1
    )

    /* ==================
        [vol01 261206] section13 · 14 : section6(관심상품 신규 구매) 나누기 — 합계는 section6 그대로
          section13 = 이전기간에도 그 관심그룹을 산 고객(유지), section14 = 이전기간에는 안 산 고객(첫 구매)
          값 = 그 고객들의 관심그룹 판매(section4 ~ 7 과 같은 방식), val_3 = section1 이후 대비 비중
    ================== */
    , dt_p0_target as (
        select distinct cno, target_group, target_display_c, target_display_nm
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        where flag_target_group = 1 and period_group = 'p0'
    )
    , dt_agg_section13_14 as (
        select
              case when p.cno is null then cast('section14' as text) else cast('section13' as text) end as section
            , t1.comp_group, t1.comp_display_c, t1.comp_display_nm
            , t1.target_group, t1.target_display_c, t1.target_display_nm
            , t1.period_group
            , sum(t1.real_buy_am) as amt
            , count(distinct t1.cno) as cst_cnt
            , sum(t1.buy_ct) as qnty
            , count(distinct t1.rct_seq) as ord_cnt
        from temp.tmp_sales_decompose_dt_{cls_query.report_id} t1
        inner join (select * from temp.tmp_sales_decompose_cst_grp_{cls_query.report_id} where section = 'section6') t2
            on 1=1
                and t1.cno = t2.cno
                and t1.comp_group = t2.comp_group and t1.comp_display_c = t2.comp_display_c and t1.comp_display_nm = t2.comp_display_nm
                and t1.target_group = t2.target_group and t1.target_display_c = t2.target_display_c and t1.target_display_nm = t2.target_display_nm
        left join dt_p0_target p
            on t1.cno = p.cno and t1.target_group = p.target_group and t1.target_display_c = p.target_display_c and t1.target_display_nm = p.target_display_nm
        group by 1, t1.comp_group, t1.comp_display_c, t1.comp_display_nm, t1.target_group, t1.target_display_c, t1.target_display_nm, t1.period_group
    )
    , dt_section13_14 as (
        select
            t1.section, t1.class
            , t1.comp_group, t1.comp_display_c, t1.comp_display_nm
            , t1.target_group, t1.target_display_c, t1.target_display_nm
            , t1.val_1, t1.val_2
            , (cast(t1.val_2 as decimal) / cast(nullif(t2.val_2, 0) as decimal)) as val_3
        from (
            select section, cast('판매액' as text) as class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then amt::bigint end) as val_1, max(case when period_group = 'p1' then amt::bigint end) as val_2
            from dt_agg_section13_14 group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            union all
            select section, cast('고객 수' as text) as class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then cst_cnt::bigint end), max(case when period_group = 'p1' then cst_cnt::bigint end)
            from dt_agg_section13_14 group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            union all
            select section, cast('판매량' as text) as class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then qnty::bigint end), max(case when period_group = 'p1' then qnty::bigint end)
            from dt_agg_section13_14 group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            union all
            select section, cast('구매 횟수' as text) as class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
                , max(case when period_group = 'p0' then ord_cnt::bigint end), max(case when period_group = 'p1' then ord_cnt::bigint end)
            from dt_agg_section13_14 group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
        ) t1
        left join dt_section1 t2
            on t1.class = t2.class
            and t1.comp_group = t2.comp_group and t1.comp_display_c = t2.comp_display_c and t1.comp_display_nm = t2.comp_display_nm
            and t1.target_group = t2.target_group and t1.target_display_c = t2.target_display_c and t1.target_display_nm = t2.target_display_nm
    )
    /* ==================
        [vol01 261206] section15 ~ 17 : 상위그룹 순증 (결정 D2 — 다른 관심그룹 구매 고객 비교)
          대상 = 두 기간 모두 상위그룹을 산 고객. 칸 = 이전 상위그룹 판매액 5분위(상위그룹별) × 이후 구매 횟수 7구간
          section15 = 그 관심그룹을 이후기간에 산 고객 vs 다른 관심그룹만 산 고객(같은 칸, 비교군 20명 미만 칸 제외)
                      val_1 = 이전 실적, val_2 = 이후 실적, val_3 = 비교군 변화율을 적용한 이후 기대값
                      class 판매액 · 판매량 · 구매 횟수 · 고객 수(val_1 = 남은 칸 구매 고객, val_2 = 전체 구매 고객, val_3 = 비교군 고객)
          section16 = 판매액 — val_1 = 남은 칸 구매 고객의 관심그룹 이후 판매액, val_2 = 순증 금액(이후 − 기대), val_3 = 더한 비율(val_2 ÷ val_1)
          section17 = section15 와 같되 비교군 = 어떤 관심그룹도 이후기간에 사지 않은 고객(관심그룹 1개 리포트 · 참고용)
    ================== */
    , dt_net_cu as (
        select cno, comp_group, comp_display_c, comp_display_nm
            , sum(case when period_group = 'p0' then real_buy_am::bigint else 0 end) as a0
            , sum(case when period_group = 'p1' then real_buy_am::bigint else 0 end) as a1
            , sum(case when period_group = 'p0' then std_qty else 0 end) as q0   -- [vol01 261207] 판매량 = 기준 수량(용량 또는 낱개 — 묶음 · 용량 이동이 판매량 · 평균단가로 잘못 잡히지 않게)
            , sum(case when period_group = 'p1' then std_qty else 0 end) as q1
            , count(distinct case when period_group = 'p0' then rct_seq end) as o0
            , count(distinct case when period_group = 'p1' then rct_seq end) as o1
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        group by cno, comp_group, comp_display_c, comp_display_nm
    )
    , dt_net_cq as (
        select *
            , ntile(5) over (partition by comp_group, comp_display_c, comp_display_nm order by a0, cno) as qn
            , case when o1 = 1 then 1 when o1 = 2 then 2 when o1 = 3 then 3 when o1 <= 5 then 4 when o1 <= 9 then 5 when o1 <= 19 then 6 else 7 end as ob
        from dt_net_cu
        where a0 > 0 and a1 > 0
    )
    , dt_net_tb as (   -- 이후기간 관심그룹 구매(고객 × 관심그룹) + 그 관심그룹 판매액
        select cno, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , sum(real_buy_am::bigint) as ta1
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        where flag_target_group = 1 and period_group = 'p1'
        group by cno, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
    )
    , dt_net_ta as (select distinct cno, comp_group, comp_display_c, comp_display_nm from dt_net_tb)
    , dt_net_b as (
        select b.comp_group, b.comp_display_c, b.comp_display_nm, b.target_group, b.target_display_c, b.target_display_nm, q.qn, q.ob
            , count(*) as n, sum(q.a0) as a0, sum(q.a1) as a1, sum(q.q0) as q0, sum(q.q1) as q1, sum(q.o0) as o0, sum(q.o1) as o1, sum(b.ta1) as ta1
        from dt_net_tb b
        inner join dt_net_cq q
            on b.cno = q.cno and b.comp_group = q.comp_group and b.comp_display_c = q.comp_display_c and b.comp_display_nm = q.comp_display_nm
        group by b.comp_group, b.comp_display_c, b.comp_display_nm, b.target_group, b.target_display_c, b.target_display_nm, q.qn, q.ob
    )
    , dt_net_any as (   -- 관심그룹(아무거나)을 이후기간에 산 고객의 칸 합
        select q.comp_group, q.comp_display_c, q.comp_display_nm, q.qn, q.ob
            , count(*) as n, sum(q.a0) as a0, sum(q.a1) as a1, sum(q.q0) as q0, sum(q.q1) as q1, sum(q.o0) as o0, sum(q.o1) as o1
        from dt_net_cq q
        inner join dt_net_ta a
            on q.cno = a.cno and q.comp_group = a.comp_group and q.comp_display_c = a.comp_display_c and q.comp_display_nm = a.comp_display_nm
        group by q.comp_group, q.comp_display_c, q.comp_display_nm, q.qn, q.ob
    )
    , dt_net_none as (  -- 어떤 관심그룹도 이후기간에 사지 않은 고객의 칸 합 (section17)
        select q.comp_group, q.comp_display_c, q.comp_display_nm, q.qn, q.ob
            , count(*) as n, sum(q.a0) as a0, sum(q.a1) as a1, sum(q.q0) as q0, sum(q.q1) as q1, sum(q.o0) as o0, sum(q.o1) as o1
        from dt_net_cq q
        left join dt_net_ta a
            on q.cno = a.cno and q.comp_group = a.comp_group and q.comp_display_c = a.comp_display_c and q.comp_display_nm = a.comp_display_nm
        where a.cno is null
        group by q.comp_group, q.comp_display_c, q.comp_display_nm, q.qn, q.ob
    )
    , dt_net_cell as (   -- 칸마다 구매 고객 · 비교군(15 = 다른 관심그룹 구매, 17 = 미구매)
        select cast('section15' as text) as section, b.*
            , a.n - b.n as cn, (a.a0 - b.a0)::float8 as ca0, (a.a1 - b.a1)::float8 as ca1, (a.q0 - b.q0)::float8 as cq0, (a.q1 - b.q1)::float8 as cq1
            , (a.o0 - b.o0)::float8 as co0, (a.o1 - b.o1)::float8 as co1
        from dt_net_b b
        inner join dt_net_any a
            on b.comp_group = a.comp_group and b.comp_display_c = a.comp_display_c and b.comp_display_nm = a.comp_display_nm and b.qn = a.qn and b.ob = a.ob
        union all
        select cast('section17' as text) as section, b.*
            , a.n as cn, a.a0::float8, a.a1::float8, a.q0::float8, a.q1::float8, a.o0::float8, a.o1::float8
        from dt_net_b b
        inner join dt_net_none a
            on b.comp_group = a.comp_group and b.comp_display_c = a.comp_display_c and b.comp_display_nm = a.comp_display_nm and b.qn = a.qn and b.ob = a.ob
    )
    , dt_net_sum as (
        select section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , sum(n) as n, sum(cn) as cn
            , sum(a0) as a0, sum(a1) as a1, sum(a0 * ca1 / ca0) as a1e
            , sum(q0) as q0, sum(q1) as q1, sum(q0 * cq1 / cq0) as q1e
            , sum(o0) as o0, sum(o1) as o1, sum(o0 * co1 / co0) as o1e
            , sum(ta1) as ta1
        from dt_net_cell
        where cn >= 20 and ca0 > 0 and cq0 > 0 and co0 > 0
        group by section, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
    )
    , dt_net_nall as (   -- 칸을 빼기 전 전체 구매 고객 수
        select comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm, sum(n) as n
        from dt_net_b group by comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
    )
    , dt_section15_17 as (
        select section, cast('판매액' as text) as class, comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , a0::bigint as val_1, a1::bigint as val_2, round(a1e, 0)::float8 as val_3
        from dt_net_sum
        union all
        select section, cast('판매량' as text), comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , round(q0, 0)::bigint, round(q1, 0)::bigint, round(q1e, 2)::float8
        from dt_net_sum
        union all
        select section, cast('구매 횟수' as text), comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , o0::bigint, o1::bigint, round(o1e, 2)::float8
        from dt_net_sum
        union all
        select s.section, cast('고객 수' as text), s.comp_group, s.comp_display_c, s.comp_display_nm, s.target_group, s.target_display_c, s.target_display_nm
            , s.n::bigint, na.n::bigint, s.cn::float8
        from dt_net_sum s
        inner join dt_net_nall na
            on s.comp_group = na.comp_group and s.comp_display_c = na.comp_display_c and s.comp_display_nm = na.comp_display_nm
            and s.target_group = na.target_group and s.target_display_c = na.target_display_c and s.target_display_nm = na.target_display_nm
        union all
        select cast('section16' as text), cast('판매액' as text), comp_group, comp_display_c, comp_display_nm, target_group, target_display_c, target_display_nm
            , ta1::bigint, round(a1 - a1e, 0)::bigint, case when ta1 > 0 then round((a1 - a1e) / ta1, 6)::float8 end
        from dt_net_sum
        where section = 'section15'
    )
    , dt_section18 as (   -- [vol01 261207] 판매량 · 단가 기준 (리포트에 한 행)
        select cast('section18' as text) as section, max(std_basis) as class, max(comp_group) as comp_group, max(comp_display_c) as comp_display_c, max(comp_display_nm) as comp_display_nm
            , cast('전체' as text) as target_group, cast('전체' as text) as target_display_c, cast('전체' as text) as target_display_nm
            , max(std_mult)::bigint as val_1, cast(null as bigint) as val_2, round(max(std_cov)::numeric, 4)::float8 as val_3
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
    )
    , dt_concat as (
        select {cls_query.report_id} as report_id
            , section
            , comp_group as cate_c
            , target_group, target_display_c, target_display_nm
            , class, val_1, val_2, val_3
        from (
            select * from dt_section1
            union all
            select * from dt_section2
            union all
            select * from dt_section3
            union all
            select * from dt_section4_7
            union all
            select * from dt_section8_9
            union all
            select * from dt_section11
            union all
            select * from dt_section12
            union all
            select * from dt_section13_14      -- [vol01 261206]
            union all
            select * from dt_section15_17      -- [vol01 261206]
            union all
            select * from dt_section18         -- [vol01 261207]
        ) t1
    )
    , SALES_DECOMPOSE_01 as (
        select *
        from dt_concat 
        /*
        where target_group not in ( -- 이후기간에 판매되지 않은 관심그룹은 제외
            select distinct target_group
            from dt_concat 
            where 1=1
            and section = 'section1'
            and val_2 = 0
        )
        */
    )
    select * from SALES_DECOMPOSE_01 ; '''

    # DM 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    # blog.info(result_query)
    # sys.exit()
    redshift_set_data(result_query)

def process3_SALES_DECOMPOSE_01_insert(cls_query):
    '''
    데이터 마트를 임시테이블에 저장 후 데이터마트에 적재
    temp.tmp_sales_decompose_01_{cls_query.report_id} isnert into data_mart.sales_decompose_01
    '''
    str_dm_schema, str_table = 'data_mart', 'sales_decompose_01'
    
    prefix_query = ''
    if redshift_isExistTable(str_dm_schema, str_table) == False:
        prefix_query = f'create table {str_dm_schema}.{str_table} as'
        blog.info('create table prefix')
    else:
        prefix_query = f'''insert into {str_dm_schema}.{str_table} (
    report_id, section, cate_c, target_group, target_display_c, target_display_nm, class, val_1, val_2, val_3
)'''
        
    q = f'''select * from temp.tmp_sales_decompose_01_{cls_query.report_id}'''
    # DM 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    blog.info(f'redshift {str_dm_schema}.{str_table}에 적재 중...')
    redshift_set_data(result_query)

    # redshift to mysql
    redshift_to_mysql(schema = str_dm_schema, table = str_table, report_id = cls_query.report_id, target = str_table)    

def process4_SALES_DECOMPOSE_02(cls_query):
    '''
    신상품으로의 스위칭
    --------------------
    1. 마지막 기간 가져오기
    2. 기간 계산
    '''
    # str_dm_schema, str_table = 'data_mart', 'sales_decompose_02'
    str_dm_schema, str_table = 'temp', f'tmp_sales_decompose_02_{cls_query.report_id}'

    blog.info(f'redshift {str_table} table 존재 확인...')
    prefix_query = f'create table {str_dm_schema}.{str_table} (like data_mart.sales_decompose_02) ;'
    redshift_set_data(prefix_query)

    prefix_query = ''
    if redshift_isExistTable(str_dm_schema, str_table) == False:
        prefix_query = f'create table {str_dm_schema}.{str_table} as'
        blog.info('create table prefix')
    else:
        prefix_query = f'''insert into {str_dm_schema}.{str_table} (
    report_id, section, class, target_group, target_display_c, target_display_nm, comp_group, comp_display_c, comp_display_nm, amt_gap, qnty_gap, amt_per_qnty_1, amt_per_qnty_2, amt_per_qnty_gap, amt_1, amt_2, qnty_1, qnty_2
)'''    
    blog.info('process4_SALES_DECOMPOSE_02')
    
    '''
    1. 마지막 기간 가져오기
    기간집계조건에 따라 다름
    '''
    q = f'''
with
    dt_std as (   -- [vol01 261207] 단가 단위 수(100G(ML)당 = 100, 1개당 = 1) — process1
        select max(std_mult) as std_mult from temp.tmp_sales_decompose_dt_{cls_query.report_id}
    )
    , dt_price_upc as (
        select target_group, target_display_c, target_display_nm, sum(real_buy_am) / nullif(sum(buy_ct), 0) as amt_per_qnty
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        group by target_group, target_display_c, target_display_nm
    )
    , dt_price_brd as (
        select cco_pd_mnft_bra_nm1, sum(real_buy_am) / nullif(sum(buy_ct), 0) as amt_per_qnty
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        group by cco_pd_mnft_bra_nm1
    )
    , dt_section10_upc as (
        select report_id, cast('section10' as text) as section
            , cast('UPC' as text) as class
            , af_target_group as target_group 
            , af_target_display_c as target_display_c 
            , af_target_display_nm as target_display_nm
            , bf_target_group as comp_group
            , bf_target_display_c as comp_display_c
            , bf_target_display_nm as comp_display_nm
            
            , round(sum(amt_1::bigint)::float8 * max(m.std_mult) / nullif(sum(pc_qnty_1)::float8, 0), 0)::bigint as amt_per_qnty_1 -- 관심그룹 가격 [vol01 261207] 기준 수량당(100G(ML)당 또는 1개당) · 반올림
            , round(sum(amt_2::bigint)::float8 * max(m.std_mult) / nullif(sum(pc_qnty_2)::float8, 0), 0)::bigint as amt_per_qnty_2 -- 스위칭그룹 가격 [vol01 261207]
            
            , sum(amt_1::bigint) as amt_1 -- 관심그룹 판매액
            , sum(amt_2::bigint) as amt_2 -- 스위칭그룹 판매액
            , sum(amt_gap::bigint) as amt_gap

            , sum(qnty_1::bigint) as qnty_1 -- 관심그룹 판매량
            , sum(qnty_2::bigint) as qnty_2 -- 스위칭그룹 판매량
            , sum(qnty_gap::bigint) as qnty_gap

        from temp.tmp_sales_decompose_dt_sw_cst_{cls_query.report_id}
        cross join dt_std m
        where flag_switching = 1
        group by  report_id, af_target_group, af_target_display_c, af_target_display_nm
                , bf_target_group, bf_target_display_c, bf_target_display_nm
    )
    , dt_section10_brd as (
        select 
                report_id, cast('section10' as text) as section
            , cast('브랜드' as text) as class
            , af_target_group as target_group
            , af_target_display_c as target_display_c
            , af_target_display_nm as target_display_nm
            , bf_brd as comp_group
            , '' as comp_display_c
            , bf_brd as comp_display_nm

            , round(sum(amt_1::bigint)::float8 * max(m.std_mult) / nullif(sum(pc_qnty_1)::float8, 0), 0)::bigint as amt_per_qnty_1 -- 관심그룹 가격 [vol01 261207] 기준 수량당(100G(ML)당 또는 1개당) · 반올림
            , round(sum(amt_2::bigint)::float8 * max(m.std_mult) / nullif(sum(pc_qnty_2)::float8, 0), 0)::bigint as amt_per_qnty_2 -- 스위칭그룹 가격 [vol01 261207]

            , sum(amt_1::bigint) as amt_1 -- 관심그룹 판매액
            , sum(amt_2::bigint) as amt_2 -- 스위칭그룹 판매액
            , sum(amt_gap::bigint) as amt_gap

            , sum(qnty_1::bigint) as qnty_1 -- 관심그룹 판매량
            , sum(qnty_2::bigint) as qnty_2 -- 스위칭그룹 판매량
            , sum(qnty_gap::bigint) as qnty_gap

        from temp.tmp_sales_decompose_dt_sw_cst_{cls_query.report_id}
        cross join dt_std m
        where flag_switching = 1
        and bf_brd <> ''
        group by  report_id, af_target_group, af_target_display_c, af_target_display_nm, bf_brd
    )
    , dt_mnft_map as (   -- [vol01 261206] 관심그룹 · 스위칭그룹 키 → 제조사 (한 키에 여러 제조사면 이름순 마지막)
        select target_group, target_display_c, target_display_nm, max(cco_pd_mnft_enpnm) as mnft
        from temp.tmp_sales_decompose_dt_{cls_query.report_id}
        group by target_group, target_display_c, target_display_nm
    )
    , dt_section10_mnft as (
        select 
              s.report_id, cast('section10' as text) as section
            , cast('제조사' as text) as class
            , s.af_target_group as target_group
            , s.af_target_display_c as target_display_c
            , s.af_target_display_nm as target_display_nm
            , bm.mnft as comp_group
            , case when am.mnft is null or am.mnft in ('', '기타') then cast('미상' as text)   -- [vol01 261206 독립 검토] 관심그룹 제조사가 없거나 '기타'(원천 상품 마스터 — 신상품에서 확인)면 자사 · 타사를 가리지 않음
                   when bm.mnft = am.mnft then cast('자사' as text) else cast('타사' as text) end as comp_display_c
            , bm.mnft as comp_display_nm
            , round(sum(s.amt_1::bigint)::float8 * max(m.std_mult) / nullif(sum(s.pc_qnty_1)::float8, 0), 0)::bigint as amt_per_qnty_1   -- [vol01 261207] 기준 수량당 · 반올림 · 0 나누기 방지 (단품 · 브랜드 행과 같은 식)
            , round(sum(s.amt_2::bigint)::float8 * max(m.std_mult) / nullif(sum(s.pc_qnty_2)::float8, 0), 0)::bigint as amt_per_qnty_2
            , sum(s.amt_1::bigint) as amt_1   -- 주의 : 관심 이후 판매액은 출처 쌍마다 더해진 값(같은 제조사 출처 단품이 여럿이면 여러 번) — 화면 · 엑셀에서 합계로 쓰지 않음
            , sum(s.amt_2::bigint) as amt_2
            , sum(s.amt_gap::bigint) as amt_gap
            , sum(s.qnty_1::bigint) as qnty_1
            , sum(s.qnty_2::bigint) as qnty_2
            , sum(s.qnty_gap::bigint) as qnty_gap
        from temp.tmp_sales_decompose_dt_sw_cst_{cls_query.report_id} s
        inner join dt_mnft_map bm
            on s.bf_target_group = bm.target_group and s.bf_target_display_c = bm.target_display_c and s.bf_target_display_nm = bm.target_display_nm
        left join dt_mnft_map am
            on s.af_target_group = am.target_group and s.af_target_display_c = am.target_display_c and s.af_target_display_nm = am.target_display_nm
        cross join dt_std m
        where s.flag_switching = 1
        and bm.mnft is not null and bm.mnft <> ''
        group by s.report_id, s.af_target_group, s.af_target_display_c, s.af_target_display_nm, bm.mnft, am.mnft
    )
    select report_id, section, class, target_group, target_display_c, target_display_nm, comp_group, comp_display_c, comp_display_nm, amt_gap, qnty_gap, amt_per_qnty_1, amt_per_qnty_2, amt_per_qnty_gap, amt_1, amt_2, qnty_1, qnty_2
    from (
        select *, (amt_per_qnty_1 - amt_per_qnty_2) as amt_per_qnty_gap from dt_section10_upc
        union all
        select *, (amt_per_qnty_1 - amt_per_qnty_2) as amt_per_qnty_gap from dt_section10_brd
        union all
        select *, (amt_per_qnty_1 - amt_per_qnty_2) as amt_per_qnty_gap from dt_section10_mnft
        order by section, class, target_group, target_display_c, target_display_nm, amt_gap desc
    ) t1; '''
    # DM 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    # blog.info(result_query)
    redshift_set_data(result_query)

def process4_SALES_DECOMPOSE_02_insert(cls_query):
    '''
    데이터 마트를 임시테이블에 저장 후 데이터마트에 적재
    temp.tmp_sales_decompose_02_{cls_query.report_id} isnert into data_mart.sales_decompose_02
    '''
    str_dm_schema, str_table = 'data_mart', 'sales_decompose_02'
    
    prefix_query = ''
    if redshift_isExistTable(str_dm_schema, str_table) == False:
        prefix_query = f'create table {str_dm_schema}.{str_table} as'
        blog.info('create table prefix')
    else:
        prefix_query = f'''insert into {str_dm_schema}.{str_table} (
    report_id, section, class, target_group, target_display_c, target_display_nm, comp_group, comp_display_c, comp_display_nm, amt_gap, qnty_gap, amt_per_qnty_1, amt_per_qnty_2, amt_per_qnty_gap, amt_1, amt_2, qnty_1, qnty_2
)'''
    q = f'''select * from temp.tmp_sales_decompose_02_{cls_query.report_id}'''
    # DM 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    blog.info(f'redshift {str_dm_schema}.{str_table}에 적재 중...')
    redshift_set_data(result_query)

    # redshift to mysql
    redshift_to_mysql(schema = str_dm_schema, table = str_table, report_id = cls_query.report_id, target = str_table)    

def process5_SALES_DECOMPOSE_03(cls_query):
    '''
    고객 파라미터
    --------------------
    mysql 적재하지 않음
    '''
    blog.info('[PROCESS]  process3_SALES_DECOMPOSE_03')
    # str_dm_schema, str_table = 'data_mart', 'sales_decompose_03'
    str_dm_schema, str_table = 'temp', f'tmp_sales_decompose_03_{cls_query.report_id}'

    blog.info(f'redshift {str_table} table 존재 확인...')
    prefix_query = f'create table {str_dm_schema}.{str_table} (like data_mart.sales_decompose_03) ;'
    redshift_set_data(prefix_query)

    prefix_query = ''
    if redshift_isExistTable(str_dm_schema, str_table) == False:
        prefix_query = f'create table {str_dm_schema}.{str_table} as'
        blog.info('create table prefix')
    else:
        prefix_query = f'''insert into {str_dm_schema}.{str_table} (
    report_id, target_group, target_display_c, target_display_nm, section, cno
)'''
    
    q = f'''
    select distinct {cls_query.report_id} as report_id, target_group, target_display_c, target_display_nm, section, cno
    from temp.tmp_sales_decompose_cst_grp_{cls_query.report_id} 
'''
    # DM 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    # blog.info(result_query)
    redshift_set_data(result_query)

def process5_SALES_DECOMPOSE_03_insert(cls_query):
    '''
    고객 파라미터
    --------------------
    데이터 마트를 임시테이블에 저장 후 데이터마트에 적재
    temp.tmp_sales_decompose_03_{cls_query.report_id} isnert into data_mart.sales_decompose_03
    --------------------
    mysql 적재하지 않음
    '''
    str_dm_schema, str_table = 'data_mart', 'sales_decompose_03'

    prefix_query = ''
    if redshift_isExistTable(str_dm_schema, str_table) == False:
        prefix_query = f'create table {str_dm_schema}.{str_table} as'
        blog.info('create table prefix')
    else:
        prefix_query = f'''insert into {str_dm_schema}.{str_table} (
    report_id, target_group, target_display_c, target_display_nm, section, cno
)'''
        
    q = f'''select report_id, target_group, target_display_c, target_display_nm, section, cno from temp.tmp_sales_decompose_03_{cls_query.report_id}'''
    # DM 데이터 적재
    result_query = f'''{prefix_query} {q}'''
    blog.info(f'redshift {str_dm_schema}.{str_table}에 적재 중...')
    redshift_set_data(result_query)

def process6_delete_tmp(cls_query):
    blog.info('임시테이블 제거')
    q = f'''drop table temp.tmp_sales_decompose_dt_{cls_query.report_id} ;'''
    redshift_set_data(q)
    q = f'''drop table temp.tmp_sales_decompose_dt_sw_cst_{cls_query.report_id} ; '''
    redshift_set_data(q)
    q = f'''drop table temp.tmp_sales_decompose_cst_grp_{cls_query.report_id} ; '''
    redshift_set_data(q)
    q = f'''drop table temp.tmp_sales_decompose_01_{cls_query.report_id} ; '''
    redshift_set_data(q)
    q = f'''drop table temp.tmp_sales_decompose_02_{cls_query.report_id} ; '''
    redshift_set_data(q)
    q = f'''drop table temp.tmp_sales_decompose_03_{cls_query.report_id} ; '''
    redshift_set_data(q)
    q = f'''drop table temp.temp_conditions_{cls_query.report_id} ; '''
    redshift_set_data(q)

def run(json_data):
    # json data decording
    data = decodeJSONData(json_data)
    seq = QueryStmt.check_value('i', data['seq'])
    user_id = QueryStmt.check_value('s', data['user_id'])
    
    report_id = QueryStmt.check_value('i', data['seq'])
    json_cols_info = json_info.json_cols_info
    json_cst_lifestage = json_info.json_cst_lifestage
    json_table = json_info.json_table
    
    json_setting = decodeJSONData(data['settings'])
    json_report_type = QueryStmt.check_value('s', data['report_type'])
    json_rpt_info = convert_json_setting(json_setting, json_cols_info, json_cst_lifestage, json_table) # json 변환

    # ------- 셋팅값 s3 저장 버전
    # 세팅값 불러오기
    settings = MkMyData.decodeJSONData(data['settings']) # settind Dictionary
    # 쿼리입력을 위한 정보 추출
    settings_dict = MkMyData.mkMyDict(dict(settings))   
    # Settings JSON → DF
    roles = ['target', 'compare', 'filter', 'condition']
    extracted_settings = transform_json(settings_dict, roles)
    extracted_settings = pd.DataFrame(extracted_settings)

    # Redshift에 Condition 테이블 생성
    blog.info("redshift - Setting 조건 테이블 생성 중...")
    csv_file = save_csv_gzip(extracted_settings, report_id)     # 1. CSV 저장
    s3_path = upload_to_s3(csv_file, report_id)                 # 2. S3 업로드
    tmp_condition_table = f"temp.temp_conditions_{report_id}"   
    execute_redshift_copy(s3_path, tmp_condition_table)         # 3. Redshift 데이터 로드
    # ------- 

    updateReportProgress(data['seq'], 10)   # 진행 상태 업데이트
    # 쿼리용 변환
    cls_query = cls_make_query_v2(json_cols_info, json_rpt_info, json_table, ConfigDB, report_id, json_report_type)

    channel = QueryStmt.check_value('s', settings['channel'])   # 채널

    query_conditions = mk_query.generate_query_conditions(settings_dict, extracted_settings, channel, report_id)
    # 조건문 쿼리 추출
    # query_conditions = {
    #     "comp_where": where_clauses['compare'],
    #     "target_where" : where_clauses['target'],
    #     "filter_where" : where_clauses['filter'],
    #     "cus_condition_sentence" : where_clauses['condition'],
    #     "period_condition": period_condition,
    #     "period_case": period_case,
    #     "all_store_sentence": all_store_sentence,
    #     "cst_group": cst_group,
    #     "item_code": item_code,
    #     "channel_where": channel_where,
    #     "period_filter" : period_filter   # dict() - start_date_p0, end_date_p0, start_date_p1, end_date_p1, period_aggregation_standard
    # }

    process1_tmp_load_data(cls_query, query_conditions)               # 데이터 추출 
    updateReportProgress(data['seq'], 20)   # 진행 상태 업데이트

    process2_switching(cls_query)                   # 스위칭
    updateReportProgress(data['seq'], 30)   # 진행 상태 업데이트

    process6_cst_grp(cls_query, query_conditions)                     # 고객 분류
    updateReportProgress(data['seq'], 40)   # 진행 상태 업데이트

    process5_SALES_DECOMPOSE_03(cls_query)          # 고객 파라미터
    updateReportProgress(data['seq'], 50)   # 진행 상태 업데이트

    process5_SALES_DECOMPOSE_03_insert(cls_query)   # 고객 파라미터
    updateReportProgress(data['seq'], 60)   # 진행 상태 업데이트

    process3_SALES_DECOMPOSE_01(cls_query, query_conditions)          # 집계 section1~9, 11
    updateReportProgress(data['seq'], 70)   # 진행 상태 업데이트

    process3_SALES_DECOMPOSE_01_insert(cls_query)   # 집계 section1~9, 11
    updateReportProgress(data['seq'], 80)   # 진행 상태 업데이트

    process4_SALES_DECOMPOSE_02(cls_query)          # section10
    updateReportProgress(data['seq'], 90)   # 진행 상태 업데이트

    process4_SALES_DECOMPOSE_02_insert(cls_query)   # section10
    
    process6_delete_tmp(cls_query)

    updateReportStatus(data['seq'], 2)

data = sys.stdin.read()
run(data)