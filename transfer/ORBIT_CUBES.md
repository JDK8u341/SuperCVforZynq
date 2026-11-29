# 固定搜索域内连续改变初态模板

需要把建表也移到 PL 时，可使用 `--builder capture`。直接捕获与二分投影的适用范围、首答和连续模板实测见[板上建表](ORBIT_RESIDENT.md)。

同一条规则、同一个周期和位移下，如果要反复增删初态的钉死格，可以把共同的搜索范围编译一次。八路 PL 核对每份新模板返回两个数，分别是非空初态总数和按 64 位位图排序的最小初态。每个坐标与相位分别计数。支持矩形边长 1–8、各向同性二态 Moore 非 B0 规则、P1–P6、横纵位移各为 −1、0 或 1，以及原地 P2–P6 的无定子约束。每个相位及外圈都要满足无限死背景。程序会报告编译访问结点数、局部投影数、完整核验对数以及最终的候选组数。

```sh
python3 -m transfer.orbit_cubes examples/int_statorless_split.json
```

上例有 28 个解，最小初态为 33816576。命令行的可选参数 `--pins pins.json` 接受附加约束数组，例如 `[{}, {"on":[[2,2]]}, {"off":[[2,2]]}]`。Python 接口可复用一次编译。

```python
import json
from transfer.orbit_cubes import session

with open("examples/int_statorless_split.json") as f:
    domain = json.load(f)
with session(domain) as prepare:
    print(prepare.stats)
    print(prepare({"on": [[2,2]]})())
    pins, submit = prepare.batch(128)
    # 第 j 个输入的两个 uint64 分别指定活格和死格，第 8*y+x 位表示坐标 (x,y)。
    pins[0] = 1 << (8*2+2)
    results = submit()
    print(results[0], results[1])  # 第 0 个模板的解数、最小初态；无解返回两个零。
```

批量入口每次读取输入缓冲区的当前内容，并在原输出缓冲区写入每个模板的结果。桌面 CPU 和 CUDA 库提供相同接口，使用 `session(domain, library=库路径)` 选择。运行前先完成板子的 PYNQ/XRT 环境初始化，并在仓库根目录执行 `sh build_arm.sh` 编译运行库。

## 如何证明整组候选满足条件

一个候选组用两个互斥的 64 位掩码 `live,wild` 表示。前者必须活，后者可以任意取值，其他格必须死。对于静物，编译器把“下一代和中心格不同”变成 512 项真值表，并精确展开为 19,683 个部分邻域。这样，即使中心格未知，只要两种补全都保持中心格，仍能证明这一格一定不变。任何一个格一定变化，就排除当前分支。整个矩形连同外圈都一定不变，就接受整组。其余分支对一个未知格分别赋值，并合并两边均成立的兄弟分支。这是对不相交赋值空间的精确计数。[Somenzi 对布尔子立方和计数的说明](https://www.ecs.umass.edu/ece/labs/vlsicad/ece667/reading/somenzi99bdd.pdf)

对 8–20 个自由格的高周期或移动图案，编译器将初态分成两个空间局部的赋值表。每次让另一半保持未知，传播到指定周期，只要某个已知末态和目标位移冲突，就能排除该半赋值。实际通过两边筛选的初态，再按二值规则演化，逐代检查外圈、原地最小周期和定子条件。移动条件沿用六代内核的语义。通过核验的相邻赋值可以合并为同一组。其他规模采用有结点预算的递归搜索。编译最多保留 16,384 个互不重叠的组，超出容量或预算时报告错误。满 64 个自由格能否编译取决于规则和模板。

在 PL 内，八条流水线从八个独立的 BRAM 存储区各取一组，和模板的必活、必死位求交。若相容，剩余自由位数为 k，则这一组贡献 2 的 k 次方个组合。空态单独扣除。每一组的最小值只需保留必须为活的位，若这些位全空，就取剩余自由位中的最低位。各路先独立累加和取最小值，再合并。对于完全自由的恒等规则，内部的 64 位计数按模运算，扣除空态后得到 18,446,744,073,709,551,615。

## 实板与同算法对照

下表单位为 µs。单模板列取轮换该搜索域内各份约束的中位数。整批列给出 128 个模板从发起到拿回 128 对结果的总时间。桌面使用 Ryzen 7 8745H 单线程与 RTX 4060 Laptop。三端均重新将输入约束与整个覆盖表求交。板端以原生扩展持锁并返回新的结果字典。表中 Cortex-A9 的编译时间另计，同一线程可复用上一次使用的规则真值表。

| 搜索域 | 解数 | 候选组 | PL 166.667 MHz，单模板 | CUDA，单模板 | Ryzen，单模板 | PL 142.857 MHz DMA，整批 | CUDA，整批 | Ryzen，整批 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 指定规则，20 自由格，无定子 P2 | 56 | 56 | 13.6 | 16.5 | 2.0 | 81.0 | 24.8 | 9.7 |
| 指定规则，20 自由格，静物 | 1,124 | 1,124 | 14.7 | 16.0 | 1.9 | 201.0 | 25.0 | 91.3 |
| 已知规则的正交 C/6 飞船域 | 20 | 18 | 13.5 | 15.7 | 1.1 | 77.4 | 22.9 | 2.6 |
| 64 自由格恒等规则 | 2⁶⁴−1 | 1 | 13.9 | 16.3 | 1.1 | 75.9 | 24.0 | 3.1 |
| `B/S01234567`，20 自由格静物 | 1,038,119 | 10,146 | 21.8 | 23.8 | 10.2 | 1,211.3 | 41.8 | 1,135.0 |

指定规则为 `B2en3-an6n8/S2345a`。正交 C/6 使用 `B2cin3aijy6c/S02-in3i` 的既有验证域。无定子 P3、P4 的测试分别计得 6 和 16 个初态。14 个搜索域、共 270 个不同的域内模板，166.667 MHz PL 的逐域单次查询中位数全部快于本轮同算法 CUDA。Ryzen 在所有 14 组单模板测试都更快。不同后端的 CPU 提交开销也计入时间。[完整三轮对照](results/orbit_cubes_summary.json)

20 自由格的无定子 P2，在板上编译需要约 22 ms，另外还有加载覆盖表及初始化会话的成本。C/6 域的板端编译约 175 ms。首次查一个模板时，原六代或三值直接搜索通常更合适。在同一已编译域反复换约束时，新内核按八组一拍扫描，56 组的 P2 单模板只需 24 拍。编译时间、从编译返回到板端就绪的时间和首个查询分别见原始记录。首次载入位流也会增加就绪时间。

DMA 使用 HP0 和 PS DDR，片内 BRAM 存储整个覆盖表。一个 4 KiB 页的前 2 KiB 为输入，后 2 KiB 为结果，每个模板各占 16 字节。每 8 个模板传一组 AXI 突发，末组按需补齐。默认 DMA 位流对少于八个模板走 MMIO。实测验证了部分突发、128 个边界、超过 128 个时分片、冲突掩码后的正常查询以及 64 位计数上界。20 自由格无定子 P2 的 128 个模板在 166.667 MHz 的 MMIO 版为 208.1 µs，142.857 MHz 的 DMA 版为 81.0 µs。当前覆盖表最多只占 256 KiB，两种位流的实测均使用片内存储覆盖表。

普通八路版经布局布线后物理优化，在 166.667 MHz 的建立、保持裕量分别为 +0.001 和 +0.023 ns。该设计使用 5,703 个 Slice LUT、5,857 个寄存器、60/140 个 BRAM tile。首轮 DMA 路由在 142.857 MHz 的裕量为 +0.632 和 +0.045 ns。DMA 的 166.667 MHz 物理优化后仍差 0.108 ns，发布频率为 142.857 MHz。[DMA 高频时序报告](results/orbit_cubes_dma_167_attempt.rpt) · [普通版时序](output/orbit_cubes_timing.rpt) · [DMA 分频检查](results/orbit_cubes_dma_clocks.tsv)

## 复现

```sh
vivado -mode batch -source transfer/build.tcl -tclargs build/cubes build/cubes/out orbit_cubes_dma 166.666667
vivado -mode batch -source transfer/qualify_clock.tcl -tclargs build/cubes/life.runs/impl_1/system_wrapper_routed.dcp build/cubes/dividers 6 7 8
python3 -m transfer.stage_clock build/cubes orbit_cubes_dma build/cubes/dividers 7 transfer/output
c++ -x c++ -std=c++17 -O3 -pthread -shared -fPIC transfer/orbit_reference.cu -o /tmp/orbit_cpu.so
nvcc -std=c++17 -O3 -shared -Xcompiler -fPIC transfer/orbit_reference.cu -o /tmp/orbit_cuda.so
python3 -m transfer.benchmark_orbit_cubes oracle.json --generate
python3 -m transfer.benchmark_orbit_cubes board.json --reference oracle.json
python3 -m transfer.benchmark_orbit_cubes cpu.json --reference oracle.json --library /tmp/orbit_cpu.so
python3 -m transfer.benchmark_orbit_cubes cuda.json --reference oracle.json --library /tmp/orbit_cuda.so
```

本次构建原始 166.667 MHz DMA 路由的建立裕量为负。构建脚本会在写出诊断报告后报时序未闭合。路由检查点和实现生成的位流用于后两条命令的逐分频复核；只有建立与保持裕量均通过的频点会被打包。对于普通八路版，构建类型选 `orbit_cubes`，在同项目执行 `transfer/close_route.tcl` 后，使用 `transfer.stage_clock` 的 `--rerouted` 模式发放 166.667 MHz 版本。命令行可用 `--bitfile transfer/output/orbit_cubes.bit` 选择它。

实测包含 14 个公共搜索域。对非恒等规则，独立 NumPy 演化器枚举整个原始域，再对所得初态按新模板筛选。恒等规则用闭式计数核对，包括全 64 位和已固定全部为活的情况。原始记录包含建表时间、板端安装或桌面准备时间、单次同步查询、交替新模板、1/16/128 模板批量的耗时。每种后端运行三个进程，每次舍弃首轮后再测 15 轮。单次查询预先解析模板。批量计时从输入缓冲区已填好开始，结束时完整计数和最小初态已回到调用端。[各模板的独立参考答案](results/orbit_cubes_oracle.json)
