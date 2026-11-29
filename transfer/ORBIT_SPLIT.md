# 将 P1／P2 搜索分成两个局部约束问题

给定初态模板，`--split` 在最大 8×8 的矩形内精确计数，并返回按位图数值排序的最小非空解。支持 0–20 个自由格、静物、最小周期为 2 的振荡器，以及无定子 P2。规则可在运行时更换，包括 `B2en3-an6n8/S2345a`。每代都要留在框内，外部为无限死背景，规则须满足 B0 关闭。

```sh
python3 -m transfer.orbit_pipe examples/int_statorless_split.json --split
```

该模板有 32,768 个初态。输出为 28 个解，最小初态的八行位图依次为 `0, 0, 4, 2, 0, 0, 0, 0`。用 `--library` 指定同一份 CUDA 或 CPU 动态库可在桌面运行，CPU 支持 `--workers`。

## 如何剪枝

把自由格按空间位置分成 A、B 两组，每组最多 10 格。枚举 A 时，把 B 中尚未决定的格子记为未知。对于半径为 1 的 Moore 邻域，经过一代，可能受它们影响的格子都在 B 向八个方向扩展一格的范围内。只保留在已知范围满足周期回归的赋值。二周期无定子还要求任何已知的初始活格都不能在第一代继续存活。再交换 A、B 重做一次。

每个完整解的两个半赋值都必然通过各自的必要条件。两组不相交，所以每一对半赋值唯一确定一个完整初态。最后逐对执行精确的周期、无定子、非空及越界检查。在局部投影中，阶段间把框外设成死格是安全的，因为所有合法完整轨道都满足这个条件。完整检查另行验证外圈，以排除在无限平面上会逸出的图案。

两张候选表在 PL 内的四块 36 Kb BRAM 上生成，每次提交都重建。随后每拍送入一对候选，解数和最小初态一并在 PL 上归约。输入写入、规则切换、剪枝、完整核验都保留在查询接口内。这个数据规模只需 16 KiB 候选表，未使用外部 DDR3。

## 同任务实测与选型

单位为 µs。每个后端三轮独立进程，每轮舍弃第一次提交再取 15 次中位数，第二轮反转顺序。表里取三个中位数的中位数。计时覆盖提交、搜索与同步返回完整计数和最小解。ARM 可复用同一模板的配置寄存器，每次仍重建两张候选表并完整核验。Ryzen 7 8745H、RTX 4060 Laptop 均测试了同一种空间分区和同一种精确剪枝；桌面另有直接枚举基线。

| 模板 | 解数 | 完整核验对数 | 直扫 PL 142.857 | 直扫 PL 166.667 | 剪枝 PL 166.667 | 直扫 CUDA | 剪枝 CUDA | 剪枝 Ryzen 单线程 | 剪枝 Ryzen 最多 8 线程 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 指定规则静物，16 自由格 | 268 | 3,360 | 514.6 | 447.4 | 56.3 | 47.6 | 55.4 | 93.3 | 153.4 |
| 指定规则无定子 P2，15 自由格 | 28 | 1,147 | 284.2 | 251.5 | 43.1 | 35.7 | 37.4 | 60.2 | 59.8 |
| 指定规则静物，20 自由格 | 1,124 | 15,440 | 7,403.4 | 6,353.5 | 138.3 | 269.7 | 51.9 | 416.3 | 450.1 |
| 指定规则无定子 P2，20 自由格 | 56 | 73,984 | 7,403.1 | 6,352.8 | 489.7 | 401.3 | 57.4 | 3,515.9 | 1,085.6 |
| 恒等规则静物，20 自由格 | 1,048,575 | 1,048,576 | 7,402.8 | 6,352.5 | 6,343.0 | 222.7 | 151.6 | 17,737.8 | 3,302.5 |

板上搜索指定规则的 20 自由格静物，剪枝后耗时为原 142.857 MHz 版本的 1/53.5。只比较同一频率，算法贡献 45.9 倍。CUDA 采用相同剪枝后，这道题又比 PL 快 2.7 倍。恒等规则保留全部半赋值，完整核验数等于原始候选数。静物、无定子 P2 的模板若能排除大量半赋值，板上选此核。高周期或飞船用六代流水线。桌面也能跑时，应对实际模板分别计时。[19 个模板、9 个后端配置和原始记录](results/orbit_split_summary.json) · [独立穷举参考](results/orbit_split_oracle.json)

## 硬件时序

166.667 MHz 初次布线的建立裕量为 −0.028 ns。继续做布线后物理优化后，建立裕量达到 +0.064 ns，保持裕量为 +0.062 ns，使用 4,565 个 Slice LUT、2,855 个寄存器和四块 RAMB36。在实板上读取时钟树得到 166.666665 MHz。[最终时序](output/orbit_split_timing.rpt) · [资源](output/orbit_split_utilization.rpt)

## 复现

```sh
vivado -mode batch -source transfer/build.tcl -tclargs build/split build/split/out orbit_split 166.666667
vivado -mode batch -source transfer/close_route.tcl -tclargs build/split build/split/closed orbit_split
python3 -m transfer.stage_clock build/split orbit_split build/split/closed 6 transfer/output --rerouted
sh build_arm.sh
c++ -x c++ -std=c++17 -O3 -pthread -shared -fPIC transfer/orbit_reference.cu -o /tmp/orbit_cpu.so
nvcc -std=c++17 -O3 -shared -Xcompiler -fPIC transfer/orbit_reference.cu -o /tmp/orbit_cuda.so
python3 -m transfer.benchmark_orbit_split oracle.json --generate
python3 -m transfer.benchmark_orbit_split board.json --reference oracle.json --repeats 15
python3 -m transfer.benchmark_orbit_split cuda.json --reference oracle.json --library /tmp/orbit_cuda.so --repeats 15
python3 -m transfer.benchmark_orbit_split cpu8.json --reference oracle.json --library /tmp/orbit_cpu.so --workers 8 --repeats 15
```

`--direct` 在相同接口下使用无剪枝枚举，`--reverse` 反转测试顺序。`--generate` 用独立的 NumPy 实现在带外圈的网格上直接穷举。测试保留有解、零解、两张候选表全部装满、最高位被占用及边界外出生的情况。各次计时均同步取得解数和最小图案，模板转换、首次提交、后续查询分别记录。
