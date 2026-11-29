# 在 PL 上建立并复用搜索索引

在同一规则、周期、位移和初始搜索范围内反复更换钉死格时，可以让 PL 搜出全部合法初态并直接写入片内 BRAM。每次查询返回符合新模板的初态数、数值最小的初态位图、模板覆盖的候选数和穷尽标志。相位和坐标分别计数。支持边长 1–8 的矩形、P1–P6、每轴至多一格的位移、原地无定子 P2–P6，以及无限死背景上的二态各向同性非 B0 Moore 规则。

```sh
python3 -m transfer.orbit_cubes examples/int_statorless_split.json --builder capture
```

```python
import json
from pathlib import Path
from transfer.orbit_cubes import compiler_session

domain = json.loads(Path("examples/int_statorless_split.json").read_text())
with compiler_session() as build:
    index = build(domain)
    print(index.query({}))                    # 28 个初态，最小 33816576
    print(index.query({"on": [[2, 2]]}))
    print(index.stats)
```

用 `compiler_session(library=...)` 可在 Ryzen 或 CUDA 上使用相同的输入输出接口。一次会话可连续更换搜索域。重建索引会使上一索引的查询句柄失效。现有命令行默认设置仍使用符号编译器，`compiler_session()` 默认启用 `capture`。[桌面库构建与批查询接口](ORBIT_CUBES.md)

## 算法与容量

- 对原地 P1/P2，自动模式在 512 到 1,048,576 个初态的范围内尝试二分投影。分别枚举两半，只在不依赖另一半未知格的位置检查必要条件，再完整核验存活两列的笛卡尔积。指定非标规则的 20 自由格无定子 P2 只需 2,048 个半模板和 73,984 次组合核验，最后得到 56 个初态。
- 对移动结构和更高周期，六代空间流水线逐拍接收一个候选。真实外圈、精确周期和所需位移参与核验。两条通路均将命中直接写入同一个八路 BRAM 索引。单次模板可走 MMIO，同时已知的多个模板可以走 HP0 和 PS DDR 批量提交。当前索引和半模板均在片内，未使用板上的 256 MB PL DDR3。
- 索引容量为 16,384 项。直接枚举通路支持至多 24 个自由格，默认工作预算为 4,000,000。自动模式在符合条件时直接使用符号编译，或在命中溢出后切换为符号覆盖。两种编译均受预算及最终覆盖容量限制。可用 `capture-direct` 或 `capture-split` 固定硬件算法，越界时报告错误。已验证满容量、溢出、批次跨 128、最高有效位以及重建后旧句柄失效。[实板边界测试](results/orbit_resident_bounds_pl.json)

## 同任务对照

以下基线使用 142.857 MHz 的 Zynq-7020、Ryzen 7 8745H 单线程和 RTX 4060 Laptop。先打开会话，保留每个搜索域的首次执行记录，再做五次重新建表，三次独立进程按各轮中位数汇总。PL 捕获会话的打开时间中位数为 3.89 秒。表中第一项时间包括域解析、编译和第一次无附加约束查询，复用同一规则缓存。[14 个搜索域的原始记录和汇总](results/resident_summary.json)

| 搜索域 | 解数 | PL 捕获 | 原板端软件编译及 PL 查询 | CUDA 捕获 |
|---|---:|---:|---:|---:|
| 指定非标规则，20 自由格静物 | 1,124 | 0.780 ms | 33.13 ms | 0.166 ms |
| 指定非标规则，20 自由格无定子 P2 | 56 | 1.198 ms | 22.46 ms | 0.149 ms |
| 已知规则正交 c/6，15 自由格 | 20 | 0.870 ms | 160.52 ms | 0.136 ms |
| 高密度静物域 `B/S01234567` | 1,038,119 | 39.59 ms | 32.19 ms | 1.403 ms |

另一项实验从一次建表开始，依次传入 128 个不同的坐标模板。每次等计数及最小解返回后再发下一次。每个返回值都与独立逐代演化的参考结果核对。下表为每个平台上本次测试中最快的方法。已知规则正交 c/6 的规则是 `B2cin3aijy6c/S02-in3i`。指定非标规则是 `B2en3-an6n8/S2345a`。[256 个不同模板和预期答案](results/resident_sequence_oracle.json)

| 128 次顺序请求，含一次建表 | Zynq | CUDA | Ryzen |
|---|---:|---:|---:|
| 指定非标规则，无定子 P2 | 3.111 ms | 3.950 ms | 1.236 ms |
| 已知规则正交 c/6 | 2.700 ms | 3.690 ms | 5.182 ms |

两项实验中，板端在第 4 个已测模板数首次优于每次重新搜索，第 2 个模板时仍较慢。第 128 个模板时，PL 均领先本次测试的 CUDA 路径。若任务在提交前就拥有整批输入，请参考批量 DMA 与 CUDA 的独立测量。单次搜索、符号可压缩的密集域以及大型开放搜索需要分别选型。[批处理测量](ORBIT_CUBES.md) · [搜索方法选型](../SEARCH_GUIDE.md)

## 复现

### 搜索时钟与实际吞吐

初版直接使用由 IO PLL 七分频的 FCLK0。高频版在 AXI 与编译器之间对规则写入分级，在 BRAM 写口寄存地址、数据及写使能。使用 MMCM 时，PS 提供 50 MHz，核、GP0、HP0 和互连使用同一 MMCM 输出，复位等待锁定。156.25 MHz 位流占用 20,338 个 Slice LUT、12,145 个寄存器、64/140 个 BRAM tile 和一个 MMCM。物理优化后最差建立与保持裕量分别为 +0.005 和 +0.050 ns。150.463 MHz 版本使用同一 MMCM 布局的另一输出分频，重新生成位流并检查所有派生时钟。[156.25 MHz 时序](output/orbit_resident_mmcm_timing.rpt) · [器件用量](output/orbit_resident_mmcm_utilization.rpt)

| 从搜索域到完整计数和最小初态，毫秒 | 100 MHz | 142.857 MHz | 150.463 MHz | 156.250 MHz | 每次建表的 PL 周期 |
|---|---:|---:|---:|---:|---:|
| 非标规则无定子 P2，直接扫描 | 11.123 | 7.978 | 7.606 | 7.321 | 1,048,588 |
| 同一个域，二分投影 | 1.407 | 1.179 | 1.151 | 1.111 | 76,056 |
| 已知正交 c/6，直接扫描 | 0.943 | 0.846 | 0.834 | 0.800 | 32,780 |

每格为两个方向各 31 次重复的两组中位数的中位数。MMCM 保持输入与 VCO 固定，每个频点执行两轮。每次重建并检查解数、最小初态、候选数和穷尽标志。前三列与第四列分别按各自位流测定，所以 142.857→156.250 的比较也包含实现变化。三个任务的建表周期在这些频点相同。在 156.25 MHz 位流上，包含 MMIO 提交和轮询的百万候选原生调用实测 6.732 ms，中位有效速率为每秒 1.558 亿个 PL 周期。[100–142.857 MHz 扫频](results/resident_clock_ab_143b.json) · [150.463 MHz](results/clock_resident150_sweep.json) · [156.250 MHz](results/clock_resident156_sweep.json) · [原生调用的 130 个样本](results/clock_resident156_native.json)

156.25 MHz 版本也完成三轮 14 域、270 模板检查、两组各 128 个不同的顺序模板和满容量边界。128 请求的中位数在无定子 P2 为 3.047 ms，正交 c/6 为 2.695 ms。任务已经切分到 76,056 个硬件周期后，即使时钟继续提升，组装请求和逐次取回答案仍占相当比例。[实板边界](results/clock_resident156_bounds.json) · [顺序请求第 1 轮](results/clock_resident156_sequence_1.json) · [第 2 轮](results/clock_resident156_sequence_2.json) · [第 3 轮](results/clock_resident156_sequence_3.json)

构建 MMCM 位流可运行 `vivado -mode batch -source transfer/build.tcl -tclargs build156 build156/raw orbit_resident_mmcm 156.25`。若首轮未闭合，用同一工程运行 `vivado -mode batch -source transfer/close_route.tcl -tclargs build156 build156/post orbit_resident_mmcm`。脚本在时序通过后输出位流。`--builder capture` 自动选用 156.25 MHz 位流，旧版本可通过 `--bitfile transfer/output/orbit_resident.bit` 指定。

两种 166.667 MHz 直接 FCLK 实现在额外物理优化后的建立裕量分别为 −0.173 ns 和 −0.116 ns。后者对 BRAM 输出额外寄存一级，最慢路径已转移到六代流水线的规则数据广播。这两个时序结果仅用于定位瓶颈。[第一种 166.667 MHz 实现](results/resident_first_pipeline_167_attempt.rpt) · [带 BRAM 输出寄存器的实现](results/resident_bram_pipeline_167_attempt.rpt)

```sh
python3 -m transfer.benchmark_orbit_resident capture.json --builder capture
python3 -m transfer.benchmark_orbit_resident sequence.json --builder capture --sequence transfer/results/resident_sequence_oracle.json
python3 -m transfer.benchmark_orbit_resident bounds.json --boundaries
python3 -m transfer.clock_sweep transfer/output/orbit_resident_mmcm.bit clocks.json --samples 31
```

扫频在同一位流上逐档调节已通过时序的 FCLK0 分频，先升后降，核对每次完整结果并恢复原分频。报告记录每次墙钟时间和硬件周期。对算术延迟与高扇出走线分别检查，使用布线后最差建立与保持裕量选择发布频率。器件手册表 19 给出 PS–PL AXI 的接口上限 250 MHz。设计可用频率由实际最慢路径决定。[原 142.857 MHz 位流的实板扫频](results/resident_clock_ab_143.json) · [原位流静态时序扫频](results/resident_clocks.tsv) · [AMD DS187](https://docs.amd.com/v/u/en-US/ds187-XC7Z010-XC7Z020-Data-Sheet) · [AMD UG949 物理优化](https://docs.amd.com/r/en-US/ug949-vivado-design-methodology/Use-Physical-Optimization)
