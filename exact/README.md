# 有界精确搜索

小矩形内的最小一至四周期可以直接在 PL 上搜索。运行 `python3 -m exact.query examples/statorless_frontier_p3.json --engine pl-frontier` 可得到一个经前向演化验证的无定子三周期。[支持范围和首解性能](../transfer/FRONTIER.md)

`--engine pl-factored` 运行带共享部分和的 200 MHz 搜索程序。它接受与 `pl-layered` 相同的固定格与周期条件，超过单个前沿容量时可拆分未知格。默认非标规则入口会识别已经预编译的压缩程序。[测试与用法](../transfer/LAYERED.md)

`--engine pl-layered` 也接受 `initial`、`on`、`off`。例如 `python3 -m exact.query examples/int_frame_p2.json` 在指定非总和规则下输出符合两个固定格条件的全部 11 个最小二周期初态。[逐层算法与 200 MHz 实板记录](../transfer/LAYERED.md)

`python3 -m exact.query` 也可以调用两个 PL 引擎，支持运行时指定的 Hensel 规则。板端运行 `python3 -m exact.query examples/int_statorless_p2.json` 会在 3×3 内找到指定规则的 8 个无定子二周期初态。使用 `--engine pl-transfer` 并移除查询文件中的 `count_only` 可以列出每个初态。[搜索域、构建和性能](../transfer/README.md)

`life-exact` 在无限死背景的 Conway B3/S23 平面上，完整枚举给定矩形容得下的静物或振荡器。矩形必须容得下**所有相位**。每个结果是一份有坐标、有相位的初态，因此同一物体的平移、旋转、镜像或不同相位可能分别计数。

## 在 Zynq 的 ARM 核上运行

```sh
gcc -O3 -std=c99 -mcpu=cortex-a9 exact/life_exact.c -o life-exact
./life-exact --width 3 --height 3 --period 2 --tight
./life-exact --width 5 --height 5 --period 1 --population 8 --connected --on 1,1 --off 0,0 --limit 3
./life-exact --width 8 --height 8 --count-only
```

第一个命令行搜索返回水平、垂直两个闪烁器初态。最后一个搜索完整计数得到 **4,782,724** 个有坐标的非空静物初态，包括多个静物的组合。

## 搜无定子振荡器

在 PYNQ 板上，先在仓库根目录运行 `sh build_arm.sh`，再执行以下查询。第一项从整个 8×8 框开始，无需提供活格、人口或图样。搜索得到两个最小周期 2 的初态，分别是 Phoenix 1 的两个相位。第二、三项从部分已知的初态和特征恢复结构，分别返回一个结果。

```sh
./exact/life-exact --width 8 --height 8 --period 2 --statorless
python3 -m exact.query examples/statorless_mazing.json
python3 -m exact.query examples/statorless_pentadecathlon.json
```

在 Notebook 中运行 `from exact.query import search_exact`，再迭代 `search_exact({"width":8,"height":8,"period":2,"statorless":True})` 可获得各个匹配及最后的汇总。也可以使用 [无定子 P2 查询文件](../examples/statorless_phoenix.json)。查询文件沿用下表的参数名，去掉开头的两条连字符，内部连字符换成下划线。`initial` 可以逐行指定第零相位，`#` 表示活，`.` 表示死，`?` 表示未知；此时宽高可由初始化模板推断。

无定子表示所有相位活细胞集合的交集为空。P2 时，两个相位的活格完全不重叠。更高周期允许相邻相位重叠，例如本例中的 P4 Mazing。空间坐标固定，相位分别计数。[Phoenix 图样](https://conwaylife.com/wiki/Phoenix_1) · [Mazing 图样](https://conwaylife.com/wiki/Mazing)

| 参数 | 含义 |
| --- | --- |
| `--width W --height H` | 宽度 1–28，高度 1–128。搜索逐行推进，窄边作宽度通常更快 |
| `--period P` | 最小周期 1–64，默认 1。添加 `--any-period` 可包含最小周期整除 P 的物体 |
| `--statorless` | 要求 P 至少为 2，并要求每个曾经存活的坐标至少有一个相位为死 |
| `--population N` 或 `--min-pop L --max-pop U` | 第零相位的活细胞数或区间。所有搜索均排除空图 |
| `--on X,Y`、`--off X,Y` | 可重复，第零相位指定位置必须活或死。左上角为 `0,0` |
| `--tight` | 各相位活细胞的并集触及矩形四边 |
| `--connected` | 第零相位的活细胞八连通。此条件会排除含分离部分的结构 |
| `--symmetry-x` | 第零相位关于矩形的垂直中线对称 |
| `--limit N`、`--max-nodes N` | 找到 N 个结果或审查 N 个候选相位行后停止。零表示无限制 |
| `--count-only` | 只输出计数与统计 |

标准输出为 JSON Lines。匹配记录的 `rows[y]` 是第 y 行的十进制无符号位图，最低位对应最左边。最后一条记录的 `exhaustive` 表示是否搜完整个定义域。`row_candidates` 统计实际审查的候选相位行，`cpu_seconds` 是进程 CPU 时间。计数超过 64 位容量时程序以状态码 3 退出，并在最后一条记录给出 `stop="count_overflow"` 及溢出前已计入的部分结果。

## 算法

搜索状态依次补全从上到下的每一行，以及该行的每个相位。对上行 A、本行 B 和下一相位的本行 T，搜索器生成所有满足 `Life(A,B,C) = T` 的下行 C。C 从左到右建立，只需记忆前两个比特就能检验再前一个位置的更新规则。四状态自动机先反向计算可行后缀，再枚举有效路径。左右各一列及上下各一行的死背景也参与检验，因此物体贴边时不会遗漏框外新生。每个初态的后续相位由生命规则唯一确定。

常见的短转移结果缓存在内存中。仅计数静物时，可以把相同的前沿状态合并。前沿保留最后两行和仍影响未来的种群数、触边信息。连通性、结果输出或提前终止需要保留每条路径，此时逐路径搜索。扩大宽度、提高周期都会显著增加搜索开销。位宽上限描述可表示的范围，具体问题能否搜完取决于约束。

无定子二周期搜索将两相合并，在每个坐标同时决定空、仅 A 相存活、仅 B 相存活。补上邻域右下角的格子时，两条相反方向的生命转移必须同时成立。底行还同时核对框外出生。无相位固定格等附加限制时，程序让第一个非空坐标属于 A，相位互换生成第二个实例。两相都仅由出生构成，跨相位邻接边从两侧计数等于 `3|A| = 3|B|`，因此两者人口相同。所有表均由局部生命规则在启动时生成。

一般 P2 的窄长框全量计数使用四种相位取值，第四种允许同格两相都存活。若两个前缀的最后两行相位、人口及触边和相位差异标志相同，后续完整解的数目可复用。一般周期的无定子模式在每行最后一个相位赋值时排除之前各相位的共同活格。若相位零仅有至多 16 个未知格，且至少三分之二的格子已确定，搜索器改用 Gray 码枚举初态，一次改变一个格子，随后逐代位并行演化并检查边界及最小周期。汇总的 `engine` 标识所用算法，`seed_trials` 记录直接演化的初态个数，`row_candidates` 在两相同时赋值时记录完成的候选行对数。较高周期的大型无约束搜索仍可能需要很长时间。

## 实板耗时

2026 年 11 月 28 日在 Zynq-7020 的单个 Cortex-A9 核上测量。每项先预热一次，再独立启动三次完整查询，表中为启动、搜索及读取 JSON 的墙钟中位数。

| 查询 | 输出 | 当前版本 | 此前版本 |
| --- | ---: | ---: | ---: |
| 8×8 全框无定子 P2，所有格子未知 | 2 个有相位的初态 | 79.98 ms | |
| 6×6 无定子 P2，所有格子未知 | 0 | 15.00 ms | 671.89 ms |
| 5×10 的所有最小 P2 初态，只计数 | 39,580 | 303.71 ms | 7.770 s |
| 8×8 Mazing 修复，10 个未知格，最小 P4 | 1 | 12.34 ms | |
| 16×9 pentadecathlon 修复，12 个未知格，最小 P15 | 1 | 44.86 ms | |

6×6 对照让此前版本枚举出全部 326 个 P2 初态，再用独立稀疏模拟筛除有定子的对象。5×10 两个版本使用同一计数命令。另在板上启动独立 MiniSat 编码验证 8×8，枚举出相同两组逐行位图，最后返回 UNSAT，耗时 5.631 s。[逐轮原始数据](board_benchmark.json) · [8×8 SAT 核验](board_statorless_sat.json)

## 核对

```sh
python3 exact/check.py ./life-exact --extended
python3 exact/check_p2_sat.py
```

此检查逐一演化小框的全部初态，并同搜索器输出的完整集合及计数比对。扩展检查包含 4×4 的全部 65,536 个初态，期望得到 82 个静物、24 个最小周期 2 的初态。
