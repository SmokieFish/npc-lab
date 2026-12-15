"""通知理解测试：同一批通知分别交给关键词规则和 LLM，看翻译出的规则是否和标准答案完全一致。
dev 组用来写关键词规则、调提示词；test 组换了说法，只在最后测一次。"""
import json
import sys

from brains.hybrid import compile_notice
from brains.keyword_rules import KeywordBrain
from llm import LLM
from world import DAY, ROOT, World, parse_time

data = json.loads((ROOT / 'scenarios' / 'notices.json').read_text(encoding='utf-8'))
w, t0 = World(), parse_time(data['posted'])


def norm(rules):
    ev = {(p, s // DAY + 1, s % DAY // 6, e % DAY // 6 or 24) for p, s, e in rules['events']}
    return set(rules['avoid']), ev


def score(name, fn):
    for split in ('dev', 'test'):
        ok, wrong = 0, []
        for text, avoid, events in data[split]:
            got = norm(fn(text))
            gold = (set(avoid), {tuple(e) for e in events})
            ok += got == gold
            if got != gold:
                wrong.append(f'    ✗ {text[:22]}… 得到 {got}')
        print(f'{name:<14} {split}: {ok}/{len(data[split])}')
        print('\n'.join(wrong))


if __name__ == '__main__':
    kb = KeywordBrain()
    score('关键词规则', lambda text: kb.understand(t0, text, w))
    for model in sys.argv[1:]:
        llm = LLM(model)
        score(model, lambda text: compile_notice(llm, t0, text, w))
        print(f'    调用 {llm.stats["calls"]} 次，平均 {llm.stats["llm_seconds"] / llm.stats["calls"]:.2f} 秒/次')
