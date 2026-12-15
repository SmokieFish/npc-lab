"""批量跑实验：每个 (大脑, 场景, 种子) 跑一次，结果追加到 results/runs.jsonl，已跑过的自动跳过。
python experiments.py --brains utility keyword --seeds 0 1 2 3 4

每条结果带一个 rev（规则 / 大脑 / 提示词的版本号）。只有同一个 rev 下跑过的才会跳过，
改了会影响结果的代码以后把 REV 加 1，旧结果留在文件里但不会和新结果混在一起。
没有 rev 字段的旧记录算作 rev 1。"""
import argparse
import json

from brains import make
from sim import run
from world import ROOT

REV = 3          # 3：全 LLM 大脑的 drop 说明加上「只扔通知点名的那块地的粮」（rev 2 里小模型会把好粮也扔掉）
                 # 2：加 drop 动作、不吃已知有毒的粮、avoid 对水井生效、转告以聊成为准、领到粮就离开、指标补充 alive_pct / need_all
OUT = ROOT / 'results' / 'runs.jsonl'


def uses_llm(brain):
    return brain in ('hybrid', 'spread') or brain.startswith('full')


def load_runs():
    if not OUT.exists():
        return []
    with open(OUT, encoding='utf-8') as f:
        return [{'rev': 1, **json.loads(line)} for line in f if line.strip()]


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--brains', nargs='+', required=True)
    ap.add_argument('--scenarios', nargs='+', default=['dev', 'test'])
    ap.add_argument('--seeds', nargs='+', type=int, default=[0, 1, 2])
    ap.add_argument('--model', default='qwen3.5:4b')
    ap.add_argument('--force', action='store_true', help='已经跑过的也重跑')
    a = ap.parse_args()
    OUT.parent.mkdir(exist_ok=True)
    done = {(r['rev'], r['brain'], r['model'], r['scenario'], r['seed']) for r in load_runs()}
    warmed = False
    for b in a.brains:
        model = a.model if uses_llm(b) else '-'
        for sc in a.scenarios:
            for seed in a.seeds:
                if (REV, b, model, sc, seed) in done and not a.force:
                    continue
                trace, brain = [], make(b, a.model, seed)
                if uses_llm(b) and not warmed:           # 模型加载时间不算进第一局的耗时
                    brain.llm.warmup()
                    warmed = True
                res = {'rev': REV, 'brain': b, 'model': model, 'scenario': sc, 'seed': seed,
                       **run(brain, sc, seed=seed, trace=trace)}
                tag = f'{b}_{model.replace(":", "-")}_{sc}_{seed}'
                if getattr(brain, 'thoughts', None):
                    with open(OUT.parent / f'thoughts_{tag}.json', 'w', encoding='utf-8') as f:
                        json.dump(brain.thoughts, f, ensure_ascii=False, indent=0)
                print(json.dumps(res, ensure_ascii=False), flush=True)
                with open(OUT, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(res, ensure_ascii=False) + '\n')
                with open(OUT.parent / f'trace_{tag}.json', 'w', encoding='utf-8') as f:
                    json.dump(trace, f, ensure_ascii=False)
