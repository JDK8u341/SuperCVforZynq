# 可换规则的首解搜索

反复在相同规则、尺寸和周期下更换初态模板时，可以预先在 PL 中建立合法初态索引，每批返回多组模板各自的最小初态。[批量模板与见证索引](INDEX.md)

输入一个矩形、规则、最小周期和可选的初态模板，板卡可以返回第一个图案、继续列出其余图案，或穷尽矩形证明无解。支持二态 Moore 八邻域的外总和与各向同性非总和规则，包括 `B2en3-an6n8/S2345a`。所有相位必须留在矩形内，外部为无限死背景，因此规则须满足 B0 关闭。各相位、平移和朝向按坐标分别计入。

```sh
python3 -m exact.query examples/statorless_frontier_p3.json --engine pl-frontier
```

这个例子在 `B2e3e4c/S0` 下寻找无定子的最小三周期。单引擎实板返回过 `rows=[5,0,5]`，即第一行和第三行的两个角为活格。无定子要求所有相位的活格交集为空。同一图案可能有不同合法初相和返回顺序。要搜指定的非标规则，可以用以下 JSON。

```json
{"rule":"B2en3-an6n8/S2345a","width":4,"height":4,"period":2,"statorless":true,"limit":1}
```

`period` 支持 1 至 4。可用 `initial` 的 `# . ?` 或 `on`、`off` 指定初态。去掉 `limit` 会列出整套解。最后一条记录的 `exhaustive=true` 表示已经穷尽；`stop=limit` 表示已获得请求数量，`stop=max_cycles` 表示已用尽查询的活动时钟预算。深搜大框的等待时间取决于规则和模板。

## 硬件怎样找解

- **逐格约束搜索** `pl-frontier` 支持边长各为 1–8。每次给一个格子同时分配全部相位的状态，它和前两行确定一个完整的 3×3 邻域。PL 对各相位并行查规则表，一次筛选多达 16 种赋值。剩余分支存在 BRAM，上下左右外圈随图案一起检查。遇到合法叶节点即可返回初态。
- **八路逐格搜索** `pl-frontier8` 把最前面的时间状态分配给互不重复的分支。一路找到解后，其他引擎在可恢复的位置停下。同一轮出现多个解时，仲裁器保留全部结果，调用者可以继续枚举。分支难度随规则而变化。
- **小框初态枚举** `pl-orbit4` 支持边长各为 1–4。它只枚举初态的自由位，在同一拍内演化整张图和外圈。每个初态最多走四代，越过边界、过早回到初态或灭绝都能提前结束。换规则时向寄存器写 16 个字，再用 512 拍加载并行读口的分布式规则表。同一规则连续查询会复用该表。

上述引擎的搜索状态都放在片上，八路版把分支栈分配到各自的 BRAM。它们的查询无需访问板载 PL DDR3。ARM 对返回图案执行独立前向演化，检查边界、模板、最小周期及定子。只求静物或二周期的**完整数量**时，已有的状态合并和计数硬件可以跳过逐个图案的读回。[完整计数实测](LAYERED.md)

## 常驻会话

```python
from transfer.frontier import session, BITFILE

query = dict(rule="B2en3-an6n8/S2345a", width=8, height=8, period=1,
             on=[[2, 2]], off=[[6, 5]])
with session(BITFILE) as submit:
    first = submit.prepare_first(query)
    seed, cycles = first()
    if seed is not None:
        rows = [(seed >> (8*y)) & 255 for y in range(query["height"])]
```

`prepare_first` 每次重新搜索，返回经过回放的初态或穷尽后的 `None`。若要逐个处理返回的图案或设置活动时钟上限，用 `submit(query)` 的迭代接口。板卡同一时刻由一个会话使用。加载位流、导入 PYNQ 以及首次编译规则的时间应按应用的启动方式另计。

## 复测

从仓库根目录用 Vivado 批处理构建，前两个参数分别为一个新的项目目录和输出目录。单路使用 `-tclargs build/frontier transfer/output frontier 100`，小框使用 `-tclargs build/orbit4 transfer/output orbit4 166.666667`，两者共用 `vivado -mode batch -source transfer/build.tcl`。把通过时序检查的成对 `.bit`、`.hwh` 置于板上 `transfer/output`，在板上执行 `sh build_arm.sh` 构建接口。扫频还需要同名的 `_timing.rpt`。

以下为同规则、同矩形、同约束下找到一个合法初态或证明无解的墙钟时间，单位为微秒。PL、Ryzen 7 8745H 和 RTX 4060 Laptop 分别做五轮常驻测量，表中取各轮中位数的中位数。板上每轮 31 次；桌面首轮 51 次、其余四轮各 31 次。桌面两列在 8×8 使用逐格深搜，在小框使用与 `pl-orbit4` 相同的初态枚举。两种桌面算法的结果都保存在原始记录中。计时包括查询提交、取回行位图和成功结果的原生回放。

| 查询 | 单路深搜 100 MHz | 八路深搜 90.909 MHz | 小框演化 166.667 MHz | Ryzen | CUDA | rlifesrc 库 |
|---|---:|---:|---:|---:|---:|---:|
| 指定规则，8×8 静物 | 80.0 | 64.4 | — | 10.0 | 94.5 | 3,133.7 |
| 指定规则，8×8 静物，固定两个格 | 64.9 | 65.8 | — | 5.8 | 121.9 | 3,057.7 |
| 指定规则，4×4 最小 P2 | 101.9 | 62.3 | 60.9 | 5.1 | 51.6 | 3,032.9 |
| Conway，3×3 最小 P2 | 96.5 | 101.1 | 59.0 | 8.3 | 49.3 | 18.5 |
| Conway，3×3 最小 P3，无解 | 992.1 | 870.8 | 35.0 | 30.8 | 40.1 | 29.3 |
| B345/S25，3×3 无定子最小 P4 | 7,006.1 | 164.1 | 63.2 | 18.7 | 56.6 | — |
| 指定规则，3×3 无定子最小 P2 | 63.0 | 57.1 | 58.6 | 4.2 | 39.3 | — |

八路版使用 8,760 个 Slice LUT 和 16 个 BRAM tile。最初逐通道串联的 32 位最大值统计成为长路径；在各路搜索结束后复用一个比较器逐拍取最大值，使 90.909 MHz 布线在建立和保持上分别有 +0.305 ns 和 +0.042 ns 裕量。同一布线在 100 MHz 的建立裕量为 −0.695 ns。分支前缀还会改变首个解出现的位置，因此八路对无定子 P4 的首解提速不代表穷举也有相同比例的提升。[八路五轮](results/frontier8_first_rounds.json) · [实板完整解集](results/frontier8_exhaustive.json) · [同位流扫频](results/frontier8_clocks.json) · [资源](output/frontier8_utilization.rpt)

“指定规则”为 `B2en3-an6n8/S2345a`。rlifesrc 库一轮 31 次，包含建立新搜索世界、求解和 RLE 输出，独立 RLE 复核在计时后进行。它在这组非标规则上大部分时间花在建模，单看建模完成后的求解会明显更短。PL 首次打开会话和加载位流约 4.6–4.9 秒。CUDA 的驱动状态会影响短查询，各轮结果保留在记录中。[单路五轮](results/frontier_first_final_rounds.json) · [小框五轮](results/orbit4_first_final_rounds.json) · [桌面两算法五轮](results/desktop_witness_rounds.json) · [公开库的建模和求解](results/frontier_rlifesrc_library.json)

在同一小框位流上将 FCLK 从 83.333 升至 166.667 MHz，并反向复测。Conway 的 3×3 无解证明始终需要 1,402 个活动时钟，正向扫描时常驻接口从 45.3 降到 36.2 微秒。无定子四周期首解只需 324 个活动时钟，正向从 35.7 降到 33.0 微秒。扫频使用返回压缩初态的接口，表格中的基准还包含将初态转换为行列表的耗时。该位流使用 1,219 个 Slice LUT，无 BRAM，占用约 2.29% LUT，建立裕量 +0.029 ns、保持裕量 +0.053 ns。[双向扫频与位流哈希](results/orbit4_clocks.json) · [时序](output/orbit4_timing.rpt) · [资源](output/orbit4_utilization.rpt)

在指定非标规则的 3×3 区域，实板穷尽得到无定子最小 P2 的 8 个初态，最小 P3 和 P4 均为零。其他规则提供了阳性验证，`B2e3e4c/S0` 的最小无定子 P3 有 3 个初态，`B345/S25` 的最小无定子 P4 有 8 个。[独立穷举和小框实板的 24 组核对](results/orbit4_exhaustive.json) · [单路实板](results/frontier_exhaustive.json)

```sh
python3 -m transfer.check_frontier check.json
python3 -m transfer.benchmark_frontier times.json --first --repeats 31
python3 -m transfer.clock_sweep transfer/output/frontier.bit clocks.json --samples 31
```

八路和小框测试分别加 `--farm` 和 `--orbit`。RTL 仿真使用 `--iverilog iverilog --vvp vvp`。每种硬件均与独立程序逐图案比对完整小框解集，覆盖无解、指定活死格、有定子、无定子以及最小周期 1 至 4。单引擎常驻与裸 CLI 的差别，见[常驻首解](results/frontier_first_board.json)、[返回 JSON 记录](results/frontier_prepared_board.json)和[原先需要构建完整图的入口](results/frontier_old.json)。

桌面版本使用相同规则表，按算法选择逐格深搜或初态枚举。两个后端与板卡共用 C 前向回放，测试脚本还会独立验证每个返回初态。下面是 Linux 构建示例，CUDA 架构参数按使用的显卡设置。

```sh
c++ -x c++ -std=c++17 -O3 -shared -fPIC transfer/frontier_reference.cu -o /tmp/frontier_cpu.so
nvcc -std=c++17 -O3 -Xcompiler -fPIC -shared transfer/frontier_reference.cu -o /tmp/frontier_cuda.so
python3 -m transfer.first examples/statorless_frontier_p3.json --library /tmp/frontier_cpu.so --orbit
python3 -m transfer.benchmark_frontier cpu.json --dll /tmp/frontier_cpu.so --repeats 31
python3 -m transfer.benchmark_frontier gpu_small.json --dll /tmp/frontier_cuda.so --orbit --repeats 31
```

公开软件基线包括 LLS/PicoSAT 和 rlifesrc 0.6.1。rlifesrc 源码中的搜索顺序同时考虑空间和时间维度。本项目另用直接链接上游库的 Rust 适配器，逐次新建搜索世界，分别记录建模加求解、以及仅求解和 RLE 输出的耗时。各搜索器可以返回不同的合法初态。无定子项目只列出实现了相同谓词的对照。[上游搜索顺序](https://alephalpha.github.io/rlifesrc-doc/src/rlifesrc_lib/config/search_order.rs.html) · [Rust 适配器](rlifesrc_timing.rs) · [库内计时](results/frontier_rlifesrc_library.json) · [rlifesrc CLI](results/frontier_rlifesrc.json) · [LLS CLI](results/frontier_lls.json)
