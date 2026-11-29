# 有界搜索的逐层压缩与实板对照

`pl-layered` 支持原行转移搜索器的 P1、最小 P2、无定子 P2 和 Hensel 规则。可以在初态任意位置指定必须活或必须死的格点。在 PYNQ 从仓库根目录运行 `python3 -m exact.query examples/int_frame_p2.json --engine pl-layered`，会列出 3×5 框中满足两个指定格约束的全部 11 个最小二周期初态。设 `count_only` 为 `true` 可仅返回计数。`initial` 也可用 `#`、`.`、`?` 表示活、死和未知格。

## 逐层编译

每一层从上一步的状态编号生成一个带权表达式。编译器去掉无法从全零边界到达的前驱，把依赖同一组前驱、权重也相同的状态折叠到同一个编号。两个半框各自应用初态模板约束；上下方向的表达式在同一层共享编号。最后从能够配对的中间行向回追溯，删除没有贡献的表达式。这些步骤构造指令图，所有数值的乘加及最后的点积都在每次查询时重新执行。

对于指定规则的 8×8 静物，原位流每次读取 1,449,584 个 64 位字；逐层编译后读取 376,976 个字。标记每层末尾的指令让 PL 在翻转 BRAM 前等待写入完成，后续已发出的 AXI 突发可以继续排队。对比原设计，DMA 数据量下降 74.0%。同为 100 MHz，完整查询从 14.55 ms 降到 3.80 ms。[原设计](results/row_native_board.json) · [编译后的实际字数](results/layered_compile.json)

## 七项同算法对照

下表为常驻会话从提交至计数读回的 31 次中位数，单位 µs。CPU 为单线程 Ryzen 7 8745H，GPU 为 RTX 4060 Laptop。三端执行同一份逐层表达式及中间行配对。改变高度需要新的逐层程序，普通行转移格式仍可跨高度复用。桌面编译时间、板端载入时间及每次独立采样分别记录在原始文件内。

| 规则和任务 | 初态数 | 原 PL 100 MHz | 逐层 PL 100 MHz | 逐层 Ryzen | 逐层 CUDA |
| --- | ---: | ---: | ---: | ---: | ---: |
| Conway 8×8 静物 | 4,782,724 | 2,546.61 | 298.36 | 20.40 | 25.60 |
| Conway 5×10 二周期 | 39,580 | 105.93 | 42.94 | 2.80 | 64.00 |
| Conway 8×8 无定子二周期 | 2 | 19.73 | 19.01 | 0.90 | 33.70 |
| 指定规则 4×4 静物 | 333 | 27.53 | 20.09 | 1.30 | 35.70 |
| 指定规则 8×8 静物 | 225,249,715,007 | 14,546.74 | 3,799.08 | 532.80 | 47.20 |
| 指定规则 3×5 二周期 | 62 | 28.53 | 23.12 | 1.70 | 109.20 |
| 指定规则 4×4 无定子二周期 | 22 | 18.33 | 19.24 | 1.70 | 49.60 |

指定规则均为 `B2en3-an6n8/S2345a`。Ryzen 和 CUDA 也受益于逐层简化。对于指定规则的 8×8 静物，CUDA 从 112.70 µs 降到 47.20 µs。比较硬件时应把这项软件改进也计入基线。规模较小的 4×4 无定子查询在 100 MHz 板上仍以原位流更快。[逐层实板](results/layered_board.json) · [逐层 Ryzen](results/layered_ryzen.json) · [逐层 CUDA](results/layered_cuda.json)

## 在同一份位流上改变时钟

将 BRAM 输出与乘法之间加一级寄存器，宽乘积分为高低两部分，并用显式双端口 XPM 保存两组计数。142.857 MHz 实现占用 1,048 个 LUT、1,083 个触发器、64 个 BRAM tile 和 9 个 DSP。布线后的建立、保持裕量分别为 +0.664 ns、+0.051 ns。[时序报告](output/layered_fast_timing.rpt) · [资源报告](output/layered_fast_utilization.rpt)

同一次下载、同一批规则图，按 100 → 111.111 → 125 → 142.857 MHz 升频，再降回 100 MHz。每档每个方向测 31 次，含分频寄存器读回和 4 个查询每次的结果校验。下表合并两个方向的 62 次采样，列出端到端中位数，单位 µs。

| FCLK0 | 指定规则 8×8 静物 | Conway 8×8 静物 | Conway 5×10 P2 | 指定规则 4×4 无定子 P2 |
| --- | ---: | ---: | ---: | ---: |
| 100 MHz | 3,802.26 | 298.94 | 43.11 | 18.21 |
| 111.111 MHz | 3,429.09 | 270.30 | 40.66 | 18.31 |
| 125 MHz | 3,087.03 | 245.13 | 38.17 | 18.13 |
| 142.857 MHz | 2,706.67 | 216.71 | 35.63 | 18.24 |

指定规则的大框快了 1.405 倍。100 和 142.857 MHz 时，PL 本身分别约需 377,693 和 383,412 个时钟；提频后出现了更多 AXI 等待周期。小框的约 18 µs 主要花在 ARM 提交和读回。另一项小框条件匹配位流在 111.111 MHz 建立裕量为 +0.500 ns，125 MHz 为 −0.500 ns。仅在通过时序的 100 和 111.111 MHz 运行；每个频率每个方向测 501 次，4×4 静物的收益约半微秒。[逐层位流全部采样](results/clock_layered143.json) · [小框位流全部采样](results/clock_signature111.json)

一次高频试作通过了静态时序和行为级仿真，但实板把两个同时在流水线中的目标地址混淆。两行微程序的预期结果为 16，第一版综合网表和实板均返回 0。改用 XPM 并在网表上跑同一回归后得到 16，随后四个频点通过实板核对。限定频率以完整实板验证为准。[网表回归](ram_regression.sv)

142.857 MHz 布线的关键路径来自 PS 的 HP0 读数据到 BRAM 地址。对原有布线施加 6 ns 约束得到 −0.336 ns 建立裕量。为达到 **166.667 MHz**，第二版增加了一个 HP0 输入寄存器，延迟一拍传递指令及有效位，同时延长层间的流水线排空时间。最终实现使用 1,049 个 LUT、1,137 个触发器、64 个 BRAM tile 和 9 个 DSP，6 ns 周期下建立与保持裕量分别为 **+0.077 ns、+0.039 ns**。[最终时序](output/layered_167_timing.rpt) · [最终资源](output/layered_167_utilization.rpt)

在这一份最终位流上重新做双向扫频，五个频点共计 1,240 次计时查询，全部计数通过。指定规则 8×8 静物的加速中，逐层编译贡献约 3.83 倍，单独把最终位流从 100 MHz 提至 166.667 MHz 又贡献 **1.63 倍**。两项合计相对最初 14.55 ms 约为 6.23 倍。[五个频点的逐次数据](results/clock_layered167.json) · [被淘汰的硬件试作](results/clock_rejected.json)

| 最终位流的 FCLK0 | 指定规则 8×8 静物，µs | Conway 8×8 静物，µs | Conway 5×10 P2，µs | 指定规则 4×4 无定子 P2，µs |
| --- | ---: | ---: | ---: | ---: |
| 100 MHz | 3,798.77 | 298.24 | 43.68 | 18.62 |
| 111.111 MHz | 3,425.37 | 270.47 | 41.00 | 18.56 |
| 125 MHz | 3,084.91 | 245.05 | 38.77 | 18.46 |
| 142.857 MHz | 2,704.46 | 216.89 | 36.18 | 18.37 |
| **166.667 MHz** | **2,333.14** | **189.22** | **33.55** | **18.19** |

在这份布线上将时序约束收紧至 5 ns（200 MHz），最差建立裕量为 **−0.923 ns**。166.667 MHz 版本的七项完整基准及七项不同高度查询均通过核对，指定规则 8×8 静物用时 2.334 ms。[原布线的 200 MHz 时序报告](output/layered_200_rejected_timing.rpt) · [各频点的时序裕量](results/ingress_clock_limits.tsv) · [166.667 MHz 七项板端基准](results/layered_board167.json)

## 200 MHz 的布局布线和实板记录

原有 5 ns 关键路径从 HP0 输入寄存器通往 BRAM 地址，有 4.709 ns 花在布线上，占数据路径延迟的 92.2%。从同一个优化后网表重新布局，提高长连线的代价，进行高扇出物理优化，然后重新布线。200 MHz 建立裕量 **+0.101 ns**，保持裕量 **+0.066 ns**。板上 IO PLL 为 1 GHz，FCLK0 总分频为 5。[实现脚本](reroute_layered.tcl) · [实现时序](output/layered_200_timing.rpt) · [Vivado 布局指令](https://docs.amd.com/r/en-US/ug904-vivado-implementation/Available-Directives)

同一份新位流从 100 MHz 扫到 200 MHz 再扫回，六个频点、四类查询，每点每类 62 次，共 1,488 次计时，均与已知计数相符。下表合并两个方向的样本并取中位数，含 ARM 提交及结果读回。[双向扫频原始数据](results/clock_layered200.json)

| FCLK0 | 指定规则 8×8 静物 | Conway 8×8 静物 | Conway 5×10 P2 | 指定规则 4×4 无定子 P2 |
| --- | ---: | ---: | ---: | ---: |
| 100 MHz | 3,799.00 µs | 298.22 µs | 43.41 µs | 18.03 µs |
| 166.667 MHz | 2,332.52 µs | 189.02 µs | 33.23 µs | 17.70 µs |
| **200 MHz** | **1,954.71 µs** | **160.95 µs** | **30.63 µs** | **17.61 µs** |

指定规则 8×8 查询读 3,015,808 字节，200 MHz 下的端到端有效指令带宽为 1.54 GB/s。100 到 200 MHz 加速 1.94 倍，166.667 到 200 MHz 加速 1.19 倍。同任务桌面 CUDA 用时 47.20 µs，Ryzen 用时 532.80 µs。无定子小框的 PL 指令很短，频率翻倍给公开接口带来的收益只有 0.42 µs。[同算法 CUDA](results/layered_cuda.json) · [同算法 Ryzen](results/layered_ryzen.json)

独立运行七项公开基准并改变一次高度，十四个计数均通过核验；模板查询输出 11 个最小二周期初态。七项中，PL 在五项短查询快于已测 CUDA，Ryzen 在全部七项快于 PL。将同一份布线的约束收紧到 250 MHz，1,567 个端点违反建立时间，最差裕量 −0.899 ns；实板最高验证频率为 200 MHz。[七项实板数据](results/layered_board200.json) · [模板解集](results/layered_frame200.jsonl) · [250 MHz 时序报告](output/layered_250_timing.rpt)

## 完整搜索的部分和复用

`pl-factored` 在同一份 200 MHz 位流上运行。它在逐层指令图中寻找反复相邻的带权前驱，把共享的部分和写入 BRAM，再让多行读取同一个中间结果。每轮按带填充的实际 64 位指令字数决定是否保留。偶数高度的两个乘数来自同一层，因而可以把 `A×B` 与 `B×A` 的重复合并。编译器把可整除的重复次数吸收到端点的系数里；用逐层上界保证放大的半框计数仍能用 32 位表示。奇数高度继续分别读取两层，保留其不同的数值语义。

下表为同一进程分别准备原程序和新程序后，每种交替执行 62 次的端到端中位数。PL 两种程序使用同一份位流。Ryzen 和 CUDA 执行同样的符号分解，所有后端返回同一计数。表中 8×7 表示沿宽度 8 编译、传递 7 行；正常查询入口会优先选较短边作为宽度。[板端原始数据](results/factor_compare_board.json) · [Ryzen](results/factor_compare_ryzen.json) · [CUDA](results/factor_compare_cuda.json)

| 精确计数任务 | 原 PL，µs | 新 PL，µs | 新 Ryzen，µs | 新 CUDA，µs | 非空初态数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 指定规则 8×8 | 1,956.04 | **1,288.59** | 601.05 | 48.75 | 225,249,715,007 |
| Conway 8×8 | 162.48 | **94.71** | 21.90 | 66.35 | 4,782,724 |
| 指定规则 8×7 | 1,876.35 | **1,760.49** | 620.45 | 206.50 | 6,749,660,773 |
| 指定规则 8×8，四个固定格 | 1,421.14 | **1,081.17** | 410.40 | 125.90 | 27,442,377,328 |

指定规则 8×8 完整查询每次从 DDR 读取 246,960 个指令字，原来是 376,976 个，少 34.5%。每次查询均在 PL 重算所有部分和、乘积与最终计数。另有一次性准备成本：该程序在工作站生成并校验读回共用 5.00 秒，板端从预编译程序准备会话内查询用 0.161 秒。默认非标规则搜索在已有对应压缩程序时会自动选用；也可以在 PYNQ 显式指定 `--engine pl-factored`。[程序大小与散列](results/factor_compare_compile.json) · [默认入口实测](results/factor_auto.jsonl)

单层若超过 BRAM 的 32,768 状态，编译器可固定一个未知格，分解成该格分别为活和死的两个互斥模板。两个 PL 计数相加得到原查询结果。指定规则 8×8，要求 `(2,2)` 活、`(6,5)` 死时，原程序超过单个存储区容量。新引擎用两个程序返回 **35,918,673,600**，与在桌面上逐行遍历未压缩状态图、使用任意精度整数的结果一致。预编译子模板存在时，板端准备两个程序用 0.296 秒，31 次完整查询中位数 **1.960 ms**。没有与规则匹配的程序时仍需编译；分支数量取决于模板和容量。[独立参考](results/factor_capacity_reference.json) · [实板计数](results/factor_capacity_cached.json)

```sh
python3 -m transfer.pack B2en3-an6n8/S2345a 8 --layer-height 8 --factored
python3 -m transfer.benchmark_factor transfer/results/factor_compare_compile.json --compile
python3 -m transfer.benchmark_factor board.json
python3 -m exact.query examples/int_frame_p2.json --engine pl-factored
```

使用带模板的预编译时，在 `transfer.pack` 命令加 `--template pins.json`，文件内容例如 `{"on":[[2,2]],"off":[[6,5]]}`。把生成的全部 `.factor` 文件放入板端 `transfer/programs/`。桌面比较复用 `transfer/reference.cu` 的 CPU 和 CUDA 库，运行 `transfer.benchmark_factor` 时传入 `--dll`。

## 中间两行常驻查询

独立的 `seam.bit` 会把中间两行所需的计数保留在 PL 的 BRAM 中，之后可以改变这两行的活格、死格要求。数据按上下两种行序排列，ARM 选择较短的候选区间。PL 对区间内的每一组行精确匹配掩码并累加。对高度为 8 的正方形，中间两行的零基纵坐标是 3 和 4。普通最小二周期还要减去固定点，因此每批要分别计算两张图。

```python
import numpy as np
from transfer.seam import encode, session
rule = "B2en3-an6n8/S2345a"
with session(rule, 8, 8) as search:
    queries = [encode(8, 8, {"on": [[1, 3]], "off": [[5, 4]]}),
               encode(8, 8, {"on": [[2, 4], [6, 3]]})]
    counts, cycles = search(np.array(queries, dtype="u4"))
```

实测使用不断变化的查询，单条、批量分别有 32、4,096 组不同掩码。桌面另外实现了按行对聚合后的前缀和算法。所有返回值逐项通过独立的完整行转移表核验。单条查询板端、Ryzen、CUDA 分别为 279.09、6.40、71.60 µs；一批 128 条分别为 8.795、0.012、0.312 ms。三端均把准备及首次查询和后续查询分开计时。对于此类反复筛选，当前 Ryzen 前缀和算法更快。[PL 原始记录](results/seam_native_board.json) · [Ryzen](results/seam_ryzen.json) · [CUDA](results/seam_cuda.json)

### 四组 BRAM 常驻中间行计数

在固定规则、尺寸和周期的会话中，ARM 先算出每一种中间行组合对应多少初态。8×8 框有 65,536 种行组合，64 位计数表占 512 KiB。两行各取一位选 BRAM 组，PL 每拍同时读四个候选计数。每次换模板只枚举模板留下的自由位。活格、死格和未知格都可在这两行中改变；其他位置的模板可交给逐层引擎。支持最小 P2 和无定子 P2，受有界行图编译容量限制。单条查询通过寄存器传入掩码，一批 2 至 128 条通过 HP0 读入。最终位流工作在 111.111 MHz，使用 128 个 BRAM tile、1,630 个 LUT，建立和保持裕量分别为 +0.866 ns、+0.055 ns。[内核](marginal_core.v) · [时序](output/marginal_111_timing.rpt) · [资源](output/marginal_111_utilization.rpt)

同一批持续变化的查询，三端使用相同行组合计数和自由位枚举，CUDA 每个掩码由一个 warp 协作。表中时间包含提交和读回，单条取 32 次中的后 31 次中位数，128 条取 32 批中的后 31 批中位数。板端第一次打开会话并准备表为 4.57 s，同一进程第二次为 0.68 s。首次提交分别为 123.49 和 518.36 µs。更换规则、周期或框尺寸须重新准备表。若只做一次无约束计数，直接运行 200 MHz 逐层核更快。

| 持续变化的约束 | 上一版 PL | 四组 BRAM PL | 同算法 Ryzen | 同算法 CUDA |
| --- | ---: | ---: | ---: | ---: |
| 单条 | 279.09 µs | **51.68 µs** | 4.10 µs | 48.30 µs |
| 一批 128 条 | 8,794.53 µs | **362.44 µs** | 15.30 µs | 90.80 µs |

批量板端相比原筛选加速 24.3 倍。Ryzen 的前缀和实现一批用时 12.20 µs。指定规则的两组查询输出与独立全宽图逐项验证后的摘要相同。另外在三种规则上，直接演化每个小框种子，覆盖 36 个会话、918 个掩码计数，包含转置、奇数高度、空结果和无定子约束。[最终板端原始记录](results/marginal_native111.json) · [Ryzen](results/marginal_ryzen.json) · [CUDA](results/marginal_cuda.json) · [实板穷举核验](results/marginal_brute111.json)

```python
import numpy as np
from transfer.seam import encode
from transfer.marginal import session

with session("B2en3-an6n8/S2345a", 8, 8) as search:
    q = encode(8, 8, {"on": [[1, 3]], "off": [[5, 4]]})
    counts, batch_cycles = search(np.array([q], dtype="u4"))
```

构建和比对可运行以下命令。桌面使用上文相应 CPU 或 CUDA 编译器构建 `transfer/marginal_reference.cu`，运行同一基准时附加 `--dll` 指向生成的库。板端已有的带 `_111` 后缀位流优先使用。

```sh
vivado -mode batch -source transfer/build.tcl -tclargs build/marginal111 transfer/output marginal 111.111111
python3 -m transfer.pack B2en3-an6n8/S2345a 8 --layer-height 8 --seam
python3 -m transfer.benchmark_seam result.json --marginal
python3 -m transfer.check_marginal --board
```

## 复现

```sh
vivado -mode batch -source transfer/build.tcl -tclargs build/layered transfer/output layered
python3 -m transfer.pack B2en3-an6n8/S2345a 8 --layer-height 8
python3 -m transfer.benchmark layered.json --layered
python3 -m transfer.check_layered --iverilog iverilog --vvp vvp
vivado -mode batch -source transfer/build.tcl -tclargs build/fast167 build/fast167/output layered 166.666667
python3 -m transfer.clock_sweep build/fast167/output/layered.bit clock.json
vivado -mode batch -source transfer/reroute_layered.tcl -tclargs build/fast167 build/route200 5
python3 -m transfer.stage_clock build/fast167 layered build/route200 5 transfer/output --rerouted
python3 -m transfer.clock_sweep transfer/output/layered_200.bit clock200.json
python3 -m transfer.check_layered --fast --input-register --iverilog iverilog --vvp vvp
vivado -mode batch -source transfer/build.tcl -tclargs build/seam transfer/output seam
python3 -m transfer.pack B2en3-an6n8/S2345a 8 --layer-height 8 --seam
```

将生成的 BIT、HWH 及 `.layers`、`.seam` 图文件放入板端对应目录。ARM 原生库通过仓库的 `build_arm.sh` 编译。已有 CPU 和 CUDA 构建命令也适用于逐层基准，运行 `transfer.benchmark` 时加 `--layered --dll`。小框穷举覆盖 192 组模板、朝向、规则和周期组合，同时核对完整坐标化解集。

板端已安装的默认逐层位流为 `transfer/output/layered_200.bit` 和同名 HWH。其他频率的位流可通过 `transfer.benchmark --bitfile` 显式选择。
