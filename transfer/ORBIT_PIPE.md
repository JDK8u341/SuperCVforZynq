# 在 8×8 框内搜索振荡器与飞船

`transfer.orbit_pipe` 在给定模板下穷尽初态，返回解数和按位图数值排序的最小初态。坐标从左上角起，横向向右、纵向向下。每代及目标平移后的末态都必须在矩形内，外面是无限死背景。可运行时更换二态 Moore 邻域的外总和或各向同性非总和规则，要求规则不含 B0。

```sh
python3 -m transfer.orbit_pipe examples/c6_pipe.json
python3 -m transfer.orbit_pipe examples/glider_pipe.json
```

第一条命令在 `B2cin3aijy6c/S02-in3i` 下扫描 32,768 个初态，找到 **20 个六代向右移动一格的初态**。最小解的第三行位图是 22，其余行是零。计数分别计入不同坐标和初相。这项测试采用 5S 档案收录的规则并重新搜索；它没有施加灰船所需的内部结构约束。[c/6 样例](../examples/c6_pipe.json) · [5S 原始档案](https://github.com/AforAmpere/sssss/blob/dd9a9be1efc54395d57124d6945f4cb9503c18c6/data/Orthogonal%20ships.sss.txt)

矩形各边为 1–8，周期为 1–6，`displacement` 的两个分量各取 −1、0 或 1。位移为零时筛选最小周期，`statorless: true` 进一步要求所有相位的活格交集为空。位移非零时判断整图在指定代数后的精确平移。模板字符 `#`、`.`、`?` 分别指定初态活格、死格和自由格，模板中的死格在后续相位可以变活。`--max-candidates N` 可搜索数值顺序的一个前缀，输出的 `exhaustive` 表明是否穷尽。8×8 框内有 64 个自由格时，直接枚举需要处理 2⁶⁴ 个候选。

## 硬件与算法

硬件将六代演化展开。每一级并行更新整个 8×8 图案和一格外圈，查询同一份 512 项规则表；后一拍检查越界、回归、平移和定子。候选按自由位子集的升序产生，第一条命中就是最小解。相邻候选可同时处在不同代，每次扫描 N 个候选，常驻规则下使用 N+12 个 PL 时钟；166.667 MHz 版首次载入规则另用 513 拍。分段查询在段尾排空流水线，段间保留枚举位置和累计结果。数据存放在寄存器及分布式 RAM，此位流不访问外部 DDR。

历史版本布线后 142.857 MHz 的建立／保持裕量为 +0.003／+0.054 ns，使用 10,744 个 Slice LUT 和 4,831 个寄存器。实板把同一位流设置为 100、125 和 142.857 MHz，32,768 候选的已知 c/6 搜索分别测得 383.39、316.45、283.56 µs。各频率返回相同的 20 个解计数和最小初态。[时序](output/orbit_pipe143_timing.rpt) · [资源](output/orbit_pipe143_utilization.rpt) · [100 MHz](results/orbit_pipe_clock_10.json) · [125 MHz](results/orbit_pipe_clock_8.json) · [142.857 MHz](results/orbit_pipe_clock_7.json)

### 166.667 MHz 实板结果

规则表的写数据、地址和使能增加一级寄存器后，通用核在 166.667 MHz 达到 +0.075 ns 建立、+0.053 ns 保持裕量，使用 10,676 个 Slice LUT 和 4,785 个寄存器。对同一布线检查点施加 200 MHz 约束时，建立裕量为 −0.925 ns。板上从实际 IO PLL 与分频寄存器读到 166.666665 MHz。[时序](output/orbit_pipe_timing.rpt) · [资源](output/orbit_pipe_utilization.rpt) · [分频扫描](results/orbit_pipe167_clocks.tsv) · [AMD 高扇出网络设计指南](https://docs.amd.com/r/en-US/ug949-vivado-design-methodology/Optimizing-High-Fanout-Nets)

| 同一新版位流及模板 | 100 MHz | 125 MHz | 142.857 MHz | 166.667 MHz |
|---|---:|---:|---:|---:|
| 已知正交 c/6，20 解，µs | 380.26 | 316.36 | 285.61 | 249.98 |
| 指定规则静物，268 解，µs | 708.95 | 579.57 | 519.42 | 447.37 |
| Conway 对角 c/4，16 解，µs | 708.81 | 578.38 | 520.87 | 446.36 |

数据包含返回计数和最小解的同步开销。前三列各取 15 次中位数，最高频率取三个进程各 15 次的中位数的中位数。所有频率核对同一组 16 个独立穷举结果。P1／P2 模板另可使用带局部剪枝的专用位流。[100 MHz](results/orbit_pipe167_sweep_10.json) · [125 MHz](results/orbit_pipe167_sweep_8.json) · [142.857 MHz](results/orbit_pipe167_sweep_7.json) · [166.667 MHz 首轮](results/orbit_pipe167_board_r1.json) · [P1／P2 局部剪枝](ORBIT_SPLIT.md)

## 大框的可分解模板

命令行添加 `--factor` 可处理更大的矩形。它把初态中可能为活的格子按距离分组。周期为 P 时，切比雪夫距离大于 2P 的两组在前 P 代的影响范围不相交。每组在包含可能相位的局部矩形内搜索，靠近全局边界时按原矩形裁切。当前要求每个局部矩形的两边均不超过 8；大框内连成一片的自由格会超出容量。

对于振荡器，程序分别搜索目标周期的约数，由各分量最小周期的最小公倍数确定组合周期。可以为空的分量另有一个空状态，整体空解会被排除。飞船的非空分量必须都按同一位移移动。相同模板的位置平移等价，单次调用中只扫描一次，然后在 ARM 上组合任意精度计数和全局最小种子。结果中的 `rows` 均按实际矩形逐行输出。整块搜索的打包种子使用固定行宽 8，分解模式按实际全局行宽打包。

指定规则 44×20 的例子含八组相隔足够远的 4×4 自由格，共 128 个未知位。一个局部框有 333 个非空静物初态，整体解数为 **334⁸−1，即 154,871,581,942,050,570,495**。PL 只扫描 65,536 个局部候选。另一个 81×41 例子含 200 个彼此独立的自由格，在 `B/S012345678` 下仅需扫描两个局部候选，返回 2²⁰⁰−1。此类结果也能用桌面后端复用相同的分解。[大框模板与预期结果](results/orbit_factors_oracle.json) · [实板输出](results/orbit_factors_board_r1.json)

## 实测与选型

下表保留 142.857 MHz 版准备好模板后的单次完整查询时间，单位 µs，包含同步、计数和最小初态的返回。每端三轮独立进程，轮内丢弃一次预热、测 15 次，取三个中位数的中位数。桌面用四格行查表，CPU 分片枚举、CUDA 并行枚举；三端独立计算解数及最小初态。规则转换、首次查询和重复查询时间分别保留在原始记录中。

| 规则与模板 | 解数 | PL | Ryzen 单线程 | Ryzen 8 线程上限 | RTX 4060 Laptop |
|---|---:|---:|---:|---:|---:|
| 指定规则，8×8 无定子 P2，15 个自由格 | 28 | 281.3 | 1,611.5 | 602.9 | 34.3 |
| 指定规则，8×8 静物，16 个自由格 | 268 | 511.4 | 1,696.0 | 596.0 | 37.7 |
| Conway，8×8 对角 c/4，16 个自由格 | 16 | 511.1 | 5,915.9 | 1,685.1 | 64.2 |
| 5S 规则，8×8 正交 c/6，15 个自由格 | 20 | 281.6 | 4,129.3 | 996.9 | 53.0 |
| 指定规则，8×8 正交 c/6，15 个自由格 | 0 | 281.2 | 4,050.0 | 1,047.7 | 54.0 |
| 指定规则，44×20 可分解静物 | 334⁸−1 | 602.5 | 751.8 | 470.0 | 38.0 |

指定规则为 `B2en3-an6n8/S2345a`。原板 100 MHz 逐格引擎枚举同一无定子 P2 模板，取全部图案并归约成计数和最小解，用时 7,345.1 µs。它在 ARM 上逐个回放解。新版在 PL 上完成归约，端到端快 26.1 倍。这项任务 RTX 仍比新 PL 快 8.2 倍。模板把整个初态固定时同样有反例，Ryzen 单线程核验已知滑翔机用 1.8 µs，PL 用 50.8 µs。寻找大面积连续未知区域中的远距离飞船时，可采用按行和局部相容性扩展部分图案的算法；其搜索空间与这里的有界初态枚举不同。[三轮汇总及每轮文件](results/orbit_pipe_summary.json) · [原板 DFS](results/orbit_previous_dfs.json) · [Eppstein 的飞船搜索论文](https://arxiv.org/abs/cs/0004003)

## 复现

```sh
vivado -mode batch -source transfer/build.tcl -tclargs build/pipe build/pipe/out orbit_pipe 166.666667
vivado -mode batch -source transfer/qualify_clock.tcl -tclargs build/pipe/life.runs/impl_1/system_wrapper_routed.dcp build/pipe/clocks 5 6 7 8 10
python3 -m transfer.stage_clock build/pipe orbit_pipe build/pipe/clocks 6 transfer/output
sh build_arm.sh
c++ -x c++ -std=c++17 -O3 -pthread -shared -fPIC transfer/orbit_reference.cu -o /tmp/orbit_cpu.so
nvcc -std=c++17 -O3 -shared -Xcompiler -fPIC transfer/orbit_reference.cu -o /tmp/orbit_cuda.so
python3 -m transfer.benchmark_orbit_pipe truth.json --generate
python3 -m transfer.benchmark_orbit_pipe board.json --reference truth.json --repeats 15
python3 -m transfer.benchmark_orbit_pipe cpu.json --reference truth.json --library /tmp/orbit_cpu.so --workers 8 --repeats 15
python3 -m transfer.benchmark_orbit_pipe gpu.json --reference truth.json --library /tmp/orbit_cuda.so --repeats 15
python3 -m transfer.benchmark_orbit_factors factors.json --generate
python3 -m transfer.benchmark_orbit_factors wide.json --reference factors.json --repeats 15
```

第二条命令在同一个已布线检查点上重新分析各时钟约束。第三条命令将通过时序的分频值写入 PYNQ 使用的 HWH 元数据。
