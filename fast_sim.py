"""第 4 步：向量化版本。把「效用 AI + 世界规则」（不含社交和事件）改写成 numpy 数组运算，
一次算完所有 NPC。结构从「每个 NPC 一个对象」（AoS）改成「每个属性一个数组」（SoA）。

和 world.py + UtilityBrain(social=False) 的结果逐位一致，用 bench_scale.py 校验。
注意：这里没有通知、事件、社交和 avoid 规则，只覆盖「日常起居」这一部分。"""
import numpy as np

from world import DECAY, FARM_MAX, INF, MOVES, REGROW_EVERY, SPEED, World

FOOD, STOCK, WATER, SLEEP, IDLE = range(5)        # 目标编号，顺序和 UtilityBrain.scores 的字典顺序一致


class FastTown:
    def __init__(self, n, seed=0, inertia=0.25):
        w = World(n_npc=n, seed=seed)              # 借用 World 读地图、放 NPC，保证初始状态相同
        self.w, self.inertia = w, inertia
        self.names = list(w.kind)                  # 地点编号 = World 里地点出现的顺序
        self.F = np.array([w.field(x) for x in self.names], dtype=np.int64)   # (地点数, H, W) 距离场
        self.place_at = np.full((w.H, w.W), -1)
        for (r, c), x in w.tile_place.items():
            self.place_at[r, c] = self.names.index(x)
        kind = np.array([w.kind[x] for x in self.names])
        self.farms, self.wells = np.where(kind == 'farm')[0], np.where(kind == 'well')[0]
        self.stock = np.full(len(self.names), FARM_MAX)
        ps = w.npcs
        self.r = np.array([p.pos[0] for p in ps])
        self.c = np.array([p.pos[1] for p in ps])
        self.home = np.array([self.names.index(p.home) for p in ps])
        self.hw = np.array([p.traits.get('hunger', 1) for p in ps], dtype=float)
        self.hunger, self.thirst, self.energy = (np.full(n, 80.0) for _ in range(3))
        self.health = np.full(n, 100.0)
        self.food = np.zeros(n, dtype=int)
        self.alive = np.ones(n, dtype=bool)
        self.goal = np.full(n, -1)
        self.t = w.t

    def nearest(self, cands, ok):
        """每个 NPC 到候选地点的距离取最小；ok 为 False 的地点不算。返回地点编号。"""
        d = self.F[cands][:, self.r, self.c]                # (候选数, N)
        d = np.where(ok[:, None], d, INF)
        return cands[np.argmin(d, axis=0)]

    def step(self):
        n, idx = len(self.r), np.arange(len(self.r))
        here = self.place_at[self.r, self.c]
        night = self.w.clock()[1] >= 22 or self.w.clock()[1] < 6
        # ---- 决策：打分、惯性、取最大 ----
        u = lambda x: (1 - x / 100) ** 2
        S = np.stack([u(self.hunger) * self.hw, np.zeros(n) if night else 0.06 * (2 - self.food),
                      u(self.thirst) * 1.1, u(self.energy) * 0.9 + (0.4 if night else 0), np.full(n, 0.05)], axis=1)
        has_goal = self.goal >= 0
        S[idx[has_goal], self.goal[has_goal]] *= 1 + self.inertia
        g = np.argmax(S, axis=1)
        self.goal = np.where(self.alive, g, self.goal)
        # ---- 把目标翻译成动作：0 等待 1 走 2 收 3 吃 4 喝 5 睡 ----
        act, target = np.zeros(n, dtype=int), np.zeros(n, dtype=int)
        at_farm = np.isin(here, self.farms) & (self.stock[np.maximum(here, 0)] > 0) & (self.food < 3)
        wants_food = (g == STOCK) | ((g == FOOD) & (self.food == 0))
        act[wants_food & at_farm] = 2
        go = wants_food & ~at_farm
        has_stock = self.stock[self.farms] > 0
        go &= has_stock.any()                                 # 所有田都空了就原地等
        act[go], target[go] = 1, self.nearest(self.farms, has_stock)[go]
        act[(g == FOOD) & (self.food > 0)] = 3
        at_well = np.isin(here, self.wells)
        act[(g == WATER) & at_well] = 4
        go = (g == WATER) & ~at_well
        act[go], target[go] = 1, self.nearest(self.wells, np.ones(len(self.wells), bool))[go]
        at_home = here == self.home
        act[(g == SLEEP) & at_home] = 5
        go = (g == SLEEP) & ~at_home
        act[go], target[go] = 1, self.home[go]
        act[~self.alive] = 0
        # ---- 结算 ----
        mv = act == 1
        for _ in range(SPEED):                                # 沿距离场下降，平局取 MOVES 里靠前的
            vals = np.stack([self.F[target, self.r + dr, self.c + dc] for dr, dc in MOVES])
            k = np.argmin(vals, axis=0)
            dr, dc = np.array(MOVES)[k].T
            self.r, self.c = np.where(mv, self.r + dr, self.r), np.where(mv, self.c + dc, self.c)
        for f in self.farms:                                  # 收粮会抢同一块田：按 NPC 编号先到先得
            who = np.where((act == 2) & (here == f))[0][:self.stock[f]]
            self.food[who] += 1
            self.stock[f] -= len(who)
        eat = act == 3
        self.food -= eat
        self.hunger = np.where(eat, np.minimum(self.hunger + 35, 100.0), self.hunger)
        self.thirst = np.where(act == 4, np.minimum(self.thirst + 40, 100.0), self.thirst)
        self.energy = np.where(act == 5, np.minimum(self.energy + 3.5, 100.0), self.energy)
        # ---- 时间推进（和 World.tick 相同）----
        a = self.alive
        for name in ('hunger', 'thirst', 'energy'):
            setattr(self, name, np.where(a, np.maximum(0.0, getattr(self, name) - DECAY[name]), getattr(self, name)))
        starving = (self.hunger == 0) | (self.thirst == 0)
        fine = np.minimum(np.minimum(self.hunger, self.thirst), self.energy) > 30
        self.health = np.where(a & starving, self.health - 2,
                               np.where(a & fine, np.minimum(100.0, self.health + 0.2), self.health))
        self.alive = a & (self.health > 0)
        if self.t % REGROW_EVERY == 0:
            self.stock[self.farms] = np.minimum(FARM_MAX, self.stock[self.farms] + 1)
        self.t += 1
        self.w.t = self.t
