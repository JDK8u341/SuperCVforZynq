# 一批模板各自的首解

`transfer.witness_index` 接受一条规则、一种矩形及最小周期，然后为不同的初态模板返回结果。每个结果是满足模板的最小非空初态；穷尽后没有解则返回零。坐标按从上到下逐行、行内从左到右的顺序编码，初态第 `4*y+x` 位对应 `(x,y)`。模板的改变不会触发重新建索引。

```sh
python3 -m transfer.witness_index examples/int_witness_batch.json
```

示例在 `B2en3-an6n8/S2345a` 下查询 4×4 无定子二周期。三个模板分别返回行位图 `[2,1,0,0]`、`[1,2,0,0]` 和 `null`。支持边长各为 1–4、最小周期 1–4 和固定的无限死背景。运行时可换外总和或各向同性非总和规则；无定子要求所有相位均为活格的位置集合为空。

## 搜索和复用

PL 首先在片上枚举矩形内全部初态，独立检查每一步的矩形外圈、最小周期和定子，将合法初态按数值写入 8 KiB 位图。一次最多提交 128 个模板。每个模板的高十位只遍历兼容的位图字，低六位并行判断 64 个初态，由优先编码器返回最小值。输入输出走 AXI-Lite，该尺寸的位图可放入 BRAM。这里借鉴了部分匹配检索和位图索引的思想。算法首次建表的成本随矩形面积指数增长。[Partial-match retrieval](https://doi.org/10.1145/320071.320074) · [Accelerating Queries on Very Large Datasets](https://escholarship.org/content/qt3gb2f3wp/qt3gb2f3wp.pdf)

默认接口优先加载 `witness_dma.bit`。建表时，硬件也按数值顺序记录前 64 个解。解数在 0–64 时，每个模板同时与这些解比较，流水线按序每拍接收一个模板。出现第 65 个解后，查询改走完整位图和两级占用目录。旧版 `witness_index.bit` 直接枚举相容的位图字，`witness_filter.bit` 使用占用目录。可用 `--bitfile` 指定实现。

大批查询通过 64 位 AXI HP0 从 PS DDR 读取掩码，并把有序结果写回同一个 768 字节缓冲区。模板、索引和并行比较均在 PL 内处理，8 KiB 索引使用片上 BRAM。这种规模的查询没有访问板载的 256 MB PL DDR3。短批默认走 AXI-Lite，`--transport mmio` 或 `--transport dma` 可以指定传输方式。嵌入式 ZOCL 在分配不可缓存的 CMA 缓冲区时使用 coherent 标志，驱动对这种缓冲区的同步调用直接返回。该路径使用 ARM 内存屏障，其他映射保留显式同步。可通过 `--transport dma-sync` 对照。[AMD 的 HP 接口说明](https://docs.amd.com/r/en-US/ug585-zynq-7000-SoC-TRM/PL-DMA-via-AXI-High-Performance-HP-Interface) · [Xilinx ZOCL 的分配与同步实现](https://github.com/Xilinx/XRT/blob/202020.2.8.832/src/runtime_src/core/edge/drm/zocl/zocl_bo.c)

```python
from transfer.witness_index import pack, rows, session

with session("B2en3-an6n8/S2345a", 4, 4, period=2, statorless=True) as find:
    pins = [pack(t, 4, 4) for t in ({}, {"on": [[0,0]], "off": [[3,3]]})]
    seeds = find(pins)
    print([rows(seed, 4) for seed in seeds])
```

命令行可以接受超过 128 个模板，自动分批。Python 接口的输入是 1–128 个 `uint32`，低 16 位指定活格，高 16 位指定死格，输出是按输入顺序排列的 `uint16` 数组。冲突或超界的掩码会报错。首次查询单个模板、需要枚举全部解或矩形更大时，可选择现有的逐格搜索或小框直接演化接口。[单模板搜索](FRONTIER.md)

频繁提交相同大小的批时，可以一次分配输入和输出。每次调用都会重新读入掩码和执行硬件查询。输出数组在下一次调用时覆盖，需要保留的结果可用 `.copy()`。

```python
with session("B345/S25", 3, 3, period=4, statorless=True) as find:
    pins, launch = find.buffers(2)
    pins[:] = [pack(t, 3, 3) for t in ({}, {"on": [[1, 0]]})]
    result = launch().copy()
```

如果上游已经生成连续的原生 `numpy.uint32` 数组，可直接调用 `launch(new_masks)`。每次调用会读取当次传入的数组，直到全部结果可用才返回。这个接口省去 Python 对预分配输入数组的切片赋值。基准中的 `--buffers --borrow-input` 测量这条入口，单独的 `--buffers` 包括切片复制。

## 对比方法

Ryzen 和 CUDA 均从输入规则自行构造同一份题目的索引。Ryzen 使用位图检索；合法初态最多八个时改为扫描有序列表。CUDA 按 warp 分工，并用 CUDA Graph 批量传入掩码、检索、回传所有初态。查询计时从已准备的掩码数组开始，包含提交、同步和取回全部初态，独立正确性核对在计时后进行。板上原先逐条求解的对照则在每次调用中额外执行 C 回放。各后端使用相同的随机种子，预热后继续更换掩码，分别保留原始时间和输入输出摘要。

```sh
python3 -m transfer.benchmark_index answers.npz --generate-reference
python3 -m transfer.benchmark_index board.json --truth-file answers.npz --repeats 31 --buffers
c++ -std=c++17 -O3 -shared -fPIC -x c++ transfer/index_reference.cu -o /tmp/index_cpu.so
nvcc -std=c++17 -O3 -shared -Xcompiler -fPIC transfer/index_reference.cu -o /tmp/index_cuda.so
python3 -m transfer.benchmark_index cpu.json --truth-file answers.npz --library /tmp/index_cpu.so --repeats 31 --buffers
python3 -m transfer.benchmark_index gpu.json --truth-file answers.npz --library /tmp/index_cuda.so --repeats 31 --buffers
```

独立基准逐代演化所有初态，然后检查每个随机模板是否返回相同的最小初态。另用完全固定的模板检查每个候选的成员资格，覆盖无解规则、全体非空种子均为解的规则、非方形区域及正例无定子 P3、P4。完整检查是测试成本，运行时查询只访问已生成的索引。

新版 142.857 MHz 位流使用下列构建流程。第一步若报告目标频率未收敛，待布线检查点和位流生成后，第二步从该检查点继续优化；只有建立和保持时序都通过才输出可部署位流。基准可在同一份布线上临时降低查询频率，记录计数器和端到端时间后恢复原频率。

```sh
vivado -mode batch -source transfer/build.tcl -tclargs build/index build/index/out witness_dma 142.857143
vivado -mode batch -source transfer/close_route.tcl -tclargs build/index build/index/closed
python3 -m transfer.stage_clock build/index witness_dma build/index/closed 7 transfer/output --rerouted
sh build_arm.sh
python3 -m transfer.benchmark_index board143.json --bitfile transfer/output/witness_dma.bit --lookup-divider 7 --buffers --borrow-input --profile --truth-file answers.npz --repeats 31
```

## 实板结果

### 142.857 MHz 批量搜索

下表以微秒计时，包含提交 128 个变化模板、同步并取得全部有序结果。三端均直接传入现成的连续数组，输出复用。每端使用三个独立进程，每个进程预热一批、测量 31 批，取三个中位数的中位数。所有后端的输入输出摘要逐项一致。

| 规则、框和目标 | Zynq-7020 PL | RTX 4060 Laptop | Ryzen 7 8745H 单线程 |
|---|---:|---:|---:|
| 指定规则，4×4 静物 | 51.68 | 48.2 | 6.7 |
| 指定规则，4×4 最小 P2 | 35.62 | 53.2 | 6.9 |
| 指定规则，4×4 无定子最小 P2 | 35.67 | 50.1 | 7.0 |
| Conway，4×4 静物 | 48.94 | 50.0 | 6.7 |
| Conway，3×3 最小 P3，无解 | 35.43 | 51.4 | 3.1 |
| B345/S25，3×3 无定子最小 P4 | 35.39 | 46.6 | 3.9 |
| B2e3e4c/S0，3×3 无定子最小 P3 | 35.72 | 51.5 | 3.3 |
| Conway，4×3 最小 P2 | 35.53 | 48.7 | 3.3 |
| B/S012345678，4×4 静物 | 40.79 | 44.8 | 3.8 |

指定规则为 `B2en3-an6n8/S2345a`。在其无定子 P2 上，PL 的三个轮次中位数为 36.10、35.47、35.67 µs。按各端更快的已测调用方式，PL 为 35.67 µs，CUDA 为 50.0 µs，Ryzen 为 5.4 µs。按此前完全相同的输入复制方式，旧目录版 PL 为 82.7 µs，新版为 45.06 µs。指定规则的索引另需 1.60 ms 构建，首次创建 DMA 缓冲区和加载位流的耗时可分别从同进程后续会话与首个会话的 `open_s` 观察。该基准衡量小框内的最小首解，大框、飞船与任意周期需要其他工作负载。[新版 PL](results/index_dma_borrow_summary.json) · [同入口 CUDA](results/index_cuda_borrow_summary.json) · [同入口 Ryzen](results/index_ryzen_borrow_summary.json) · [PL 含切片复制](results/index_dma_buffers_summary.json)

频率实验固定最终位流和输入，分别设置 IO PLL 的 10、8、7 分频，实板读回时钟寄存器并核对所有结果。每个频率独立测 31 批，以下为该轮中位数。PL 核时间由搜索计数器乘以时钟周期得到；端到端时间还包括 ARM、传输与 Python。142.857 MHz 的建立裕量为 +0.049 ns，保持裕量为 +0.041 ns，整套设计使用 5,592 个 Slice LUT、4,395 个寄存器和两个 BRAM tile。[布线后时序](output/witness_dma_timing.rpt) · [资源](output/witness_dma_utilization.rpt) · [双向扫频与位流摘要](results/index_dma_clocks.json)

| 同一位流，128 个模板 | 100 MHz | 125 MHz | 142.857 MHz |
|---|---:|---:|---:|
| 指定规则无定子 P2，端到端 µs | 36.88 | 36.11 | 33.65 |
| 相同 P2 的 PL 核时间，131 拍，µs | 1.310 | 1.048 | 0.917 |
| 指定规则静物，端到端 µs | 67.78 | 55.68 | 50.29 |
| 相同静物的 PL 核时间，2,433 拍，µs | 24.33 | 19.46 | 17.03 |

该板的 PYNQ 报告 214.29 MHz，其 Zynq 时钟类默认假定 50 MHz 参考。Linux 的参考时钟记录为 33,333,333 Hz，IO PLL 为 999,999,990 Hz；实读 FCLK0 两级分频为 7 和 1。另对 159,524 拍的重建操作做 31 次原生计时，周期数除以启动到完成的墙钟中位数给出 142.67 MHz，与寄存器计算的 142.857 MHz 相差约 0.13%。[寄存器读数、软件自报值与独立计时](results/index_dma_active_clock.json)

旧目录版在指定规则无定子 P2 上执行 1,070 拍。最终版执行 131 拍，按两版实际频率，硬件搜索从 10.70 µs 降到 0.917 µs。对最终版单独切换传输方式，直接传数组的一轮端到端时间分别为 AXI-Lite 56.54 µs、显式 XRT 同步的 DMA 50.71 µs、经识别的 ZOCL coherent 缓冲区 DMA 33.65 µs。[旧版分段计时](results/index_filter_profile.json) · [AXI-Lite](results/index_dma_mmio.json) · [显式同步](results/index_dma_sync.json) · [100 MHz](results/index_dma_div10.json) · [125 MHz](results/index_dma_div8.json) · [142.857 MHz](results/index_dma_div7.json)

除了九种常规配置的 333,312 个完全固定模板，还对三个恰有 63、64、65 个解的规则核对了 196,608 个完全固定模板，并检验随机部分模板返回最小解。前两种规则每 128 个模板执行 131 拍，第 65 个解触发完整位图检索。DMA 仿真覆盖 1–128 的每种批大小、独立地址和数据通道停顿、读写错误以及故障恢复。[边界规则实板验证](results/index_dma_edges.json) · [搜索核仿真](results/index_cam_sim.json) · [DMA 测试台](witness_dma_tb.sv)

### 历代位流与逐条搜索

表中每项为 128 个变化模板全部返回所用的微秒数。索引后端各测三个独立进程，每轮预热后测 31 批，取三个中位数的中位数。缓冲区复用，计时包括复制新掩码和返回全部有序初态。逐条 PL 对照按同一批输入，在一个进程内测 31 批，提交前准备好每条查询。两种 PL 位流、单线程 Ryzen 7 8745H 和 RTX 4060 Laptop 均已独立核对。

| 查询 | 原 PL 逐条 | 直接访问 PL，125 MHz | 两级目录 PL，100 MHz | Ryzen | CUDA |
|---|---:|---:|---:|---:|---:|
| 指定规则，4×4 静物 | 4,903.7 | 120.3 | 93.4 | 4.6 | 51.0 |
| 指定规则，4×4 最小 P2 | 5,135.5 | 151.5 | 86.8 | 5.2 | 49.4 |
| 指定规则，4×4 无定子最小 P2 | 5,244.7 | 163.6 | 82.7 | 5.4 | 50.0 |
| Conway，3×3 最小 P3，无解 | 4,235.6 | 77.6 | 77.2 | 1.3 | 48.4 |
| B345/S25，3×3 无定子最小 P4 | 4,445.3 | 74.3 | 84.5 | 2.0 | 48.6 |
| B/S012345678，4×4 静物，65,535 个合法初态 | 4,864.1 | 70.6 | 77.5 | 2.0 | 47.2 |

指定规则为 `B2en3-an6n8/S2345a`。在其 4×4 无定子最小 P2 上，两级目录比直接访问再快 1.98 倍，比逐条 PL 快 63.4 倍。只提交一个模板时，直接访问 PL 为 33.9 µs、两级目录 PL 为 35.4 µs、CUDA 为 46.1 µs、Ryzen 为 1.2 µs。该规则和周期的目录版建表另用 2.04 ms；在已加载位流的条件下，一次 128 模板搜索连同建表约 2.13 ms。首次强制加载位流的代表测量约 3.8–4.0 秒。[原板逐条](results/index_sequential.json) · [直接访问 PL](results/index_board_buffers_summary.json) · [两级目录 PL](results/index_filter_summary.json) · [Ryzen](results/index_ryzen_buffers_summary.json) · [CUDA](results/index_cuda_buffers_summary.json)

每种实现都核对 9 个搜索配置的 333,312 个完全固定的初态，另外每轮检查 48,672 个变化模板，跨后端的完整输入输出摘要一致。指定规则在 4×4 中有 333 个非空静物初态，38 个最小二周期初态，其中 22 个无定子。直接访问版使用 3,216 个 Slice LUT、两个 BRAM tile，在 125 MHz 的建立／保持裕量为 +0.208／+0.063 ns。目录版使用 3,866 个 Slice LUT、两个 BRAM tile，在 100 MHz 为 +0.678／+0.066 ns。同一目录版布线在 111.111 MHz 的建立裕量为 −0.322 ns。[直接访问时序](output/witness_index_timing.rpt) · [目录版时序](output/witness_filter_timing.rpt) · [目录版扫频与位流 SHA-256](results/index_filter_clocks.json) · [逐项成员验证](results/index_filter_r1.json)
