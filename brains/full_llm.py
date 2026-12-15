"""第 7 步：全部接入 LLM。每个 NPC 每一步都问一次 LLM，从合法动作里选一个。
走路仍用 goto 原语（BFS 寻路），其余决策全交给 LLM。同一步里各 NPC 的请求并发发出。

改进开关（第 7 步里逐个试出来的）：
- menu：'plain' 只列动作名（第一版）；'described' 每个动作后面写清楚效果和步数。
- think：先让 LLM 写一句分析（thought），再给动作。
- commit：选了 goto:地点 以后一直走到为止，路上不再问 LLM。"""
from concurrent.futures import ThreadPoolExecutor

from world import SPEED, TICK_MIN
from .simple import Brain

SYSTEM = """你在扮演模拟小镇里的一个村民，每一步（10 分钟）选一个动作。只输出 JSON。
规则：
- 饱腹、水分、体力、社交都是 0–100，越高越好，会随时间下降。饱腹或水分降到 0 会掉血，血量 0 就死了。
- harvest：在农田收 1 份粮（最多带 3 份）。eat：吃 1 份粮，饱腹 +35；有毒的粮吃了掉 40 血。
- drink：在水井喝水，水分 +40。sleep：在西屋或东屋睡觉，体力 +3.5。
- drop:地点：扔掉身上所有产自该地点的粮。只有通知明确说「这个地点」的粮有问题时才扔；别的地点产的粮是安全的，留着吃。
- talk:某人：和身边的人聊天，社交 +25，并互相转告听到的通知。
- goto:地点 或 goto:某人：朝目标走，每步最多 3 格。wait：原地不动。
- 晚上 22:00 到早上 6:00 应该回家睡觉。"""
PRIORITY = '\n- 先照顾数值最低、最危险的需求；性格只决定需求都满足时喜欢做什么。'   # 第 7 步加的

USER = """你是{name}，{persona}，家在{home}。
现在：{time}{night}
状态：血量 {health:.0f}，饱腹 {hunger:.0f}，水分 {thirst:.0f}，体力 {energy:.0f}，社交 {social:.0f}
带着的粮食：{food}
位置：{here}；身边的人：{near}
{dists}听到的通知：
{notices}
最近的动作：
{history}
{acts}"""


def describe(a, p, w):
    """把动作名翻译成带效果的中文说明，小模型才知道 drink 就是「在这里喝水」。"""
    verb, _, arg = a.partition(':')
    if verb == 'goto' and arg in w.places:
        return f'走去{arg}（坏了，不能用）' if not w.places[arg] else f'走去{arg}（约 {-(-w.dist(p.pos, arg) // SPEED)} 步）'
    if verb == 'eat':
        return f'吃 1 份粮（产自{p.food[0][0]}），饱腹 +35'
    if verb == 'drop':
        return f'扔掉身上产自{arg}的粮（{sum(src == arg for src, _ in p.food)} 份）；只有通知说{arg}的粮有问题才该扔'
    return {'goto': f'走向{arg}', 'talk': f'和{arg}聊天，社交 +25，互相转告通知', 'wait': '原地不动',
            'harvest': f'在{w.where(p.pos)}收 1 份粮', 'drink': f'在{w.where(p.pos)}喝水，水分 +40',
            'sleep': '在这里睡觉，体力 +3.5'}[verb]


class FullLLMBrain(Brain):
    name = 'full'

    def __init__(self, llm, workers=6, history=5, menu='described', think=False, commit=False):
        self.llm, self.workers, self.keep = llm, workers, history
        self.menu, self.think, self.commit = menu, think, commit
        self.history, self.plan, self.thoughts = {}, {}, {}
        self.fallbacks = 0                                       # LLM 输出不可用、只好原地等待的次数

    def prompt(self, p, w, acts):
        here = w.where(p.pos)
        if self.menu == 'plain':
            dists = '到各地要走几步：' + '，'.join(f'{x} {-(-w.dist(p.pos, x) // SPEED)}'
                                            for x in w.places if w.places[x] and x != here) + '\n'
            menu = '从这些动作里选一个：' + '、'.join(acts)
        else:
            dists, menu = '', '可选的动作：\n' + '\n'.join(f'- {a}：{describe(a, p, w)}' for a in acts)
        food = '、'.join(src for src, _ in p.food) if p.food else '无'
        return USER.format(
            name=p.name, persona=p.persona, home=p.home, time=w.hhmm(), night='（夜里）' if w.is_night() else '',
            health=p.health, **p.needs, food=f'{len(p.food)} 份（产地：{food}）' if p.food else '无', here=here or '路上',
            near='、'.join(q.name for q in w.neighbors(p)) or '无', dists=dists,
            notices='\n'.join(f'- {self.when(t)}{text}' for t, text in p.notices) or '（无）',
            history='\n'.join(f'- {h}' for h in self.history.get(p.name, [])) or '（无）', acts=menu) + (
            '\n先在 thought 里用一句话写出现在最要紧的事，再选 action。' if self.think else '')

    def when(self, t):
        """通知前标上发布时间（第 7 步加的），否则 LLM 会把昨天的发粮当成今天的。"""
        m = t * TICK_MIN
        return '' if self.menu == 'plain' else f'（第{m // 1440 + 1}天 {m % 1440 // 60:02d}:{m % 60:02d} 发布）'

    def decide(self, p, w):
        target = self.plan.get(p.name)
        if target and w.where(p.pos) != target and w.places[target]:
            return f'goto:{target}'                              # commit：还在路上，继续走
        self.plan.pop(p.name, None)
        out = self.ask(p, w)
        a = out['action'] if out else 'wait'
        self.fallbacks += out is None
        if self.think and out:
            self.thoughts.setdefault(p.name, []).append(f'{w.hhmm()} {out.get("thought", "")} → {a}')
        if self.commit and a.startswith('goto:') and a[5:] in w.places:
            self.plan[p.name] = a[5:]
        return a

    def ask(self, p, w):
        """问一次 LLM。返回 {'action': 合法动作, 'thought': ...}；输出不合法时返回 None。bench_decide.py 也走这里。"""
        acts = w.legal(p)
        props = {'action': {'enum': acts}}
        if self.think:                                           # 字段顺序决定生成顺序：先想再选
            props = {'thought': {'type': 'string', 'maxLength': 60}, **props}
        schema = {'type': 'object', 'required': list(props), 'properties': props}
        out = self.llm.json(SYSTEM + (PRIORITY if self.menu != 'plain' else ''), self.prompt(p, w, acts), schema)
        return out if out and out.get('action') in acts else None

    def decide_all(self, npcs, w):
        for p in npcs:                                           # 记下上一步的结果
            if p.last:
                h = self.history.setdefault(p.name, [])
                h.append(p.last)
                del h[:-self.keep]
        with ThreadPoolExecutor(self.workers) as ex:
            return list(ex.map(lambda p: self.decide(p, w), npcs))

    def stats(self):
        return {**self.llm.stats, 'fallbacks': self.fallbacks}
