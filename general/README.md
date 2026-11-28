# 多时刻约束搜索

这个搜索器处理任意坐标上的有限初态。它在无限死背景上展开生命规则，求满足观测的所有自由格赋值。搜索范围由初态的自由格、固定格、观测时刻定义。自由格数量和代数越大，时间及内存开销可能显著增长。

```sh
python3 -m general.search general/gosper_recovery.json --limit 0 --timeout 30
python3 -m general.search general/multitime_glider.json --count-only
python3 -m general.check --native-checks
```

默认 `--engine auto` 会根据特征与搜索空间选择算法。在 Linux 或 PYNQ 上，构建原生引擎使用 `sh general/build.sh`，Windows 可以在装有 Clang 的终端运行 `general\build_windows.cmd`。大规模集中约束可走原有 MiniSat 路径。使用 `--engine sat` 或指定 `--solver /path/to/minisat` 可复测 SAT。安装板上 MiniSat 使用 `sh general/install_minisat.sh`。

## 搜索算法

- 只约束初始时刻时，合并必活、必死、完整模板及人口区间。仅计数时直接求二项式系数之和。
- 对局部多时刻观测，从每项观测反推每代扩展一格的因果锥。无关初态位贡献一个精确的二次幂因子。多个观测涉及互不相交的未知位时，分别求解再组合。计数时，同一查询内平移等价的分量只求解一次。
- 紧凑的多时刻问题使用原生位板。按允许的人口直接生成初态组合，每个 32 位字并行演化一整段同行细胞，逐代只更新从初态可达的范围。人口、模板和跨代平移均针对无限死背景。只为平移需要的早期时刻保存快照。
- 原生路径支持每个待枚举分量至多 30 个有效未知位、最远 2,048 代，并限制单工作区大小。自动模式还估算枚举代价，超出适用范围时回到坐标稀疏表示的 SAT 编码。预算、时限和可分解程度会决定实际速度。

`--count-only` 计数到穷尽或超时，输出 `hits` 而无需为每个命中分配坐标列表。需要完整初态时沿用 `--limit 0`。返回字段 `engine` 显示实际路径，包括 `cardinality`、`causal-factors`、`bitboard` 和 `sat`。

## 连续修改查询参数

在 Jupyter 中可先调用 `prepare_general` 固定初态和观测布局。准备阶段建立坐标、快照和候选组合范围，尚未演化任何候选。下例两次执行都重新搜索，分别要求第 3 代人口恰为 5 和恰为 6。`plan.checkpoints` 列出编译后的未来观测时刻。每次可替换其中一个人口区间。

```python
import json
from pathlib import Path
from general.prepared import prepare_general

spec = json.loads(Path("general/multitime_glider.json").read_text())
plan = prepare_general(spec)
print(plan.checkpoints)                 # (1, 3)
print(plan.count((1, 5, 5)))            # 4
print(plan.count((1, 6, 6)))            # 0
```

若观测是一代后若干位置的存活状态，且各位置依赖的初态未知格互不相交，可以把三邻居出生和二/三邻居存活的组合数直接相乘。板上支持一次更改最多 64 个观测的活死标志。`sites` 的顺序对应位掩码从低到高。下面的八个区域共有 72 个自由格。

```python
sites = [(100*i, -75*i) for i in range(8)]
spec = {"free": [(x+dx,y+dy) for x,y in sites
                 for dx in (-1,0,1) for dy in (-1,0,1)],
        "checkpoints": [{"time":1,"live":sites}]}
plan = prepare_general(spec)
print(plan.sites, plan.count(255))      # 所有输出为活
batch = plan.batch(8)
for i in range(8):
    batch.templates[i] = 1 << i
batch.run()
print([batch.value(i) for i in range(8)])
```

`batch.templates` 为可复用的 uint64 输入缓冲区，`batch.counts` 以每个结果 `batch.words` 个小端 32 位字输出精确整数。单个批对象一次只承载一个调用。需要独立常驻原生进程时使用 `with LocalCounterService(spec) as service:`，在上下文内调用 `service.count(mask)`，类位于 `general.local_service`。CPU 版二进制由 `general/build.sh` 编译。上下文退出时关闭子进程。

板上安装了 CPython 扩展，一代独立局部观测的 `plan.count(mask)` 可直接由动态位掩码返回 Python 任意精度整数。各运行入口的参数与 CUDA 实测见 [板卡与 RTX 4060 对照](BENCHMARK_CUDA.md)。

## JSON 查询

| 字段 | 规则 |
| --- | --- |
| `fixed` | 初态必须为活的 `[x,y]` 坐标 |
| `free` | 初态可活可死的坐标，不得与 `fixed` 重叠。其余初态格均死 |
| `checkpoints` | 可在任意非负整数代指定多项观测。每项包含 `time`，以及任选的 `live`、`dead`、`exact`、`min_pop`、`max_pop` |
| `translations` | 每项指定 `from`、`to`、可选的有符号整数 `dx`、`dy`，要求整个后者状态等于前者平移后的状态。允许从晚代约束早代 |

`live` 和 `dead` 仅限制列出的格子。`exact` 指定整代的完整活格集合，`exact: []` 要求该代灭绝。种群数针对整个平面。可重复指定多个观测，同时约束多个时刻。下面的查询从 3×3 任意五细胞初态中搜索八代移动 `(+2,+2)` 的物体。

```json
{
  "free": [[0,0],[1,0],[2,0],[0,1],[1,1],[2,1],[0,2],[1,2],[2,2]],
  "checkpoints": [{"time":0, "min_pop":5, "max_pop":5}],
  "translations": [{"from":0,"to":8,"dx":2,"dy":2}]
}
```

每份解包含完整初态 `seed` 及其中选中的自由格 `free_live`，都经过独立稀疏演化回放。默认找到一份解即返回。`--limit 0` 持续到证明无其他解。`stop` 可取 `complete`、`limit`、`timeout`。只有 `exhaustive=true` 才能用零命中断言给定搜索域内无解。`--timeout` 的单位为秒，包含公式生成、求解和回放。

## Gosper 滑翔机枪修复

`gosper_recovery.json` 给定 34 个确定活格和 4 个未定格，要求第 30 代种群为 41，并在第 30、34 代观测同一枚东南滑翔机的局部模板。完整搜索得到唯一初态，未定格中只需点亮 `(14,5)`、`(22,1)`。独立回放还验证了第 30 代恢复了原有的 36 个枪体活格，外加一枚五细胞滑翔机。

SAT 后端把每代可能出现活细胞的有限邻域展开为计数及布尔约束，采用 Tseitin 变换流式写出 DIMACS。已知常量、重复逻辑和无法出生的格子会折叠。至多 6 个自由格时，可在一个最多 64 位的位图中并行演化全部赋值，将多代约束直接投影为初态的 DIMACS 子句。每得到一份模型就排除其初态赋值，因此辅助变量不会造成重复解。

## Zynq-7020 ARM 实测

同一块板上各预热一次，原有 SAT 路径取三轮中位数，原生位板取十一轮。启动 Python 后测量整个查询调用，含生成计划、搜索、构造坐标列表及独立稀疏重放。两种引擎返回的全部坐标逐项一致。[板上原始数据](benchmark_zynq.json) · [桌面 x86 对照](benchmark_x86.json)

| 任意特征 JSON 查询 | 全部命中 | 原有 SAT | 新位板 | 倍率 |
| --- | ---: | ---: | ---: | ---: |
| 34 代 Gosper 枪修复 | 1 | 908.43 ms | 56.66 ms | 16.0× |
| 0/1/3 代人口及局部观测、4→0 代反向平移 | 4 | 1,769.17 ms | 6.108 ms | 289.7× |

49 个自由格的一项局部观测只涉及其中一个初态位。板上检查 2 个赋值，在 2.250 ms 内统计全部 281,474,976,710,656 个解。另一项测试的 72 个自由格全部影响观测，分成八个相距足够远的 3×3 区域。每区要求下一代中心存活，九个初态位共有 140 种合法赋值。程序识别八个独立且平移等价的分量，一次求解得到 147,578,905,600,000,000 个全局解，31 次完整调用的中位数为 5.665 ms。[分量搜索实测](benchmark_factors_zynq.json) · [复测脚本](benchmark.py)
