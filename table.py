"""汇总 results/runs.jsonl：每个 (大脑, 模型, 场景) 取各种子的平均值，存活人数另给出最少–最多。
python table.py            只看最新 rev 的结果
python table.py --rev 1    看某个旧版本
python table.py --rev all  全部版本放在一张表里（多一列 rev）"""
import argparse
import sys
from collections import defaultdict

from experiments import load_runs

COLS = [('alive', '存活/6'), ('alive_pct', '存活时间%'), ('health', '平均血量'), ('need_avg', '需求均值(活)'),
        ('need_all', '需求均值(全)'), ('crit_pct', '危急%'), ('poisoned', '吃毒粮'), ('festival', '领到粮'),
        ('informed', '全知情'), ('invalid', '无效动作'), ('calls', 'LLM 调用'), ('cache_hits', '缓存命中'),
        ('seconds', '耗时 s')]
ORDER = ['random', 'fsm', 'utility', 'keyword', 'hybrid', 'spread', 'full+plain', 'full+plain+commit', 'full+think',
         'full+think+commit']


def fmt(v):
    return '—' if v is None else f'{v:.1f}' if v % 1 else f'{v:.0f}'


def mean(rs, k):
    vals = [r[k] for r in rs if k in r]          # 旧版本没有的指标显示 —，不当成 0
    return sum(vals) / len(vals) if vals else (0 if k in ('calls', 'cache_hits') else None)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--rev', default='latest')
    a = ap.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')     # Windows 控制台默认 GBK，重定向到文件时统一成 UTF-8
    runs = load_runs()
    if not runs:
        sys.exit('results/runs.jsonl 里还没有结果，先跑 experiments.py')
    if a.rev != 'all':
        rev = max(r['rev'] for r in runs) if a.rev == 'latest' else int(a.rev)
        runs = [r for r in runs if r['rev'] == rev]
    groups = defaultdict(list)
    for r in runs:
        groups[(r['rev'], r['scenario'], r['brain'], r['model'])].append(r)
    head = (['rev'] if a.rev == 'all' else []) + ['场景', '大脑', '种子数'] + [c for _, c in COLS]
    print('| ' + ' | '.join(head) + ' |')
    print('|' + '---|' * len(head))
    for key in sorted(groups, key=lambda k: (k[0], k[1], ORDER.index(k[2]) if k[2] in ORDER else 99, k[2], k[3])):
        rev, scenario, brain, model = key
        rs = groups[key]
        cells = [fmt(mean(rs, k)) for k, _ in COLS]
        lo, hi = min(r['alive'] for r in rs), max(r['alive'] for r in rs)
        if lo != hi:
            cells[0] += f'（{lo}–{hi}）'
        name = brain + ('' if model == '-' else f'({model.split(":")[-1]})')
        print('| ' + ' | '.join(([str(rev)] if a.rev == 'all' else []) + [scenario, name, str(len(rs))] + cells) + ' |')
