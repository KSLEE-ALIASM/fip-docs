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
신상품 성과분해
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
select real_buy_am, buy_ct, cno, rct_seq

    , comp.comp_group
    , comp.comp_display_c
    , comp.comp_display_nm
    , case when flag_target_group = 1 then target.target_group else target_key end as target_group  
    , case when flag_target_group = 1 then target.target_display_c else _target_display_c end as target_display_c
    , case when flag_target_group = 1 then target.target_display_nm else _target_display_nm end as target_display_nm

    , flag_target_group, period_group, cco_pd_mnft_bra_nm1
from (
    select real_buy_am, buy_ct, cno, rct_seq
        , {cls_query.col_comp_group} as comp_key
        , {cls_query.col_target_group} as target_key
        , case when {cls_query.col_target_group} in ({cls_query.str_q_target_list}) then 1 else 0 end as flag_target_group
        , {query_conditions['period_case']} AS period_group
        , cco_pd_mnft_bra_nm1
        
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
            , case
                when af_qnty_1 > bf_qnty_1 then 'A'
                when af_qnty_1 = bf_qnty_1 then 'R'
                when af_qnty_1 < bf_qnty_1 then 'B'
            end as prd1_gb
            , case
                when af_qnty_2 > bf_qnty_2 then 'A'
                when af_qnty_2 = bf_qnty_2 then 'R'
                when af_qnty_2 < bf_qnty_2 then 'B'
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
            and a_gb = 'GAIN_CROSS'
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
    dt_price_upc as (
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
            
            , sum(amt_1::bigint) / sum(qnty_1::bigint) as amt_per_qnty_1 -- 관심그룹 가격
            , sum(amt_2::bigint) / sum(qnty_2::bigint) as amt_per_qnty_2 -- 스위칭그룹 가격
            
            , sum(amt_1::bigint) as amt_1 -- 관심그룹 판매액
            , sum(amt_2::bigint) as amt_2 -- 스위칭그룹 판매액
            , sum(amt_gap::bigint) as amt_gap

            , sum(qnty_1::bigint) as qnty_1 -- 관심그룹 판매량
            , sum(qnty_2::bigint) as qnty_2 -- 스위칭그룹 판매량
            , sum(qnty_gap::bigint) as qnty_gap

        from temp.tmp_sales_decompose_dt_sw_cst_{cls_query.report_id}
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

            , sum(amt_1::bigint) / sum(qnty_1::bigint) as amt_per_qnty_1 -- 관심그룹 가격
            , sum(amt_2::bigint) / sum(qnty_2::bigint) as amt_per_qnty_2 -- 스위칭그룹 가격

            , sum(amt_1::bigint) as amt_1 -- 관심그룹 판매액
            , sum(amt_2::bigint) as amt_2 -- 스위칭그룹 판매액
            , sum(amt_gap::bigint) as amt_gap

            , sum(qnty_1::bigint) as qnty_1 -- 관심그룹 판매량
            , sum(qnty_2::bigint) as qnty_2 -- 스위칭그룹 판매량
            , sum(qnty_gap::bigint) as qnty_gap

        from temp.tmp_sales_decompose_dt_sw_cst_{cls_query.report_id}
        where flag_switching = 1
        and bf_brd <> ''
        group by  report_id, af_target_group, af_target_display_c, af_target_display_nm, bf_brd
    )
    select report_id, section, class, target_group, target_display_c, target_display_nm, comp_group, comp_display_c, comp_display_nm, amt_gap, qnty_gap, amt_per_qnty_1, amt_per_qnty_2, amt_per_qnty_gap, amt_1, amt_2, qnty_1, qnty_2
    from (
        select *, (amt_per_qnty_1 - amt_per_qnty_2) as amt_per_qnty_gap from dt_section10_upc
        union all
        select *, (amt_per_qnty_1 - amt_per_qnty_2) as amt_per_qnty_gap from dt_section10_brd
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