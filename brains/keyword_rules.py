"""第 5 步：纯编程理解通知——关键词 + 正则。规则只照着 dev 组通知的措辞来写和调试。"""
import re

from world import DAY, TICK_MIN
from .utility import UtilityBrain

DANGER = ('别去', '不要去', '农药', '老鼠药', '有毒', '中毒', '拉肚子', '不能用')
GIVE = ('免费', '发粮', '送', '领')
EVENING = ('下午', '晚上', '今晚')


class KeywordBrain(UtilityBrain):
    name = 'keyword'

    def understand(self, t_posted, text, w):
        places = [x for x in w.places if x in text]
        out = {'avoid': [], 'events': []}
        if any(k in text for k in DANGER):
            out['avoid'] = [x for x in places if w.kind[x] in ('farm', 'well')]
        hours = []
        for prefix, h in re.findall(r'(上午|中午|下午|晚上|今晚)?(\d{1,2})点', text):
            h = int(h)
            pm = prefix in EVENING or (hours and hours[0] >= 12)      # 「中午12点到下午1点」的 1 点也是下午
            hours.append(h + 12 if pm and h < 12 else h)
        markets = [x for x in places if w.kind[x] == 'market']
        if hours and markets and any(k in text for k in GIVE):
            day0 = (t_posted // DAY + ('明天' in text)) * DAY
            end = hours[1] if len(hours) > 1 else hours[0] + 1
            out['events'] = [(markets[0], day0 + hours[0] * 60 // TICK_MIN, day0 + end * 60 // TICK_MIN)]
        return out
