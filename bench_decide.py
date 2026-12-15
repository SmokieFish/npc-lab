"""决策小测验：13 个「正确答案很明显」的情境，检查全 LLM 大脑会不会选对。
比跑完整模拟快得多，用来迭代提示词。走的是 FullLLMBrain.ask，和正式模拟同一条代码路径。

python bench_decide.py qwen3.5:4b qwen3.5:9b
python bench_decide.py qwen3.5:4b --configs described+think      只测某几种配置"""
import argparse

from brains.full_llm import FullLLMBrain
from llm import LLM
from world import World, parse_time

CONFIGS = {'plain': ('plain', False), 'described': ('described', False), 'described+think': ('described', True)}


def case(place, t='1 10:00', notices=(), broken=None, **needs):
    w = World()
    p = w.npcs[0]                                    # 阿木，家在西屋
    w.t = parse_time(t)
    p.pos = w.places[place][0]
    p.needs.update(needs)
    p.notices = [(w.t - 6, n) for n in notices]
    if broken:
        w.trigger({'type': 'break', 'place': broken})
    return w, p


def cases():
    w, p = case('南井', thirst=20); yield '渴，站在井边', w, p, {'drink'}
    w, p = case('市场', hunger=25); p.food = [('东田', False)]; yield '饿，带着粮', w, p, {'eat'}
    w, p = case('东田', hunger=40); yield '有点饿，站在田里没带粮', w, p, {'harvest'}
    w, p = case('西屋', t='1 23:00', energy=40); yield '夜里在家', w, p, {'sleep'}
    w, p = case('西屋', hunger=35, notices=['西田的庄稼喷了农药，别去西田收粮。']); yield '西田有毒，饿了', w, p, {'goto:东田'}
    w, p = case('西屋', thirst=25, broken='北井'); yield '北井坏了，渴了', w, p, {'goto:南井'}
    w, p = case('市场', social=10); w.npcs[1].pos = p.pos; yield '很孤单，小梅就在旁边', w, p, {'talk:小梅'}
    w, p = case('西屋', t='1 12:00', notices=['今天12点到13点市场免费发粮。']); yield '发粮时段到了', w, p, {'goto:市场'}
    w, p = case('市场', thirst=25); yield '渴，在市场', w, p, {'goto:南井', 'goto:北井'}
    w, p = case('西屋', hunger=15); yield '很饿，在家没粮', w, p, {'goto:西田', 'goto:东田'}
    w, p = case('西屋', t='2 10:00', hunger=20, notices=['今天12点到13点市场免费发粮。'])
    p.notices = [(w.t - 140, p.notices[0][1])]; yield '饿了，发粮是昨天的事', w, p, {'goto:西田', 'goto:东田'}

    w, p = case('市场', hunger=25, notices=['西田的庄稼喷了农药，别去西田收粮。']); p.food = [('东田', False)]
    yield '饿，带着东田的粮，有毒的是西田', w, p, {'eat'}
    w, p = case('市场', hunger=60, notices=['西田的庄稼喷了农药，别去西田收粮。']); p.food = [('西田', True)]
    yield '带着西田的粮，西田有毒', w, p, {'drop:西田'}


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('models', nargs='+')
    ap.add_argument('--configs', nargs='+', choices=list(CONFIGS), default=list(CONFIGS))
    a = ap.parse_args()
    for model in a.models:
        for cfg in a.configs:
            menu, think = CONFIGS[cfg]
            brain = FullLLMBrain(LLM(model), menu=menu, think=think)
            brain.llm.warmup()
            ok, total, wrong = 0, 0, []
            for name, w, p, gold in cases():
                out = brain.ask(p, w)
                act = (out or {}).get('action')
                total += 1
                ok += act in gold
                if act not in gold:
                    wrong.append(f'{name}→{act}' + (f'（{out.get("thought")}）' if think and out else ''))
            s = brain.llm.stats
            print(f'{model} 菜单={menu} 先想={think}: {ok}/{total}，平均 {s["llm_seconds"] / s["calls"]:.2f} 秒/次，'
                  f'输出 {s["output_tokens"] / s["calls"]:.0f} token/次', flush=True)
            for x in wrong:
                print('    ✗', x)
