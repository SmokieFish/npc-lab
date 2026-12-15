"""第 3 步：效用 AI。给每个目标打分，选分最高的；当前目标有惯性加分，避免来回摇摆。

子类可以重写 understand()，把听到的通知变成结构化规则：
    {'avoid': {'西田'}, 'events': [('市场', 开始步, 结束步)]}
"""
from .simple import Brain
from .skills import bad_food, get_food, stock_food, get_water, go_sleep, go_to, socialize


def urgency(x):
    """需求值 0–100 → 紧迫度 0–1，越低越急，二次曲线让「快见底」时分数陡增。"""
    return (1 - x / 100) ** 2


class UtilityBrain(Brain):
    name = 'utility'

    def __init__(self, social=True, inertia=0.25, spread=False):
        self.social, self.inertia, self.spread = social, inertia, spread
        self.told = {}       # NPC 名 -> 学到规则后已经转告过的人（spread=True 时用）
        self.pending = {}    # NPC 名 -> 上一步想找谁聊天（要等结算后才知道聊没聊成）
        self.recent = {}     # NPC 名 -> 上次学习之后成功聊过的人（聊过就互相知道对方的全部通知）
        self.goal = {}       # NPC 名 -> 当前目标
        self.rules = {}      # NPC 名 -> {'avoid': set, 'events': list}
        self.learned = {}    # NPC 名 -> 已处理的通知数
        self.fest0 = {}      # (NPC 名, 活动) -> 活动开始时已领过几次粮
        self.done = {}       # NPC 名 -> 已经领到粮、不用再去的活动

    def understand(self, t_posted, text, w):
        return None          # 纯效用 AI 看不懂文字通知

    def settle(self, npcs):
        """上一步的聊天如果真的成了，双方才算互相转告过。选了 talk 但对方先走开的不算。"""
        for p in npcs:
            q = self.pending.pop(p.name, None)
            if q and p.last_ok:
                self.recent.setdefault(p.name, set()).add(q)
                self.recent.setdefault(q, set()).add(p.name)

    def learn(self, p, w):
        r = self.rules.setdefault(p.name, {'avoid': set(), 'events': []})
        fresh = False
        for t_posted, text in p.notices[self.learned.get(p.name, 0):]:
            got = self.understand(t_posted, text, w)
            if got and (got['avoid'] or got['events']):
                r['avoid'] |= set(got['avoid'])
                r['events'] += [e for e in got['events'] if e not in r['events']]
                fresh = True
        self.learned[p.name] = len(p.notices)
        recent = self.recent.pop(p.name, set())
        if fresh:
            self.told[p.name] = set(recent)        # 有了新消息，重新挨个转告；刚聊过的人已经知道了
        elif p.name in self.told:
            self.told[p.name] |= recent
        for ev in r['events']:                     # 领到粮的活动记下来，不再占着市场干等
            place, t1, t2 = ev
            if t1 - 3 <= w.t < t2:
                base = self.fest0.setdefault((p.name, ev), p.stats['festival'])
                if p.stats['festival'] > base:
                    self.done.setdefault(p.name, set()).add(ev)
        return r

    def untold(self, p, w):
        return {q.name for q in w.npcs if q.alive and q is not p} - self.told.get(p.name, set())

    def scores(self, p, w, rules):
        n, tr = p.needs, p.traits
        s = {'food': urgency(n['hunger']) * tr.get('hunger', 1),
             'stock': 0 if w.is_night() else 0.06 * (2 - len(p.food)),     # 闲时备 2 份粮
             'water': urgency(n['thirst']) * 1.1,
             'sleep': urgency(n['energy']) * 0.9 + (0.4 if w.is_night() else 0),
             'idle': 0.05}
        if self.social:
            s['social'] = urgency(n['social']) * 0.7 * tr.get('social', 1)
        for ev in rules['events']:
            place, t1, t2 = ev
            if t1 - 3 <= w.t < t2 and ev not in self.done.get(p.name, ()):   # 提前半小时出发
                s['event:' + place] = 0.6
        if self.spread and p.name in self.told and not w.is_night() and self.untold(p, w):
            s['tell'] = 0.3                        # 主动去提醒还不知道的人
        g = self.goal.get(p.name)
        if g in s:
            s[g] *= 1 + self.inertia      # 乘法惯性：目标完成、分数归零时惯性也跟着消失
        return s

    def decide_all(self, npcs, w):
        self.settle(npcs)                 # 先统一核对上一步的聊天结果，再开始这一步的决策
        return [self.decide(p, w) for p in npcs]

    def decide(self, p, w):
        rules = self.learn(p, w)
        bad = bad_food(p, rules['avoid'])
        if bad:                           # 刚知道某块田有问题：先把身上那里的粮扔掉，免得之后误吃
            return f'drop:{bad}'
        s = self.scores(p, w, rules)
        g = max(s, key=s.get)
        self.goal[p.name] = g
        if g == 'food':
            return get_food(w, p, rules['avoid'])
        if g == 'stock':
            return stock_food(w, p, rules['avoid'])
        if g == 'water':
            return get_water(w, p, rules['avoid'])
        if g == 'sleep':
            return go_sleep(w, p)
        if g in ('social', 'tell'):
            a = socialize(w, p, self.untold(p, w) if g == 'tell' else None)
            if a.startswith('talk:'):
                self.pending[p.name] = a[5:]
            return a
        if g.startswith('event:'):
            return go_to(w, p, g[6:])
        return 'wait'
