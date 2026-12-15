# 网格小镇：NPC 自主行为的三条路线

6 个村民住在一张 30×15 的网格地图上，要吃饭、喝水、睡觉、聊天，还会碰到突发事件：田被打了农药、集市免费发粮、井坏了。
同一个世界、同一套规则，换不同的「大脑」来控制 NPC，比较三条路线：

| 路线 | 大脑 | 文件 | LLM 用量 |
|---|---|---|---|
| 纯编程 | 随机 / 有限状态机 / 效用 AI / 关键词理解通知 | `brains/simple.py` `utility.py` `keyword_rules.py` | 0 |
| 部分接入 | 效用 AI + LLM 只翻译通知（+ 主动转告） | `brains/hybrid.py` | 每局约 3 次 |
| 全部接入 | 每个 NPC 每一步都问 LLM | `brains/full_llm.py` | 每局上千次 |

[复现指南](docs/复现指南.md) · [项目讲解](docs/项目讲解与说明.md) · [结果对照](results/table.md) · [Unity 后续原型](https://github.com/SmokieFish/farm-npc-unity)

## 文件

```
world.py          世界规则：地图、时钟、需求、动作结算、事件、指标
brains/skills.py  底层技能（去最近的田、找人聊天……），供各个大脑复用
sim.py            跑一局；experiments.py 批量跑；table.py 出表
fast_sim.py       numpy 向量化版本（第 4 步），bench_scale.py 校验 + 测速
bench_notice.py   通知理解测试（关键词规则 vs LLM）
bench_decide.py   全 LLM 大脑的决策小测验（13 题）
bench_llm.py      LLM 并发吞吐测试
replay.py         轨迹 → 浏览器回放页面；analyze_trace.py 看每人做了什么
tests/            不需要 LLM 的回归测试
scenarios/        dev / test 两个场景（措辞不同），notices.json 是通知理解题库
docs/             进展报告
```

## 环境

Python 3.10 以上。纯编程的大脑只用标准库；`fast_sim.py` / `bench_scale.py` 需要 numpy：

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows 上是 .venv\Scripts\pip
```

所有脚本都按项目目录找地图、场景和结果文件，从哪个目录启动都可以；读写文件一律用 UTF-8，Linux / WSL / Windows 通用。

LLM 用本地 Ollama（默认 `qwen3.5:4b`）。环境变量：

| 变量 | 作用 |
|---|---|
| `OLLAMA_URL` | Ollama 地址，默认 `http://localhost:11434`，可指向另开的并行实例 |
| `NPC_LLM_CACHE` | 可选，磁盘缓存文件路径。设置后相同请求跨进程复用，重跑不再真的调用（命中记在 `disk_hits`，不算进 `calls`） |

## 常用命令

```bash
python tests/test_all.py                                   # 回归测试（或 python -m pytest tests）
python sim.py --brain utility --scenario dev --show 36     # 跑一局，每 6 小时打印一次地图
python experiments.py --brains random fsm utility keyword hybrid spread --seeds 0 1 2 3 4
python experiments.py --brains full+think+commit --seeds 0 1
python table.py                                            # 汇总最新版本的结果；--rev 1 看旧版本，--rev all 全部
python bench_scale.py                                      # 向量化校验 + 测速；--check 只校验
python bench_notice.py qwen3.5:4b
python bench_decide.py qwen3.5:4b --configs described+think
python replay.py results/trace_spread_qwen3.5-4b_test_0.json results/replay.html
```

`experiments.py` 每跑一局会写 `results/trace_*.json`（回放用），全 LLM 大脑另写 `results/thoughts_*.json`。

## 结果的版本（rev）

`results/runs.jsonl` 里每条结果带一个 `rev`。`experiments.py` 只跳过**同一 rev** 下跑过的配置。
改了会影响结果的代码（世界规则、大脑、提示词）之后，把 `experiments.py` 里的 `REV` 加 1 再跑，新旧结果不会混在一起。

| rev | 内容 |
|---|---|
| 1 | 最初版本（旧记录没有 rev 字段，按 1 处理；其中 `full+think+commit(v2)` 是中间一版提示词） |
| 3 | 只改了全 LLM 大脑的提示词：`drop` 的说明加上「只扔通知点名的那块地的粮」。rev 2 里 4B 模型收到西田有毒的通知后会把东田、市场的好粮也扔掉。其他大脑的结果和 rev 2 相同 |
| 2 | 新增 `drop:地点` 动作；知道某地有问题后不再吃那里的粮；`avoid` 对水井也生效；主动转告以「真的聊成」为准；领到粮就离开市场；每场发粮活动各领一次；指标新增 `alive_pct`、`need_all` |

## 指标怎么读

`need_avg`、`crit_pct` 只统计**活着的时刻**，全员早死的大脑这两项会虚高（随机大脑全灭，`need_avg` 仍有 55）。
要和 `alive_pct`（人均存活时间占比）、`need_all`（需求均值，死后按 0 计）一起看。
