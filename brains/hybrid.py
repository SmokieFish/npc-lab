"""第 6 步：部分接入 LLM。日常起居由效用 AI 决定；只有听到新通知时调用一次 LLM，
把通知「翻译」成效用 AI 能执行的结构化规则。同一条通知只翻译一次（缓存）。"""
from world import DAY, TICK_MIN
from .utility import UtilityBrain

SYSTEM = '你负责把村里的通知翻译成村民能执行的规则。只输出 JSON。'

PROMPT = """村里的地点：{places}
通知发布时间：第{day}天 {hm}
通知原文：{text}

请填写：
- avoid：因为这条通知，不应该再去取食物或水的地点（没有就留空）。
- events：值得在某个时间段去某地的安排，day 是第几天，start_hour、end_hour 是 24 小时制的整点（没有就留空）。
和村民吃喝、安全无关的通知，两项都留空。"""


def schema(places):
    return {'type': 'object', 'required': ['avoid', 'events'], 'properties': {
        'avoid': {'type': 'array', 'items': {'enum': places}},
        'events': {'type': 'array', 'items': {'type': 'object', 'required': ['place', 'day', 'start_hour', 'end_hour'],
                   'properties': {'place': {'enum': places}, 'day': {'type': 'integer'},
                                  'start_hour': {'type': 'integer'}, 'end_hour': {'type': 'integer'}}}}}}


def compile_notice(llm, t_posted, text, w):
    """通知原文 -> {'avoid': [...], 'events': [(地点, 开始步, 结束步)]}"""
    places = list(w.kind)
    m = t_posted * TICK_MIN
    desc = '、'.join(f'{x}（{ {"farm": "农田", "well": "水井", "bed": "住处", "market": "市场"}[w.kind[x]] }）' for x in places)
    out = llm.json(SYSTEM, PROMPT.format(places=desc, day=m // 1440 + 1, hm=f'{m % 1440 // 60:02d}:{m % 60:02d}',
                                         text=text), schema(places)) or {'avoid': [], 'events': []}
    return {'avoid': list(dict.fromkeys(out.get('avoid', []))), 'events': clean_events(out.get('events', []), m // 1440 + 1)}


def clean_events(raw, day_posted):
    """LLM 填的时间不一定合理：schema 只能保证是整数。这里丢掉过去的日期、越界的钟点，结束早于开始时按 1 小时算。"""
    hour, events = 60 // TICK_MIN, []
    for e in raw:
        day, h1, h2 = e['day'], e['start_hour'], e['end_hour']
        if not (day_posted <= day <= day_posted + 7 and 0 <= h1 <= 23):
            continue
        if not h1 < h2 <= 24:
            h2 = h1 + 1
        ev = (e['place'], (day - 1) * DAY + h1 * hour, (day - 1) * DAY + h2 * hour)
        if ev not in events:
            events.append(ev)
    return events


class HybridBrain(UtilityBrain):
    name = 'hybrid'

    def __init__(self, llm, **kw):
        super().__init__(**kw)
        self.llm = llm

    def understand(self, t_posted, text, w):
        return compile_notice(self.llm, t_posted, text, w)

    def stats(self):
        return self.llm.stats
