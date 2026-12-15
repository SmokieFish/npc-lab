"""底层技能：大脑决定「做什么」，技能决定「怎么做」，返回这一步的原子动作。"""


def nearest(w, pos, kind, avoid=()):
    """最近的、能用的某类地点（农田要有存粮、井不能坏）。距离相同取地图上先出现的。"""
    cands = [x for x, k in w.kind.items() if k == kind and x not in avoid and w.places[x] and w.usable(x)]
    return min(cands, key=lambda x: w.dist(pos, x), default=None)


def bad_food(p, avoid=()):
    """身上第一份来自「不该去」地点的粮的产地；没有就返回 None。"""
    return next((src for src, _ in p.food if src in avoid), None)


def get_food(w, p, avoid=()):
    """饿了：有粮就吃，没粮就去最近的田收。知道某块田有问题后，先把那里收来的粮扔掉。"""
    bad = bad_food(p, avoid)
    if bad:
        return f'drop:{bad}'
    return 'eat' if p.food else stock_food(w, p, avoid)


def stock_food(w, p, avoid=()):
    """备粮：在田里就收，不在就去最近的田。"""
    here = w.where(p.pos)
    if w.kind.get(here) == 'farm' and here not in avoid and w.stock[here] > 0 and len(p.food) < 3:
        return 'harvest'
    farm = nearest(w, p.pos, 'farm', avoid)
    return f'goto:{farm}' if farm else 'wait'


def get_water(w, p, avoid=()):
    """渴了：去最近的、没被通知点名的井。所有井都被点名时渴死更糟，退回去用任意一口能用的井。"""
    if not nearest(w, p.pos, 'well', avoid):
        avoid = ()
    here = w.where(p.pos)
    if w.kind.get(here) == 'well' and here not in w.broken and here not in avoid:
        return 'drink'
    well = nearest(w, p.pos, 'well', avoid)
    return f'goto:{well}' if well else 'wait'


def go_sleep(w, p):
    return 'sleep' if w.where(p.pos) == p.home else f'goto:{p.home}'


def socialize(w, p, only=None):
    """找人聊天；only 给定时只找这些人。身边有就聊，没有就走向最近的那个。"""
    near = [q for q in w.neighbors(p) if only is None or q.name in only]
    if near:
        return f'talk:{near[0].name}'
    others = [q for q in w.npcs if q.alive and q is not p and (only is None or q.name in only)]
    if not others:
        return 'wait'
    d = w.field_to(p.pos)                              # 按实际路程选最近的人，隔着墙的不算近
    q = min(others, key=lambda q: d[q.pos[0]][q.pos[1]])
    return f'goto:{q.name}'


def go_to(w, p, place):
    return 'wait' if w.where(p.pos) == place else f'goto:{place}'
