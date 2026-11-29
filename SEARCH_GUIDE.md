# 生命游戏结构搜索选型建议

## 按任务选搜索器

下表针对需要**完整计数和最小初态**的有界搜索。先看规则和搜索域能否复用，再看下一份模板何时得到。举例所用的无定子 P2 是 `B2en3-an6n8/S2345a` 的 20 自由格域，正交 c/6 是 `B2cin3aijy6c/S02-in3i` 的 15 自由格域。硬件为 Zynq-7020、Ryzen 7 8745H 单线程和 RTX 4060 Laptop。

| 要做的事 | 优先选择 | 同任务实测 |
|---|---|---|
| 在板上直接查一份静物或原地 P2 模板，至多 20 个自由格 | `transfer.orbit_pipe --ternary`，连续任务尽量复用规则 | 规则常驻、模板已准备时，无定子 P2 的四路三值 PL 用 **42.2 µs**，最快已测 CUDA 用 51.8 µs。换规则的成本另计。[三值搜索](transfer/ORBIT_TERNARY.md) |
| 同域内逐次改变钉死格，每次要等答案再提交下一份 | **正交 c/6 验证域选 Zynq 的板上索引；无定子 P2 验证域有桌面可用时选 Ryzen 符号索引** | 128 次请求含一次建表。c/6 为 **PL 2.695 ms**、CUDA 3.690 ms、Ryzen 5.182 ms；无定子 P2 为 **Ryzen 1.236 ms**、PL 3.047 ms、CUDA 3.950 ms。PL 使用 156.25 MHz，各平台取本次已测的最快路径。[板上实测](transfer/ORBIT_RESIDENT.md) · [桌面对照](transfer/results/resident_summary.json) |
| 128 份模板可以一起提交，索引已建好 | 用 `index.batch(128)`；无定子 P2 示例选 **Ryzen**，解集较大的静物示例选 **CUDA** | 20 自由格无定子 P2 为 Ryzen **9.7 µs**、CUDA 24.8 µs、板端 DMA 81.0 µs；同规则 1,124 解静物域为 CUDA **25.0 µs**、Ryzen 91.3 µs、板端 DMA 201.0 µs。此组使用 142.857 MHz DMA 位流。[批量接口与数据](transfer/ORBIT_CUBES.md) |
| 单次搜索原地 P3–P6 或每轴至多移动一格的飞船 | 板上用 `transfer.orbit_pipe` 的六代流水线；反复更换同域模板时可转用板上索引 | 适用边长 1–8 的矩形及无限死背景上的非 B0 各向同性二态 Moore 规则。更大框且区域可独立演化时可用 `--factor`。已知 c/6 示例验证六代平移一格，灰船内部结构需要另外指定。[规则、位移和示例](transfer/ORBIT_PIPE.md) |

**在板上建表**可从项目根目录运行下列命令。快照中的示例有 15 个自由格，预期得到 28 个无定子 P2 初态，最小位图为 33816576。命令行需要显式写 `--builder capture`；通过 Python 长期复用时，`compiler_session()` 默认选择板上建表，一次 `build(domain)` 后可多次调用 `index.query(pins)`。

```sh
python3 -m transfer.orbit_cubes examples/int_statorless_split.json --builder capture
```

板上索引最多存 16,384 项。20 自由格无定子 P2 有 56 个解，在已打开的会话中，156.25 MHz 直接枚举建表加首答用 7.32 ms，二分剪枝用 **1.11 ms**。单独启动进程还需计入打开 PL 会话的时间，三轮中位数约 **3.95 秒**。解密集时优先考虑 `--builder software` 的符号覆盖，独立通配格可合为一项。[建表范围与密集域反例](transfer/ORBIT_RESIDENT.md) · [二分剪枝](transfer/ORBIT_SPLIT.md)

## 其他结构与输出要求

固定规则和周期、反复更换小框初态模板时，板上可使用 142.857 MHz 的 `witness_dma`。指定非标规则的 128 个 4×4 无定子 P2 模板，通过现成输入数组提交，整批返回 35.7 µs，RTX 4060 Laptop 为 50.1 µs。若数据源在桌面并能选择后端，同任务单线程 Ryzen 的最快已测入口为 5.4 µs。每次改变规则或框形都需重新建索引，首次找单个解时应把建表时间算入。[批量搜索用法与实测](transfer/INDEX.md)

找第一个满足模板的静物或振荡器、证明小框无解，与统计所有解的最佳方案会不同。最小一至四周期可以使用逐格 PL 搜索，小框还有整图并行演化引擎。[首解查询与可复现基准](transfer/FRONTIER.md)

板端查询已预编译的静物或二周期框，可选 `pl-factored`。它在 200 MHz 的逐层硬件上复用部分和，指定规则 8×8 静物完整计数为 1.29 ms，四个固定格的模板为 1.08 ms。原 `pl-layered` 可作基线。该 8×8 完整计数在桌面 CUDA 上为 48.75 µs。[同任务对照和模板用法](transfer/LAYERED.md)

对于 `B2en3-an6n8/S2345a` 等各向同性非总和规则，板上小框单次计数选 `pl-signature`，较大静物、二周期以及需要列出图样时选 `pl-transfer`。3×3 无定子二周期在板上用 16.21 µs，桌面单线程 Ryzen 用 1.00 µs。如果可以使用桌面设备，实测 8×8 密集静物计数和 256 条规则成批计数均以 RTX 最快。首次运行和常驻会话的差别、完整解集基线与可运行查询见[多规则搜索实测](transfer/README.md)。

选硬件先看三个条件：**搜索域能否利用对称性或因果分解、要返回多少结果、是否会反复执行同类查询**。下列时间来自同一台 Ryzen 7 8745H、RTX 4060 Laptop 和 Zynq-7020 的实测。每种结构的数据规模、约束与返回值见[完整基准](bench/accelerators/retest/RESULTS.md)。

| 要搜什么 | 优先选择 | 实测依据 |
|---|---|---|
| 反复搜四代对角飞船，只取命中数与编号和 | **PYNQ FPGA，保持位流常驻** | 密集域 **103.89 µs** 对 CUDA 145.00 µs。五活格域 **13.27 µs** 对 24.50 µs。两端使用相同反射剪枝 |
| 5×5 全域中搜索 256 代闪烁器前驱 | **PYNQ FPGA 的八向消重引擎** | 同样启用八向剪枝，FPGA **32.84 ms**、CUDA 64.31 ms、Ryzen 494.04 ms。仅逐号搜索时，CUDA **147.53 ms**、FPGA 248.38 ms |
| 从空白框盲搜无定子 P2 | **Ryzen 的双相逐行搜索** | 8×8 的全部解为 Phoenix 1 两个相位。Ryzen **2.50 ms**、CUDA 21.92 ms、PYNQ ARM 79.28 ms。6×6 零解的查询也由 Ryzen 最早完成 |
| 静物或普通 P2，只求总数，尺寸接近受测范围 | **CUDA 的逐行计数** | 8×8 静物 **4.82 ms** 对 Ryzen 41.37 ms。5×10 最小 P2 **10.46 ms** 对 12.38 ms，差距较小 |
| 修复少量格未知的高周期无定子模板 | **常驻 CUDA** | Mazing 受测模板 **0.097 ms** 对 Ryzen 0.215 ms。P15 pentadecathlon **0.070 ms** 对 2.51 ms。对空白高周期框，先用 Ryzen 加图样或人口约束缩小搜索域 |
| 通用多时刻查询，约束仍在紧凑空间内 | **小任务先用 Ryzen，候选多或地平线长时试 CUDA** | 小飞船计数 Ryzen **0.102 ms** 对 CUDA 0.137 ms。34 代 Gosper 枪修复计数 CUDA **0.200 ms** 对 Ryzen 0.282 ms。测试中两种实现的完整见证耗时接近 |
| 大量输入位、观察点之间相互独立 | **Ryzen，先做因果分解或组合计数** | 预备布局后一张模板约 **0.2 µs**，一批 256 张 **11.20 µs**，低于 CUDA 的 15.35 和 32.55 µs。若只能在板上运行，低延迟单模板可用 ARM 的预备接口 |
| 人口、连通或对称等复合筛选，或通用 CUDA 工作区超限 | **Ryzen 原生精确搜索或 MiniSat** | 矩形内的静物和振荡器用原生逐行搜索。任意坐标的多时刻问题先运行因果分解和位板，必要时交给 MiniSat。MiniSat 也可独立核对完备性 |

对一次性查询，按从启动到取得所需输出的时间选。复测中四代 FPGA 首次加载位流约 **4.75 秒**，所以板上已加载相应位流时最能发挥优势。CUDA 的子进程也有上下文初始化开销。短模板只提交一次时，先用 Ryzen；持续处理同类任务时再复用 CUDA 扫描器或预备计划。五活格查询若取完整统计字典，CUDA **23.10 µs**、FPGA 42.10 µs。大量见证的读回、排序或回放应按实际输出量单独计时。

在这批搜索中，Golly QuickLife、HashLife、lifelib 和 lifealg 可作独立演化对照。四代密集搜索给它们也加了反射剪枝，最快的 Windows lifealg 用 **0.557 ms**，仍高于专用 FPGA 和 CUDA。LLS 与 MiniSat 适合用独立约束编码复核边界、周期和完整解集。[第三方工具的逐项记录](bench/accelerators/retest/RESULTS.md)

板上专用搜索从 [PYNQ Notebook](LifeSearch.ipynb) 进入。桌面用 `python -m desktop.search`，通过 `--backend ryzen` 或 `--backend cuda` 选择，同一份查询 JSON 可以两边复跑。[命令、构建和参数范围](desktop/README.md)
