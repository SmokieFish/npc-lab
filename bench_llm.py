"""LLM 吞吐测试：同样 24 个「全 LLM 大脑」的决策请求，分别用 1/2/4/8 个并发发出，
看总耗时和单次延迟怎么变。python bench_llm.py qwen3.5:4b"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from brains.full_llm import SYSTEM, FullLLMBrain
from llm import LLM
from world import World

model = sys.argv[1] if len(sys.argv) > 1 else 'qwen3.5:4b'
w = World(n_npc=6)
brain = FullLLMBrain(None)
jobs = []
for k in range(4):                                   # 4 个时刻 × 6 个 NPC = 24 个不同的请求
    w.t = 36 + k * 18
    for p in w.npcs:
        acts = w.legal(p)
        jobs.append((brain.prompt(p, w, acts), {'type': 'object', 'required': ['action'],
                                                'properties': {'action': {'enum': acts}}}))
LLM(model, cache=False).json(SYSTEM, jobs[0][0], jobs[0][1])   # 预热：把模型载入显存
print(f'{"并发":>4} {"总耗时 s":>8} {"吞吐 次/s":>9} {"平均延迟 s":>10}')
for workers in (1, 2, 4, 8):
    llm = LLM(model, cache=False)
    t0 = time.time()
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(lambda j: llm.json(SYSTEM, *j), jobs))
    dt = time.time() - t0
    print(f'{workers:>4} {dt:>8.1f} {len(jobs) / dt:>9.2f} {llm.stats["llm_seconds"] / len(jobs):>10.2f}', flush=True)
