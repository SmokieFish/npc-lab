"""第 1、2 步：随机大脑和有限状态机（FSM）。"""
import random

from .skills import get_food, get_water, go_sleep


class Brain:
    name = 'base'

    def decide_all(self, npcs, w):
        return [self.decide(p, w) for p in npcs]

    def stats(self):
        return {}


class RandomBrain(Brain):
    """基线：每步从合法动作里随便挑一个。"""
    name = 'random'

    def __init__(self, seed=0):
        self.rng = random.Random(seed)

    def decide(self, p, w):
        return self.rng.choice(w.legal(p))


class FSMBrain(Brain):
    """固定优先级：渴 > 饿 > 困。进入一个状态后，做到满足才退出。"""
    name = 'fsm'

    def __init__(self):
        self.state = {}

    def decide(self, p, w):
        n, st = p.needs, self.state.get(p.name, 'idle')
        done = {'water': n['thirst'] >= 95, 'food': n['hunger'] >= 90,
                'sleep': n['energy'] >= 95 and not w.is_night()}
        if st != 'idle' and done[st]:
            st = 'idle'
        if st == 'idle':
            if n['thirst'] < 40:
                st = 'water'
            elif n['hunger'] < 40:
                st = 'food'
            elif n['energy'] < 30 or w.is_night():
                st = 'sleep'
        self.state[p.name] = st
        if st == 'water':
            return get_water(w, p)
        if st == 'food':
            return get_food(w, p)
        if st == 'sleep':
            return go_sleep(w, p)
        return 'wait'
