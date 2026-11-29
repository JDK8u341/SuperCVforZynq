# Zynq-7020 生命游戏结构搜索

**[性能对比一览](PERFORMANCE.md)** 汇总四代飞船、非标规则静物和无定子二周期的最快已测方案，并与同任务第三方工具并列。

先按规则、所需输出和模板到达方式选择搜索器，见[搜索选型向导](SEARCH_GUIDE.md)。当前 156.25 MHz 的 PYNQ 板上索引可用 `python3 -m transfer.orbit_cubes examples/int_statorless_split.json --builder capture` 运行，支持非 B0 各向同性规则、无定子 P2–P6 和单位位移飞船。[板上索引用法](transfer/ORBIT_RESIDENT.md)

四代对角飞船的 PL 搜索核现已加入保守预筛。在 32 通道、100 MHz 的 Zynq-7020 上，三个完整查询比原位流快 2.16–4.48 倍。相同剪枝下，5×4 密集域与 5×5 五活格查询由 PL 更快完成，5×5 全密集域由 RTX 4060 Laptop 更快完成。[实板与 CUDA 对照](fpga_optimized/RESULTS.md)

在 PYNQ 的 Jupyter 中从仓库根目录打开 [LifeSearch.ipynb](LifeSearch.ipynb)。该 Notebook 使用无限死背景上的 Conway B3/S23。另有可在运行时更换 Hensel 规则的 PL 搜索器，可按特征统计或列出静物、最小周期二振荡器及无定子二周期结构。[非总和规则示例与实测](transfer/README.md)

当前阶段性稳定版为 [v0.2.0](https://github.com/JDK8u341/SuperCVforZynq/releases/tag/v0.2.0)，支持范围和三端实测见[阶段总结](PROJECT_SUMMARY.md)。桌面统一入口为 `python -m desktop.search`，[查询示例和构建方法](desktop/README.md)。

按任务选用 PL、Ryzen 或 CUDA 时，可参考发布后重新测量的[六种第三方引擎对照](bench/guide_v020/README.md)。报告分别列出常驻查询、准备新模板、从建表到首批返回的时间。

Release 的 runtime 归档提供实测位流、板端运行库和 Windows x64 的索引后端。单独检出源码时，先为目标平台编译。PYNQ 的 BIT/HWH 由 Vivado 本地生成，桌面引擎由 LLVM 或 CUDA Toolkit 编译。构建入口和输出目录见[项目总结](PROJECT_SUMMARY.md)。

| 想找的结构 | 入口 | 能指定的特征 |
| --- | --- | --- |
| 小飞船、振荡器、某个图样的前驱 | `life_search.py` | 演化代数、人口、必须活/死的格子、周期、位移、固定背景、未知种子位 |
| 给定矩形中所有静物或振荡器 | `python3 -m exact.query` 或 `exact/life-exact` | 最小周期、无定子、边界、人口、指定格、左右对称、八连通 |
| 更大的图样、多时刻约束、任意位置的未知格 | `python3 -m general.search` | 初态固定/自由格、多个时刻的模板与人口、两时刻间的整体平移 |

32 通道优化设计已通过 Zynq-7020 实板验证。常驻会话中，两种四代平移搜索相对受测的最快 CUDA 实现分别快 1.40、1.84 倍。全域 256 代闪烁器前驱搜索以 32.849 ms 完成，比同样采用八方向消重的 CUDA 快 1.99 倍。空白 8×8 框内的无定子 P2 可由板上精确搜索器在 79.98 ms 内穷尽。[新实现与完整基准](bench/accelerators/RESULTS.md)

## FPGA 数据通路

无定子、通用查询及桌面工具的同算法对照见[全套实板复测](bench/accelerators/retest/RESULTS.md)，其中包括可直接在板上重跑的命令。

24 条通道各自从种子编号生成初态，以 100 MHz 同步工作。每条通道在一个演化时钟内更新 14×14 个内部格子，并检测 16×16 工作区外圈是否会有新生。相邻的三个输出行复用横向三格计数。状态、目标相位和比较器都位于片上，每一代无需往返 DDR。FPGA 自行推进候选编号，后一组的加载与前一组的比较重叠。ARM 可以只取总数、取几个 RLE 样例，或流式取回全部命中编号。

布线后的设计占用 Zynq-7020 的 38,616 / 53,200 个 LUT 和 13,397 个触发器。100 MHz 下建立时间裕量为 +0.751 ns，保持时间裕量为 +0.066 ns。[时序报告](fpga/output/timing.rpt) · [资源报告](fpga/output/utilization.rpt)

## 同板实测

另有 Ryzen 7 8745H、RTX 4060 Laptop GPU 与 Zynq-7020 FPGA 的对照，涵盖 Golly、lifelib、lifealg、Logic Life Search 和专用 CUDA 实现。[桌面多工具实测](bench/desktop/RESULTS.md)

| 查询 | 种子编号数 | 命中 | FPGA | 双核 NEON | 双核 Golly QuickLife |
| --- | ---: | ---: | ---: | ---: | ---: |
| 非空，四代后整体向右下平移一格 | 1,048,576 | 24 | 3.13 ms | 548 ms | 5.65 s |
| 同一位移，初始人口限定为 5 | 33,554,432 | 36 | 70.89 ms | 48.26 ms | 231.54 ms |
| 第 8 代为指定位置的稳定方块 | 1,048,576 | 1,327 | 6.10 ms | 1.045 s | — |
| 第 256 代人口为 3、最小周期为 2 | 33,554,432 | 1,599,112 | 3.636 s | 70.42 s | — |

FPGA 与 NEON 两条独立计算路径逐项得到相同计数。表中 FPGA 时间含提交寄存器、等待和读取计数，计时从位流就绪后开始。短任务与 FPGA 长任务取三次中位数，NEON 的 256 代完整对照运行一次。QuickLife 取两进程中较慢工作进程的内部耗时，再取三次中位数。含进程启动的 QuickLife 墙钟时间也保存在原始记录中。[原始基准数据](bench/board_results.json)

全域静物查询约 56.6 ms 得到 416 个非空静物初态，相当于约 **5.93 亿个候选/秒**。同一搜索域内有 560 个两代后重现的初态，其中 144 个最小周期为 2。三项结果均由独立计数程序核对。若每一个候选都要作为结果写盘，导出 1,048,576 个编号并刷入板上 SD 卡需 0.300 秒，文件为 4 MiB。[实板验收记录](bench/board_checks.json)

## 从特征开始

在 Notebook 中运行下面的示例。它枚举全部 5×5 初态，要求图形四代后恰好向右、向下各移动一格，且初始人口为 5。结果有 36 个命中，对应同一个滑翔机方向的四个相位、每相位九种放置。

```python
from life_search import Query, search
q = Query(period=4, dx=1, dy=1, min_pop=5, max_pop=5)
result = search(q, samples=2)
print(result["engine"], result["hits"])
print(result["samples"][0]["rle"])
```

例如编号 2245 的命中可直接作为 RLE 导入生命游戏软件。

```text
x = 3, y = 3, rule = B3/S23
obo$b2o$bo!
```

`search` 默认按约束选择 FPGA 或双核 ARM。强第零代人口约束可在 ARM 上利用二进制前缀一次排除整段种子。稠密种子范围、多代演化和后期模板通常交给 FPGA。可传 `engine="fpga"` 或 `engine="arm"` 固定后端。`hits` 统计整个查询范围，`samples` 返回按种子顺序排列的前几例。每个返回的 RLE 都经过独立的无限平面复算。`batch_seconds` 为计算批次耗时，`request_seconds` 包含后端准备和所请求样例的复算。

另一个例子要求第八代在指定坐标形成一个稳定方块。前 1,048,576 个种子中，恰有 1,327 个满足要求。

```python
q = Query(count=1 << 20, transient=8, period=1, min_pop=4, max_pop=4,
          live=[(7, 7), (8, 7), (7, 8), (8, 8)])
print(search(q, samples=1))
```

## 板上命令

在 PYNQ 板上的仓库根目录运行以下命令。先激活板卡镜像提供的 PYNQ Python 环境，再用其中的 `python3`。FPGA 查询需要加载位流和访问寄存器的权限，也可在 PYNQ 的 Jupyter 内核运行。ARM 搜索和 MiniSat 可直接以普通用户运行。

```sh
python3 life_search.py examples/precursor.json --samples 3
python3 life_search.py examples/glider.json --engine fpga --samples 1
python3 life_search.py examples/oscillator.json --samples 3
python3 life_search.py examples/blinker_precursors_256.json --samples 3
./exact/life-exact --width 8 --height 8 --period 1 --count-only
./exact/life-exact --width 3 --height 3 --period 2 --tight
python3 -m general.search general/gosper_recovery.json --limit 1 --timeout 30
```

## 搜索空间和计数口径

- **FPGA / NEON 种子搜索。** 一个候选由 25 位编号指定。位 `5*y+x` 放到 16×16 工作区的 `(5+x,5+y)`。默认为完整的 33,554,432 个候选。用 `first,count,stride` 可复现或分片搜索。`seed_mask` 指定启用的种子位，`fixed` 是叠加的初始活格。掩码和固定格可能使不同编号对应同一初态。
- **匹配时刻。** 在第 `transient` 代检查活格数与模板。`period=0` 只查这一代。正周期要求再过指定代数后整个图形重现，可以指定水平、垂直位移各 −1、0、+1。`primitive=True` 要求静止位置上的最小周期。默认人口下限为 1。
- **边界。** FPGA 和 NEON 对初态到终态之间任何一代触及 16×16 外沿的候选都予以剔除。这保证上报结果在无限平面上成立，也会漏掉轨迹较大的真解。通用约束搜索会扩展到初态可影响的范围。
- **有界精确枚举。** 搜索器支持宽 1–28、高 1–128、最小周期 1–64，要求所有相位都容得下。启用 `statorless` 会检查所有相位活格的交集为空。给定空白 8×8 框和最小周期 2 即可枚举 Phoenix 1 的两个相位。计数包括空间放置和不同初相。字段 `exhaustive` 标明是否穷尽给定的搜索空间。[精确搜索说明](exact/README.md)
- **通用约束搜索。** 任意整数坐标都可作为初态固定格或自由格，其他格点初始死亡。搜索器按查询选择原生位板枚举、组合计数、独立因果区域分解或 MiniSat。返回的见证用稀疏生命规则重放。使用 `count_only=True` 可以只计算命中总数。[接口与限制](general/README.md)

通用搜索的 [Gosper 滑翔机枪实例](general/gosper_recovery.json) 从 34 个确定活格和 4 个未知格出发，利用第 30、34 代的局部观测，唯一确定需要补活 `(14,5)`、`(22,1)`。第 30 代的枪体恢复原状，并多出一枚沿对角线移动的滑翔机。[多时刻约束说明](general/README.md)

要保存某项 FPGA 查询的全部命中编号，可运行以下命令。文件每四字节表示一个小端无符号种子编号，原生读取器使用固定的 32 KiB 缓冲区。

```sh
python3 -m fpga.export_ids examples/glider.json gliders.u32
```

## 重建和核验

在 PYNQ 板上构建 ARM 组件可运行 `sh build_arm.sh`。通用求解器使用 Ubuntu armhf 的 MiniSat 包，可通过 `sh general/install_minisat.sh` 安装到本项目内部。

Vivado 2026.1 使用 `fpga/build.tcl` 为 `xc7z020clg484-2` 生成同名 BIT/HWH、布线后时序及利用率报告。运行脚本时提供空的构建目录，临时文件可放在项目之外。寄存器、仿真与周期计算见 [FPGA 设计说明](fpga/README.md)。

```sh
python3 -m cpu.check
python3 exact/check.py ./exact/life-exact --extended
python3 bench/check_pl.py
# 运行含导出、ARM、SAT 和 FPGA 的完整实板验收
python3 bench/verify.py
```

与已有工具的对照采用 Golly QuickLife 的 C++ 内核，版本为 `53bdb74e48cd0792f87a2e3e6a5bb0c5d7d5af0e`。每批在同一无限平面放置最多 1,024 个相互隔离的种子，双核分工。五细胞查询只生成符合人口的组合。所有后端必须给出相同的命中数。可在板上重建并重跑。

```sh
work_dir=$(mktemp -d)
git clone https://github.com/AlephAlpha/golly.git "$work_dir/golly"
git -C "$work_dir/golly" checkout 53bdb74e48cd0792f87a2e3e6a5bb0c5d7d5af0e
sh bench/build_quicklife.sh "$work_dir/golly" "$work_dir/quicklife"
python3 bench/measure.py --quicklife "$work_dir/quicklife"
```

## 许可证

本项目原创源码使用 [Apache License 2.0](LICENSE)。第三方工具及构建依赖见 [NOTICE](NOTICE)。
