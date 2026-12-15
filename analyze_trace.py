"""看一局里每个 NPC 做了什么、什么时候死的：python analyze_trace.py results/trace_xxx.json"""
import json
import sys
from collections import Counter

from world import VILLAGERS

T = json.load(open(sys.argv[1], encoding='utf-8'))
for j, (name, _, _) in enumerate(VILLAGERS[:len(T[0]['npcs'])]):
    acts, death = Counter(), None
    for f in T:
        r, c, alive, last = f['npcs'][j]
        if not alive:
            death = death or f['t']
            continue
        parts = last.split(' ')                      # '第1天 08:00 goto:东田 → 现在在路上'
        if len(parts) > 2:
            acts[parts[2].split('（')[0]] += 1
    print(f'{name} {"死于第 %d 步" % death if death else "存活"}：' + '，'.join(f'{a} {k}' for a, k in acts.most_common(8)))
