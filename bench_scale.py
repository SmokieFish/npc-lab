"""第 4 步：规模测试。① 校验向量化版本和对象版本结果逐位一致；② 比较不同 NPC 数量下每步耗时。
python bench_scale.py            校验 60 和 600 个 NPC，再测速
python bench_scale.py --check    只校验"""
import sys
import time

import numpy as np

from brains.utility import UtilityBrain
from fast_sim import FastTown
from world import World


def oop_steps(w, brain, ticks):
    for _ in range(ticks):
        alive = [p for p in w.npcs if p.alive]
        for p, a in zip(alive, brain.decide_all(alive, w)):
            w.apply(p, a)
        w.tick()


def check(n=60, ticks=288):
    w, f = World(n_npc=n, seed=1), FastTown(n, seed=1)
    b = UtilityBrain(social=False)
    for t in range(ticks):
        oop_steps(w, b, 1)
        f.step()
        pos = np.array([p.pos for p in w.npcs])
        same = (np.array_equal(pos[:, 0], f.r) and np.array_equal(pos[:, 1], f.c)
                and np.array_equal([p.needs['hunger'] for p in w.npcs], f.hunger)
                and np.array_equal([p.needs['thirst'] for p in w.npcs], f.thirst)
                and np.array_equal([p.needs['energy'] for p in w.npcs], f.energy)
                and np.array_equal([p.alive for p in w.npcs], f.alive)
                and np.array_equal([p.health for p in w.npcs], f.health)
                and np.array_equal([len(p.food) for p in w.npcs], f.food))
        if not same:
            return f'第 {t} 步开始不一致'
    return f'{n} 个 NPC、{ticks} 步完全一致（位置、饱腹、水分、体力、血量、粮食、存活），存活 {f.alive.sum()}'


def timeit(fn, ticks):
    t0 = time.perf_counter()
    for _ in range(ticks):
        fn()
    return (time.perf_counter() - t0) / ticks * 1000


if __name__ == '__main__':
    for n in (60, 600):
        print(check(n), flush=True)
    if '--check' in sys.argv:
        sys.exit()
    print(f'{"NPC 数":>8} {"对象版 ms/步":>12} {"numpy 版 ms/步":>14} {"加速":>6}')
    for n in [6, 60, 600, 6000, 60000, 600000]:
        f = FastTown(n)
        fast = timeit(f.step, 20)
        if n <= 60000:
            w, b = World(n_npc=n), UtilityBrain(social=False)
            slow = timeit(lambda: oop_steps(w, b, 1), max(2, 2000 // n))
        else:
            slow = float('nan')
        print(f'{n:>8} {slow:>12.2f} {fast:>14.2f} {slow / fast:>6.1f}x', flush=True)
