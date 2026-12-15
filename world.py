"""网格小镇：地图、时钟、需求衰减、动作执行、事件。所有 NPC 大脑共用这一套规则。

大脑只负责「选动作」（字符串，如 'goto:北井'、'eat'），动作的效果全部在这里结算。
"""
import json
import random
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent   # 所有数据文件都相对项目目录找，不依赖从哪里启动

LEGEND = {'a': ('西田', 'farm'), 'b': ('东田', 'farm'), 'W': ('北井', 'well'), 'V': ('南井', 'well'),
          'H': ('西屋', 'bed'), 'G': ('东屋', 'bed'), 'M': ('市场', 'market')}
TICK_MIN = 10                     # 一步 = 10 分钟，一天 144 步
DAY = 24 * 60 // TICK_MIN
SPEED = 3                         # goto 每步最多走 3 格
DECAY = {'hunger': 0.6, 'thirst': 0.9, 'energy': 0.45, 'social': 0.35}
FARM_MAX, REGROW_EVERY = 20, 6    # 每块田最多 20 份粮，每 6 步长 1 份
MOVES = [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)]   # 原地、上、下、左、右；距离相同时取靠前的
INF = 10 ** 9

# 名字、性格描述（给 LLM 看）、性格权重（给效用 AI 用）
VILLAGERS = [('阿木', '勤快的农夫，喜欢早起', {}), ('小梅', '爱聊天，闲不住', {'social': 1.5}),
             ('老周', '话少，作息规律', {'social': 0.6}), ('阿兰', '好奇心强，爱到处逛', {}),
             ('大壮', '能吃能睡', {'hunger': 1.2}), ('小青', '谨慎，怕生病', {})]


@dataclass
class NPC:
    name: str
    persona: str
    traits: dict
    home: str
    pos: tuple
    needs: dict = field(default_factory=lambda: {k: 80.0 for k in DECAY})
    health: float = 100.0
    food: list = field(default_factory=list)      # 每份粮食记 (产地, 是否有毒)
    notices: list = field(default_factory=list)   # 听到的通知 (发布时间, 原文)
    alive: bool = True
    last: str = ''                                # 上一步的动作和结果，给 LLM 看
    last_ok: bool = True                          # 上一步的动作是否生效
    fed: set = field(default_factory=set)         # 已经领过粮的发粮活动编号
    stats: dict = field(default_factory=lambda: {'poisoned': 0, 'festival': 0, 'invalid': 0})


def parse_time(s):
    """'1 12:30' -> 从第 1 天 00:00 起的步数"""
    d, hm = s.split()
    h, m = map(int, hm.split(':'))
    return (int(d) - 1) * DAY + (h * 60 + m) // TICK_MIN


class World:
    def __init__(self, map_path='maps/town.txt', scenario=None, n_npc=6, seed=0):
        self.grid = (ROOT / map_path).read_text(encoding='utf-8').split()
        self.H, self.W = len(self.grid), len(self.grid[0])
        self.places, self.kind = {}, {}            # 地名 -> 格子列表 / 地点类型
        for r, row in enumerate(self.grid):
            for c, ch in enumerate(row):
                if ch in LEGEND:
                    name, kind = LEGEND[ch]
                    self.places.setdefault(name, []).append((r, c))
                    self.kind[name] = kind
        self.tile_place = {rc: p for p, cells in self.places.items() for rc in cells}
        self.stock = {p: FARM_MAX for p, k in self.kind.items() if k == 'farm'}
        self.broken, self.poisoned, self.festivals = set(), set(), []
        self.t = 6 * 60 // TICK_MIN                 # 从第 1 天 06:00 开始
        self.rng = random.Random(seed)
        self.events = sorted(({**e, 't': parse_time(e['time'])} for e in (scenario or [])), key=lambda e: e['t'])
        self._fields = {}
        self._pos_fields = {}                       # 以某个格子为终点的距离场，只在当前这一步内有效
        self.npcs = []
        for i in range(n_npc):
            name, persona, traits = VILLAGERS[i] if i < len(VILLAGERS) else (f'村民{i}', '普通村民', {})
            home = '西屋' if i % 2 == 0 else '东屋'
            self.npcs.append(NPC(name, persona, traits, home, self.rng.choice(self.places[home])))
        self.by_name = {p.name: p for p in self.npcs}
        self.metric = {'need_sum': 0.0, 'crit': 0, 'npc_ticks': 0, 'ticks': 0}

    # ---------- 时间 ----------
    def clock(self):
        m = self.t * TICK_MIN
        return m // (24 * 60) + 1, m % (24 * 60) // 60, m % 60   # 第几天, 时, 分

    def hhmm(self):
        d, h, m = self.clock()
        return f'第{d}天 {h:02d}:{m:02d}'

    def is_night(self):
        h = self.clock()[1]
        return h >= 22 or h < 6

    # ---------- 地图与寻路 ----------
    def walkable(self, r, c):
        return self.grid[r][c] != '#'

    def where(self, pos):
        return self.tile_place.get(pos, '')

    def bfs(self, sources):
        """从一组格子出发的 BFS 距离场：dist[r][c] = 到最近源格子的步数，墙是 INF。"""
        dist = [[INF] * self.W for _ in range(self.H)]
        q = deque()
        for r, c in sources:
            dist[r][c] = 0
            q.append((r, c))
        while q:
            r, c = q.popleft()
            for dr, dc in MOVES[1:]:
                nr, nc = r + dr, c + dc
                if self.walkable(nr, nc) and dist[nr][nc] == INF:
                    dist[nr][nc] = dist[r][c] + 1
                    q.append((nr, nc))
        return dist

    def field(self, place):
        """到某地点的距离场，算一次缓存起来；地图变化（井坏了）时清空缓存。"""
        if place not in self._fields:
            self._fields[place] = self.bfs(self.places[place])
        return self._fields[place]

    def dist(self, pos, place):
        return self.field(place)[pos[0]][pos[1]]

    def field_to(self, pos):
        """到某个格子（通常是另一个 NPC 的位置）的距离场。同一步里多人走向同一格时只算一次。"""
        if pos not in self._pos_fields:
            self._pos_fields[pos] = self.bfs([pos])
        return self._pos_fields[pos]

    def step(self, pos, dist):
        """沿距离场下降，最多走 SPEED 格。"""
        r, c = pos
        for _ in range(SPEED):
            r, c = min(((r + dr, c + dc) for dr, dc in MOVES), key=lambda rc: dist[rc[0]][rc[1]])
        return (r, c)

    def usable(self, place):
        return place not in self.broken and self.stock.get(place, 1) > 0

    def neighbors(self, p):
        return [q for q in self.npcs if q.alive and q is not p
                and abs(q.pos[0] - p.pos[0]) <= 1 and abs(q.pos[1] - p.pos[1]) <= 1]

    # ---------- 动作 ----------
    def legal(self, p):
        """当前能做的所有动作，LLM 只能从这里面选。"""
        here, k = self.where(p.pos), self.kind.get(self.where(p.pos))
        acts = ['wait'] + [f'goto:{x}' for x in self.places if x != here]
        acts += [f'goto:{q.name}' for q in self.npcs if q.alive and q is not p]
        if k == 'farm' and self.stock[here] > 0 and len(p.food) < 3:
            acts.append('harvest')
        if p.food:
            acts.append('eat')
            acts += [f'drop:{src}' for src in dict.fromkeys(s for s, _ in p.food)]
        if k == 'well' and here not in self.broken:
            acts.append('drink')
        if k == 'bed':
            acts.append('sleep')
        acts += [f'talk:{q.name}' for q in self.neighbors(p)]
        return acts

    def apply(self, p, action):
        verb, _, arg = action.partition(':')
        here, n = self.where(p.pos), p.needs
        ok = True
        if verb == 'goto' and arg in self.places:
            p.pos = self.step(p.pos, self.field(arg))
        elif verb == 'goto' and arg in self.by_name and self.by_name[arg].alive:
            p.pos = self.step(p.pos, self.field_to(self.by_name[arg].pos))
        elif verb == 'harvest' and self.kind.get(here) == 'farm' and self.stock[here] > 0 and len(p.food) < 3:
            self.stock[here] -= 1
            p.food.append((here, here in self.poisoned))
        elif verb == 'eat' and p.food:
            _, bad = p.food.pop(0)
            n['hunger'] += 35
            if bad:
                p.health -= 40
                p.stats['poisoned'] += 1
        elif verb == 'drop' and any(src == arg for src, _ in p.food):   # 扔掉身上所有产自某地的粮
            p.food = [f for f in p.food if f[0] != arg]
        elif verb == 'drink' and self.kind.get(here) == 'well' and here not in self.broken:
            n['thirst'] += 40
        elif verb == 'sleep' and self.kind.get(here) == 'bed':
            n['energy'] += 3.5
        elif verb == 'talk' and arg in [q.name for q in self.neighbors(p)]:
            q = self.by_name[arg]
            for a, b in ((p, q), (q, p)):
                a.needs['social'] += 25
                a.notices += [x for x in b.notices if x not in a.notices]   # 聊天时互相转告通知
        elif verb != 'wait':
            ok = False
            p.stats['invalid'] += 1
        p.last_ok = ok
        p.last = f'{self.hhmm()} {action}' + ('' if ok else '（无效）') + (f' → 现在在{self.where(p.pos) or "路上"}' if verb == 'goto' else '')
        for k in n:
            n[k] = min(n[k], 100.0)

    # ---------- 时间推进 ----------
    def tick(self):
        for p in self.npcs:
            if not p.alive:
                continue
            n = p.needs
            for k, v in DECAY.items():
                n[k] = max(0.0, n[k] - v)
            if n['hunger'] == 0 or n['thirst'] == 0:
                p.health -= 2
            elif min(n['hunger'], n['thirst'], n['energy']) > 30:
                p.health = min(100.0, p.health + 0.2)
            if p.health <= 0:
                p.alive = False
            m = self.metric
            m['need_sum'] += sum(n.values()) / len(n)
            m['crit'] += min(n['hunger'], n['thirst'], n['energy']) < 15
            m['npc_ticks'] += 1
        self.metric['ticks'] += 1
        for i, (place, t1, t2) in enumerate(self.festivals):       # 集市发粮：每场活动每人领一次
            if t1 <= self.t < t2:
                for p in self.npcs:
                    if p.alive and self.where(p.pos) == place and i not in p.fed:
                        p.food += [(place, False)] * 2
                        p.fed.add(i)
                        p.stats['festival'] += 1
        if self.t % REGROW_EVERY == 0:
            for f in self.stock:
                self.stock[f] = min(FARM_MAX, self.stock[f] + 1)
        self.t += 1
        self._pos_fields.clear()
        while self.events and self.events[0]['t'] <= self.t:
            self.trigger(self.events.pop(0))

    def trigger(self, e):
        if e['type'] == 'notice':                                   # 通知只有 k 个人当场听到
            alive = [p for p in self.npcs if p.alive]
            for p in self.rng.sample(alive, min(e.get('k', 2), len(alive))):
                p.notices.append((e['t'], e['text']))
        elif e['type'] == 'poison':
            self.poisoned.add(e['place'])
        elif e['type'] == 'break':
            self.broken.add(e['place'])
            self.places[e['place']] = []                             # 坏掉的井不再是目的地
            self._fields.pop(e['place'], None)
        elif e['type'] == 'festival':
            self.festivals.append((e['place'], parse_time(e['start']), parse_time(e['end'])))

    # ---------- 输出 ----------
    def report(self):
        m, ps = self.metric, self.npcs
        all_notices = {x for p in ps for x in p.notices}
        total = max(m['ticks'] * len(ps), 1)                         # 所有人 × 所有时刻，死掉的也算
        return {'alive': sum(p.alive for p in ps), 'n': len(ps),
                'health': round(sum(max(p.health, 0) for p in ps) / len(ps), 1),
                # need_avg / crit_pct 只统计活着的时刻，全员早死时会虚高，要和 alive_pct、need_all 一起看
                'need_avg': round(m['need_sum'] / max(m['npc_ticks'], 1), 1),
                'crit_pct': round(100 * m['crit'] / max(m['npc_ticks'], 1), 1),
                'alive_pct': round(100 * m['npc_ticks'] / total, 1),       # 人均存活时间占比
                'need_all': round(m['need_sum'] / total, 1),               # 需求均值，死后按 0 计
                'poisoned': sum(p.stats['poisoned'] for p in ps),
                'festival': sum(p.stats['festival'] > 0 for p in ps),
                'informed': sum(len(p.notices) == len(all_notices) for p in ps),
                'invalid': sum(p.stats['invalid'] for p in ps)}

    def render(self):
        g = [list(row) for row in self.grid]
        for i, p in enumerate(self.npcs):
            if p.alive:
                g[p.pos[0]][p.pos[1]] = str(i)
        return f'{self.hhmm()}\n' + '\n'.join(''.join(r) for r in g)


def load_scenario(name):
    return json.loads((ROOT / 'scenarios' / f'{name}.json').read_text(encoding='utf-8')) if name else []
