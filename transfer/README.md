# 可换规则的有界静物与振荡器搜索

需要取第一个图案、搜索最小三周期或四周期时，可以从直接输出初态的 PL 引擎进入。支持无定子与指定活死格。[首解算法、接口和实测](FRONTIER.md)

`pl-factored` 在现有 200 MHz 位流上把指定规则 8×8 完整静物计数从 1.96 ms 降到 1.29 ms，支持模板和无定子二周期。[同进程交替测量和容量扩展](LAYERED.md)

按深度合并状态的 `pl-layered` 引擎支持初态固定格模板。指定规则 8×8 静物用时从 14.55 ms 降到 100 MHz 的 3.80 ms，166.667 MHz 为 2.33 ms，重新布线至 200 MHz 后为 1.95 ms。200 MHz 位流已在六个频点上做过双向对照。[逐层算法、提频实测与可运行查询](LAYERED.md)

在 PYNQ 上从仓库根目录运行 `python3 -m exact.query query.json --engine pl-transfer`。下面的查询在指定 Hensel 规则下找出 4×4 内的全部无定子二周期初态，实板计数为 **22**。删除 `count_only` 可以输出每一个初态的行位图。也可以设置 `"limit": 3` 只取前三个。

```json
{"rule":"B2en3-an6n8/S2345a","width":4,"height":4,"period":2,"statorless":true,"count_only":true}
```

每个初态按坐标计数，平移、朝向、周期相位分别计入。所有相位及其外侧一圈都参与边界验证，矩形外为无限死背景。P1 表示非空静物，P2 要求最小周期恰为 2。无定子 P2 还要求两相活格交集为空。支持二态、八邻域、各向同性的外总和规则及 Hensel 正项和排除项。B0 规则需要另一种背景模型。面积上限为 64 格，编译器另有限制行字母表、可达图规模、边权和片上状态数的容量检查。可接受的最大宽度取决于规则和搜索类型。

## 按行搜索

状态由相邻两行组成。追加一行后，中间行所有格点的邻域已经确定。静物只记录一相，二周期同时记录两相，无定子查询直接从字母表去掉两相都活的符号。编译器用整行候选的位集求交，保留可接回全零边界的状态。具有相同带权后继分类且终止条件相同的状态合并。给定宽度及规则只需编译一次，查询高度仍是运行时参数。

PL 从全零行对开始推进半程，用上下反射对接两端，在片上累加积。奇数高度连接相邻的两个迭代层。对固定的两行边界，半程中紧邻边界的两行已被确定，其余内行的第一相决定第二相，覆盖面积 64 格时每个半程计数可用 32 位表示。最后的乘积与求和使用模 2⁶⁴ 算术，扣除空态或固定点后，非空初态数落在无符号 64 位范围内。全生存恒等规则的 2×32 反例测试专门覆盖原始总数等于 2⁶⁴ 的回绕情形。需要具体初态时，ARM 遍历保留坐标的原图，用逐格演化逐一验证。

此位流通过 HP0 从 **PS DDR** 顺序读取压缩转移和反射对。两组片上计数表占用 128/140 个 BRAM tile，整个设计使用 1,313 个 LUT、8 个 DSP。100 MHz 布线报告的建立、保持裕量分别为 +0.002 ns、+0.053 ns。独立的板载 PL DDR3 尚未进入这条数据通路，吞吐数据仅对应 HP0。板卡原厂 DDR3 MIG 示例为 16 位、2.5 ns，理论带宽不能代替本设计的实测。

## 实板与桌面对照

三端复用同一规则编译器、相同带权图和半程配对算法。Ryzen 7 8745H 运行单线程优化 C++，RTX 4060 Laptop 使用常驻显存和 CUDA Graph，Zynq-7020 使用常驻 DMA 缓冲、预先绑定的 MMIO 参数和 CPython 原生扩展。下表为完成一次完整计数并取回结果的 **31 次中位数，单位 µs**。三端均逐次重算，再改变高度并与全程任意精度整数 DP 比对。准备时间另计。此测试没有覆盖多线程 Ryzen。

| 规则与任务 | 非空初态 | Zynq PL + ARM | Ryzen | RTX | PL 准备规则图（秒） |
| --- | ---: | ---: | ---: | ---: | ---: |
| Conway 8×8 静物 | 4,782,724 | 2,546.61 | 460.60 | 42.50 | 18.95 |
| Conway 5×10 P2 | 39,580 | 105.93 | 9.10 | 57.20 | 2.78 |
| Conway 8×8 无定子 P2 | 2 | 19.73 | 1.20 | 41.70 | 2.94 |
| 指定规则 4×4 静物 | 333 | 27.53 | 1.40 | 22.60 | 0.13 |
| 指定规则 8×8 静物 | 225,249,715,007 | 14,546.74 | 2,483.60 | 112.70 | 48.55 |
| 指定规则 3×5 P2 | 62 | 28.53 | 2.50 | 61.50 | 0.18 |
| 指定规则 4×4 无定子 P2 | 22 | 18.33 | 0.70 | 27.70 | 0.09 |

指定规则为 `B2en3-an6n8/S2345a`。8×8 静物压缩后仍有 25,917 个状态类与 545,706 条带权边，PL 用约 145 万个时钟。对于这个密集查询，RTX 约快 129 倍。缩短提交路径对很小的图更有效，例如指定规则的 4×4 无定子 P2 从 129.46 µs 降至 29.42 µs，加入原生扩展后降至 18.33 µs。驻留计时不含 Python/PYNQ 导入、位流下载和规则图编译。首调、每次采样与 FPGA 周期见原始记录。[初版板端](results/board.json) · [预绑定板端](results/board_prepared.json) · [当前板端](results/row_native_board.json) · [Ryzen](results/ryzen.json) · [CUDA](results/cuda.json)

该密集任务在 HP0 上传输 11,596,672 字节。按 100 MHz、每拍 8 字节计算，完全没有空拍也需要 14.496 ms。实测 PL 内部 14.523 ms，当前格式已把这条通路用满约 99.8%。若仍用这份数据流，单独调高 AXI 突发效率对这 129 倍的差距帮助有限。时钟由板卡 33.333333 MHz 参考、IO PLL 反馈倍数 30 及 FCLK0 两级分频 5、2 确定，寄存器与墙钟一致。板载 PYNQ 自报 150 MHz，因此表中时延均直接测墙钟。[时钟寄存器](results/clock.json)

**首次准备可以跨机器复用。** 在工作站运行 `python3 -m transfer.pack B2en3-an6n8/S2345a 8`，把生成的 `transfer/programs/*.row` 放入板端的同名目录。正常查询先校验规则真值表、格式版本、长度及内容摘要，再将图装入 DMA 缓冲；缺少文件时直接编译。文件中只有与规则和宽度相关的转移，查询高度和结果不在文件中。这个 2,679,252 字节的图在桌面编译及写盘用时 2.201 秒，板上已安装文件时准备仅需 **0.138 秒**，现场编译需 **48.55 秒**。进入会话、位流下载和部署传输单列。七项查询使用图文件再次运行并改变高度，计数均相同。[编译文件记录](results/precompile.json) · [有文件的板端用时](results/row_packed_board.json)

逐层检查发现，8×8 指定规则前两层的 545,706 条边中，只有 80、2,422 条分别读到非零计数；第五层已有 523,974 条读到非零计数。逐层位流使用这一性质，删除不可达的边并合并等价子表达式。[逐层剖析](results/dense_profile.json) · [实板效果](LAYERED.md)

完整解集另测了指定规则的 3×3 静物。上游 LLS 6（提交 `8ba22e1`）与 PicoSAT 965 搜至 UNSAT，得到全部 45 个坐标化初态，独立进程内墙钟 0.221 秒。上游 rlifesrc 0.6.1（提交 `67be5ad`，Release 构建）加上放置、朝向展开及去重用了 0.0213 秒。PYNQ 走正常查询入口，由 PL 计数、ARM 重建与复核，单次 4.981 秒，包含首次导入 PYNQ。三端的排序初态摘要相同，逐种子穷举进一步核对了完整集合。两款桌面搜索器还交叉验证了该框中全部 10 个最小二周期初态。rlifesrc 适配器把相位与所有合法放置都计入时间，LLS 直接列出全部初态。[LLS 静物](results/lls_witness.json) · [rlifesrc 静物](results/rlifesrc_witness.json) · [PYNQ 静物](results/board_witness.json) · [LLS 二周期](results/lls_p2_witness.json) · [rlifesrc 二周期](results/rlifesrc_p2_witness.json)

## 频繁换规则的小框

另一个独立位流 `pl-signature` 支持 3×3 静物、3×3 最小二周期（含无定子）及 4×4 静物。每个候选及其外圈给出两组约束：哪些邻域类型的中心格必须翻转，哪些必须保持。在两个相位间条件矛盾的候选直接排除。一次性按二面体对称和相同条件归并，权重保留全部坐标化初态。3×3 静物、3×3 二周期和 4×4 静物分别只需 85、374、6,671 种条件。ROM 内容独立于任何待查规则，不保存各规则的答案。

运行时，规则由 102 位翻转掩码表示。PL 每拍并行比较 16 组条件并归约命中的权重。换规则只改 4 个寄存器，不需要编译转移图或重配位流。该核使用 2,403 个 LUT、38.5 个 BRAM tile、0 个 DSP。100 MHz 布线后的建立、保持裕量分别为 +1.500 ns、+0.067 ns。[时序报告](output/signature_timing.rpt) · [资源报告](output/signature_utilization.rpt)

下表计时从已编码的同一批规则开始，包含规则提交和全部计数读回。后端常驻、预热 250 ms 后测 31 次中位数，单位为 µs。桌面 CPU 使用同一套条件的向量化友好布局，GPU 在一次 CUDA Graph 中批量传入规则、匹配并取回结果。混合批次通过固定随机种子生成，按四种查询模式轮换。260 次描述符的板端答案又逐一通过独立按行搜索核对。

| 任务 | 输出 | Zynq + ARM | Ryzen | RTX |
| --- | ---: | ---: | ---: | ---: |
| 指定规则 3×3 静物 | 45 | 16.07 | 0.80 | 48.40 |
| 指定规则 3×3 P2 | 10 | 16.25 | 1.00 | 52.60 |
| 指定规则 3×3 无定子 P2 | 8 | 16.21 | 1.00 | 45.10 |
| 指定规则 4×4 静物 | 333 | 20.78 | 2.80 | 50.80 |
| 连续提交 256 条不同规则 | 256 个计数 | 775.80 | 147.70 | 85.10 |

单次小框查询适合已经加载此位流的 PYNQ。多条规则一起提交时，GPU 可以并行处理不同查询；当前 PL 按规则依次提交。相同测试中单个小框以 Ryzen 延迟最低，256 条规则以 RTX 总时间最短。[板端逐次数据](results/signature_native_board.json) · [Ryzen](results/signature_ryzen.json) · [CUDA](results/signature_cuda.json)

跨算法选型还应看另一张表。例如指定规则 4×4 静物，RTX 在按行算法上只用 22.60 µs，小于其条件匹配算法的 50.80 µs。板端两种算法在同一个 3×3 无定子查询上也通过了命令行复核，均得到 8 个初态。[可运行查询](../examples/int_statorless_p2.json)

在两个位流均已安装的板上，`python3 -m exact.query examples/int_statorless_p2.json` 自动选择小框位流。显式参数 `--engine pl-transfer` 使用行转移核；需要图样时可删除 `count_only`。小框位流只输出计数。

## 构建与复现

在项目根目录执行以下命令。Vivado 脚本需要新的工程目录；生成的 BIT/HWH 放在同一输出目录。板端 C 库和 Python 代码位于同一个 `transfer` 目录。

```sh
vivado -mode batch -source transfer/build.tcl -tclargs build/row-transfer transfer/output
cc -O3 -std=c11 -fPIC -shared transfer/mmio.c -o transfer/libtransfer_mmio.so
cc -O3 -std=c11 -fPIC -shared $(python3-config --includes) transfer/mmio.c transfer/python_mmio.c -o transfer/_mmio.so
python3 -m transfer.check
python3 -m transfer.check --iverilog iverilog --vvp vvp
python3 -m transfer.benchmark board.json
python3 -m transfer.benchmark_witness board_witness.json
python3 -m transfer.check_board public_board.json
```

在 Vivado 工作站生成小框位流，在板端运行基准。核对规则掩码和 RTL 的两条命令可在工作站执行。

```sh
python3 -m transfer.signatures build/sig-rom
vivado -mode batch -source transfer/build.tcl -tclargs build/sig-project transfer/output build/sig-rom
python3 -m transfer.benchmark_signature signature_board.json
python3 -m transfer.check_signature --report signature_board.json
python3 -m transfer.check_signature --iverilog iverilog --vvp vvp
```

Linux 桌面编译及运行同算法基准如下。Windows 可将输出扩展名改为 `.dll`，CUDA 构建需选择目标显卡的计算能力。LLS 及 PicoSAT 的固定版本安装脚本位于 `bench/desktop/lls/setup.sh`。

```sh
clang++ -x c++ -std=c++17 -O3 -march=native -shared -fPIC transfer/reference.cu -o ryzen.so
nvcc -std=c++17 -O3 -arch=sm_89 -shared -Xcompiler -fPIC transfer/reference.cu -o cuda.so
python3 -m transfer.benchmark ryzen.json --dll ./ryzen.so
python3 -m transfer.benchmark cuda.json --dll ./cuda.so
python3 -m transfer.benchmark_witness lls_witness.json --lls /path/to/lls
python3 -m transfer.benchmark_witness rust_witness.json --rlifesrc /path/to/rlifesrc --period 2
```

桌面小框后端用相同构建参数，将源文件改为 `transfer/signature_reference.cu`，然后运行 `python3 -m transfer.benchmark_signature result.json --dll ./signature.so`。

从 Python 多次提交可复用一次会话及规则图。

```python
from transfer.search import session
with session() as engine:
    rule = "B2en3-an6n8/S2345a"
    search = engine.prepare(rule, 4, 4, period=2, statorless=True)
    solutions, fabric_cycles = search()
```

## 研究依据与适用范围

Eppstein 使用逐行相容关系、de Bruijn 图及路径搜索发现飞船。本实现借用了局部行约束，在有界 P1/P2 计数上增加状态合并、双相字母表和半程配对。带位移的 C/6 飞船需要另一种时空衔接条件。ikpx2 的增量 SAT 路线与 LLS 适合作为飞船或多时刻约束的独立比较对象；本表尚未测量与 ikpx2 等价的飞船任务。[Eppstein 论文](https://arxiv.org/abs/cs/0004003) · [ikpx2](https://gitlab.com/apgoucher/ikpx2) · [Logic Life Search](https://gitlab.com/OscarCunningham/logic-life-search)

规则编译采用 Moore 邻域 D4 轨道。用另一套按圆周排列的显式 Hensel 分类表独立核对了指定规则全部 512 项，含 211 个输出为 1 的邻域；按行优先排列的输出字节串 SHA-256 为 `22d5a8e4c502f59fd7c554e35f821e4dbb7a446a78359efec413babe5053f6f3`。Golly QuickLife 实现支持各向同性非总和规则，其演化器可用于复核逐步行为。[Golly 规则说明](https://golly.sourceforge.io/Help/Algorithms/QuickLife.html) · [独立轨道表源代码](https://github.com/dvgrn/b3s23life/blob/main/rule-table-makers/isotropic-rule-gen-Python3.py)

已有 FPGA 细胞自动机研究展示了规则演化的并行流水以及 DRAM 数据复用。这些论文报告的格点更新吞吐和本项目的穷尽结构搜索衡量不同的输出。硬件与公开搜索器的领先范围只按同一任务的实际测量记录。[DRAM systolic architecture](https://people.csail.mit.edu/nhm/fccm.pdf) · [Large-Scale Cellular Automata on FPGAs](https://doi.org/10.1145/3423185)
