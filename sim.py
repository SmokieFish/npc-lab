"""跑一次模拟：python sim.py --brain utility --scenario dev --seed 0 [--show 12]"""
import argparse
import json
import time

from brains import make
from world import DAY, World, load_scenario


def run(brain, scenario='dev', n=6, seed=0, days=2, show=0, trace=None):
    w = World('maps/town.txt', load_scenario(scenario), n, seed)
    t0 = time.perf_counter()
    for _ in range(days * DAY):
        alive = [p for p in w.npcs if p.alive]
        for p, a in zip(alive, brain.decide_all(alive, w)):   # 先全部决策，再依次结算
            w.apply(p, a)
        if trace is not None:
            trace.append({'t': w.t, 'npcs': [[p.pos[0], p.pos[1], p.alive, p.last] for p in w.npcs]})
        w.tick()
        if show and w.t % show == 0:
            print(w.render(), '\n', [(p.name, {k: int(v) for k, v in p.needs.items()}, int(p.health)) for p in w.npcs])
    return {**w.report(), 'seconds': round(time.perf_counter() - t0, 2), **brain.stats()}


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--brain', default='utility')
    ap.add_argument('--scenario', default='dev')
    ap.add_argument('--model', default='qwen3.5:4b')
    ap.add_argument('--n', type=int, default=6)
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--days', type=int, default=2)
    ap.add_argument('--show', type=int, default=0, help='每隔多少步打印一次地图')
    a = ap.parse_args()
    res = run(make(a.brain, a.model, a.seed), a.scenario, a.n, a.seed, a.days, a.show)
    print(json.dumps({'brain': a.brain, 'scenario': a.scenario, 'seed': a.seed, **res}, ensure_ascii=False))
