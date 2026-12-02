import re, sys, json
# 결정 8 끄는 조건 ② (LLM 없이 낱말 규칙) — 시제품
SIGNAL_BASE = re.compile(r'(결과|분석|데이터|리포트)\s*(를|을)?\s*(기반\s*으로|바탕\s*으로|토대\s*로)|분석\s*결과(로|에서|를\s*보고)|결과\s*기반')
SIGNAL_ASK  = re.compile(r'정리|개선|방안|제안|전략|시사점|대응')
# 단일 시점: 한 달 · 한 주
SINGLE = re.compile(r'(\d{2,4}\s*년\s*)?\d{1,2}\s*월(?!\s*(부터|~|-|–|에서\s*\d))|지난\s*달|지난달|전월(?!\s*대비)|이번\s*달|이달|당월|(?<!월\s)(?<!월)\d{1,2}\s*주\s*차|지난\s*주|이번\s*주')
# 범위 · 여러 시점 표현
RANGE = re.compile(r'최근\s*\d+\s*(개월|주|년)|\d+\s*월\s*(부터|~|-|–)|부터|까지|~|올해|금년|작년|전년|상반기|하반기|분기|연간|YTD|MAT|누적|기간별|연말|연초')
CAUSE = re.compile(r'원인|왜|이유|요인|때문')
TREND = re.compile(r'추이|추세|트렌드|흐름|월별|주별|일별|비교|대비|변화|증감|성장률|기간\s*값|월간|주간')

def periods(q):
    return [m.group(0) for m in SINGLE.finditer(q)]

def judge(q):
    """반환: (켬여부, 이유)"""
    sig = bool(SIGNAL_BASE.search(q)) and bool(SIGNAL_ASK.search(q))
    if not sig:
        return True, '신호 낱말 없음'
    if CAUSE.search(q):
        return True, '원인 질문: ' + CAUSE.search(q).group(0)
    if RANGE.search(q):
        return True, '범위 · 여러 시점 표현: ' + RANGE.search(q).group(0)
    ps = periods(q)
    if len(ps) != 1:
        return True, f'단일 기간 표현 {len(ps)}개'
    if TREND.search(q):
        return True, '추이 · 비교 요청: ' + TREND.search(q).group(0)
    return False, f'끔(신호 + 한 시점 {ps[0]!r} + 추이 · 비교 없음)'

if __name__ == '__main__':
    rows=[]
    for line in open(sys.argv[1], encoding='utf-8'):
        m = re.match(r'^\| ((?:ON|OFF)\d+) \| (.*) \| (\S+) \| (\S+) \|$', line.strip())
        if m: rows.append(m.groups())
    ok=0; bad=[]
    for i,q,ai,h in rows:
        on, why = judge(q)
        want = (h == '필요')
        if on == want: ok+=1
        else: bad.append((i,q,h,why))
        print(f"{i}\t{'켬' if on else '끔'}\t{h}\t{why}")
    print(f"\n일치 {ok}/{len(rows)} · 켬 {sum(1 for i,q,a,h in rows if judge(q)[0])} · 끔 {sum(1 for i,q,a,h in rows if not judge(q)[0])}")
    for b in bad: print('불일치', b)
