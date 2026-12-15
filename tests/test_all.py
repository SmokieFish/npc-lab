"""不需要 LLM 的回归测试。两种跑法都行：
    python -m pytest tests            （装了 pytest 的话）
    python tests/test_all.py          （没装也能跑）"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brains import make
from brains.hybrid import clean_events
from brains.keyword_rules import KeywordBrain
from brains.skills import get_water
from sim import run
from world import DAY, World, load_scenario, parse_time

POISON = '村委会通知：西田的庄稼昨晚喷了农药，这几天大家别去西田收粮，吃了会中毒。'
FEAST = '好消息！今天中午12点到下午1点，市场免费发粮食，每人两份，先到先得。'


def play(brain, scenario, seed, days=2, watch=None):
    w = World('maps/town.txt', load_scenario(scenario), 6, seed)
    for _ in range(days * DAY):
        alive = [p for p in w.npcs if p.alive]
        for p, a in zip(alive, brain.decide_all(alive, w)):
            if watch:
                watch(w, p, a)
            w.apply(p, a)
        w.tick()
    return w


def test_same_seed_same_result():
    a, b = run(make('utility'), 'dev', seed=3), run(make('utility'), 'dev', seed=3)
    a.pop('seconds'), b.pop('seconds')
    assert a == b


def test_every_legal_action_is_valid():
    """legal() 列出来的动作，立刻执行都应该生效。"""
    w = World(scenario=load_scenario('dev'))
    p, q = w.npcs[0], w.npcs[1]
    p.pos = q.pos = w.places['西田'][0]
    p.food = [('西田', False), ('东田', False)]
    for a in w.legal(p):
        w2 = World(scenario=load_scenario('dev'))
        p2 = w2.npcs[0]
        p2.pos = w2.npcs[1].pos = w2.places['西田'][0]
        p2.food = list(p.food)
        w2.apply(p2, a)
        assert p2.last_ok, a
    assert {'drop:西田', 'drop:东田', 'eat', 'harvest', 'talk:小梅'} <= set(w.legal(p))


def test_drop_removes_only_that_source():
    w = World()
    p = w.npcs[0]
    p.food = [('西田', True), ('东田', False), ('西田', True)]
    w.apply(p, 'drop:西田')
    assert p.food == [('东田', False)] and p.last_ok
    w.apply(p, 'drop:西田')
    assert not p.last_ok and p.stats['invalid'] == 1


def test_never_eats_food_known_to_be_bad():
    """学到「别去西田」以后，不再吃身上从西田收来的粮（以前 13 次吃毒粮里有 6 次是这样）。"""
    for seed in range(5):
        brain = KeywordBrain()

        def watch(w, p, a):
            if a == 'eat':
                assert p.food[0][0] not in brain.rules[p.name]['avoid'], (seed, p.name, w.hhmm())
        play(brain, 'dev', seed, watch=watch)


def test_avoid_applies_to_wells():
    w = World()
    p, kb = w.npcs[0], KeywordBrain()
    avoid = kb.understand(0, '北井的水发浑了，有人喝了拉肚子，先别去北井打水。', w)['avoid']
    assert avoid == ['北井']
    p.pos = w.places['北井'][0]
    assert get_water(w, p) == 'drink'
    assert get_water(w, p, avoid) == 'goto:南井'
    assert get_water(w, p, ['北井', '南井']) == 'drink'      # 全被点名时不能渴死，退回去照常喝


def test_told_only_after_talk_succeeds():
    w = World()
    brain = KeywordBrain(spread=True)
    p, q = w.npcs[0], w.npcs[1]
    p.pos = q.pos = w.places['市场'][0]
    p.notices.append((w.t, POISON))
    p.needs['social'] = 100.0
    assert brain.decide_all([p], w) == ['talk:小梅']
    q.pos = w.places['东屋'][0]                               # 小梅先走开了，这次聊天无效
    w.apply(p, 'talk:小梅')
    assert not p.last_ok
    w.tick()
    brain.decide_all([p], w)
    assert '小梅' not in brain.told['阿木']
    p.pos = q.pos = w.places['市场'][0]                       # 这次真的聊上了
    assert brain.decide_all([p], w) == ['talk:小梅']
    w.apply(p, 'talk:小梅')
    w.tick()
    brain.decide_all([p, q], w)
    assert '小梅' in brain.told['阿木']
    assert '阿木' in brain.told['小梅']                        # 听的人不会再回头去「转告」告诉他的人


def test_leaves_market_after_getting_food():
    w = World(scenario=[{'time': '1 06:10', 'type': 'festival', 'place': '市场', 'start': '1 12:00', 'end': '1 13:00'}])
    brain, p = KeywordBrain(), w.npcs[0]
    p.notices.append((parse_time('1 09:00'), FEAST))
    waited = 0
    while w.t < parse_time('1 13:00'):
        a = brain.decide_all([p], w)[0]
        waited += a == 'wait' and brain.goal[p.name] == 'event:市场' and p.stats['festival'] > 0
        w.apply(p, a)
        w.tick()
    assert p.stats['festival'] == 1 and waited == 0


def test_each_festival_feeds_once():
    w = World(scenario=[{'time': '1 06:10', 'type': 'festival', 'place': '市场', 'start': '1 07:00', 'end': '1 08:00'},
                        {'time': '1 06:10', 'type': 'festival', 'place': '市场', 'start': '1 09:00', 'end': '1 10:00'}])
    p = w.npcs[0]
    p.pos = w.places['市场'][0]
    while w.t < parse_time('1 10:00'):
        p.food.clear()
        w.tick()
    assert p.stats['festival'] == 2 and w.report()['festival'] == 1


def test_metrics_count_the_dead():
    r = run(make('random', seed=0), 'dev', seed=0)
    assert r['alive'] == 0 and r['alive_pct'] < 100
    assert r['need_all'] < r['need_avg']
    r = run(make('utility'), None, seed=0)
    assert r['alive'] == 6 and r['alive_pct'] == 100 and r['need_all'] == r['need_avg']


def test_clean_events():
    raw = [{'place': '市场', 'day': 1, 'start_hour': 15, 'end_hour': 16},
           {'place': '市场', 'day': 1, 'start_hour': 15, 'end_hour': 16},      # 重复
           {'place': '市场', 'day': 1, 'start_hour': 19, 'end_hour': 8},       # 结束早于开始 → 按 1 小时
           {'place': '市场', 'day': 0, 'start_hour': 9, 'end_hour': 10},       # 过去的日期
           {'place': '市场', 'day': 2, 'start_hour': 30, 'end_hour': 31}]      # 钟点越界
    assert clean_events(raw, 1) == [('市场', 90, 96), ('市场', 114, 120)]


def test_keyword_rules_on_dev_notices():
    import bench_notice as bn
    kb = KeywordBrain()
    ok = sum(bn.norm(kb.understand(bn.t0, text, bn.w)) == (set(avoid), {tuple(e) for e in events})
             for text, avoid, events in bn.data['dev'])
    assert ok == len(bn.data['dev'])


def test_fast_sim_matches_object_version():
    try:
        import numpy  # noqa: F401
    except ImportError:
        print('（没装 numpy，跳过）', end=' ')
        return
    from bench_scale import check
    assert '完全一致' in check(60, 288)


if __name__ == '__main__':
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            try:
                fn()
                print('通过', name)
            except Exception as e:                            # noqa: BLE001
                failed += 1
                print('失败', name, repr(e))
    sys.exit(1 if failed else 0)
