# 조회 조건 문항 세트 md → 자동 채점용 json (md 가 정본, json 은 md 에서 만든 것)
import json, re, sys
src, dst = sys.argv[1], sys.argv[2]
lines = open(src, encoding='utf-8').read().split('\n')
def cells(l): return [c.strip() for c in l.strip().strip('|').split('|')]
out = {'source': src.split('/')[-1], 'note': 'md 가 정본 — 이 json 은 md 표에서 만든 것. 판정 칸 값은 사람이 읽는 글(조건 · \'또는\' 포함)이라 채점 스크립트는 칸별 규칙으로 비교', 'A': [], 'B': [], 'C': []}
sec = None
for l in lines:
    if l.startswith('## 표 A'): sec = 'A'; continue
    if l.startswith('## 표 B'): sec = 'B'; continue
    if l.startswith('## 표 C'): sec = 'C'; continue
    if l.startswith('## '): sec = None; continue
    if not sec or not l.startswith('| ') or l.startswith('| #') or l.startswith('| 문항') or set(l.replace('|','').strip()) <= set('-'): continue
    c = cells(l)
    if sec == 'A':
        q = c[2]; prev = None
        m = re.match(r'\(앞: (.+?)\)\s*(.+)', q)
        if m: prev, q = m.group(1), m.group(2)
        out['A'].append(dict(id=c[0], report=c[1], question=q, previous_question=prev, interest_group=c[3], period=c[4], metric=c[5], filter=c[6], sum=c[7], follow=c[8], action=c[9], answer=c[10], focus=c[11]))
    elif sec == 'B':
        out['B'].append(dict(id=c[0], base=c[1], question=c[2], difference=c[3]))
    elif sec == 'C':
        out['C'].append(dict(id=c[0], report=c[1], interest_group=c[2], period=c[3], metric=c[4], sum=c[5], action=c[6], focus=c[7] if len(c) > 7 else ''))
json.dump(out, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(len(out['A']), len(out['B']), len(out['C']))
