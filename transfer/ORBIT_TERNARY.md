# 用三值传播筛选静物与无定子 P2

二值分区搜索会把“邻域内有未定格”的位置整片跳过。对于许多规则，这些位置的下一代已经能确定。三值搜索在每个格子保存必死、必活或未知，尝试从局部规则推出更多必然结果。它适用于同一个有界计数问题，支持最大 8×8 的框和最多 20 个自由格，返回非空解数和最小初态。[原分区算法与输入语义](ORBIT_SPLIT.md)

```sh
python3 -m transfer.orbit_pipe examples/int_statorless_split.json --ternary
```

## 哪些初态能安全排除

每条二态 Moore 规则有 512 个二值邻域。允许未知格之后，共有 3⁹ = 19,683 个邻域。若把某个未知格分别补成死、活，两种结果都相同，则该格输出已确定；两种结果不同则输出未知。依次展开九个输入位，得到完整三值表。两代传播会遗失相邻不确定格之间的相关性，因此可能多留一些半初态。对任何实际补全，每个被标为必活或必死的结论都成立。

如果某格的已知末态和已知初态不同，半初态可以排除。无定子 P2 中，任一已知初始活格若在第一代必活，也能排除整组补全。投影阶段还会排除 8×8 寄存器内确定逸出指定矩形的活格。最后的二值验证执行一格外圈、精确回归、最小周期、定子和非空检查。每一对剩余半赋值只出现一次。

三值传播有早期生命游戏搜索实践。Bell 的 lifesrc 在递归赋值时传播局部约束。本实现的区别是把可以独立枚举的两组未知格送进固定深度的 PL 流水线，再对剩余的组合进行核验。[Eppstein 的搜索程序资料](https://ics.uci.edu/~eppstein/ca/search.html)

## PL 的规则存储

每个邻域按三行编码，每行三个三进制数打包为 0–26。三个五位行码拼成 15 位 BRAM 地址。ARM 每条规则只需提交 1,231 个 32 位压缩字，PL 把三值表广播给两代计算单元。每对空间相邻的格子共用两个 RAMB36E1，各存一位输出，两个端口可同时读取不同邻域。两代共占 128 块 RAMB36E1。在同一规则下重复提交会复用规则表，每次都重新生成半候选表并核验组合。

## 实板、CUDA 与独立约束搜索对照

单位为 µs，每个配置在三个独立进程中各取 15 次热查询中位数，再取三个中位数的中位数。计时包含同步返回完整解数和最小初态。指定规则均为 `B2en3-an6n8/S2345a`，表中格数指自由格数。CUDA 同算法列使用三值投影，最快列取同一模板下所有已测 CUDA 配置的最小中位数，包含旧版二值剪枝和直接枚举。

| 模板 | 完整核验对数 | 原二值 PL 166.667 MHz | 三值单路 PL 142.857 MHz | 三值四路 PL 142.857 MHz | 三值 CUDA | 最快已测 CUDA | 三值 Ryzen 单线程 | rlifesrc 库 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 指定规则静物，16 格 | 3,360 | 56.3 | 46.5 | 28.7 | 58.5 | 38.8 | 126.3 | 2,623.4 |
| 指定规则无定子 P2，15 格 | 616 | 43.1 | 27.4 | 23.8 | 64.0 | 35.0 | 69.7 | 2,901.8 |
| 指定规则静物，20 格 | 11,376 | 138.3 | 113.4 | 53.4 | 63.1 | 51.9 | 460.4 | 3,256.0 |
| 指定规则无定子 P2，20 格 | 4,900 | 489.7 | 68.0 | 42.2 | 51.8 | 51.8 | 395.8 | 4,255.9 |
| Conway 普通 P2，16 格 | 19,706 | 429.5 | 160.8 | 57.5 | 66.0 | 37.8 | 507.8 | 177.7 |
| 恒等规则静物，20 格 | 1,048,576 | 6,343.0 | 7,379.7 | 1,870.8 | 155.3 | 151.6 | 18,388.3 | — |

20 个自由格的无定子 P2，二值投影留下 272 × 272 对，三值投影只留下 70 × 70 对，核验量减少 93.4%。四路使用四个交错的 B 表存储区，各自核验、计数并取最小，末尾合并。该例消耗 3,335 拍，即 23.345 µs；公开 Python 接口从发起到取回结果为 42.16 µs，两者相差约 18.8 µs。常驻模板的原生入口在同一把锁内提交新的搜索，复用返回字典的键并为每次结果分配独立字典。本轮 19 个模板中，四路 PL 的热查询在 15 个上快于该题所有已测 CUDA 配置。恒等规则下每个半赋值都合法，完整核验仍有 1,048,576 对。rlifesrc 在 20 自由格无定子例子中枚举出 208 个普通 P2 初态，再筛出 56 个无定子初态。所有已测后端均核对了同一个最小图案。[完整对照及逐轮数据](results/orbit_ternary_summary.json) · [独立 NumPy 穷举](results/orbit_split_oracle.json) · [rlifesrc 原始样本](results/orbit_ternary_rlifesrc_r1.json)

模板也做了交错提交。顺序轮中，指定规则无定子 P2 紧跟同规则静物，两轮的中位数为 65.5 和 63.3 µs。反序轮中紧跟 Conway 规则，耗时 500.0 µs。轮内提前准备了模板，硬件在每次切换规则时上传并广播转换表。此前未使用过这条规则时，单在 Cortex-A9 上生成并压缩三值表的中位数为 449.2 µs，规则解析、准备模板及首次加载位流另计。保持同一规则连续搜多个模板能摊薄这部分成本。[交错顺序一](results/orbit_ternary_changing_board143_r1.json) · [反序](results/orbit_ternary_changing_board143_r2.json) · [交错顺序三](results/orbit_ternary_changing_board143_r3.json) · [六条规则的编表时间](results/orbit_ternary_prepare.json)

四路版实现后占 15,648 个 Slice LUT、5,190 个寄存器、136/140 块 RAMB36。142.857 MHz 的建立与保持裕量分别为 +0.001 和 +0.070 ns。单路三值版本使用 5,885 个 Slice LUT 和 134 块 RAMB36，142.857 MHz 建立与保持裕量为 +0.174 和 +0.060 ns。这个局部候选表和并发查表全部在片内完成。[四路时序](output/orbit_ternary4_timing.rpt) · [四路资源](output/orbit_ternary4_utilization.rpt) · [单路分频扫描](results/orbit_ternary_clocks.tsv)

## 复现

```sh
vivado -mode batch -source transfer/build.tcl -tclargs build/trit build/trit/out orbit_ternary 142.857143
vivado -mode batch -source transfer/build.tcl -tclargs build/trit4 build/trit4/out orbit_ternary4 142.857143
vivado -mode batch -source transfer/close_route.tcl -tclargs build/trit4 build/trit4/closed orbit_ternary4
python3 -m transfer.stage_clock build/trit4 orbit_ternary4 build/trit4/closed 7 transfer/output --rerouted
sh build_arm.sh
c++ -x c++ -std=c++17 -O3 -pthread -shared -fPIC transfer/orbit_reference.cu -o /tmp/orbit_cpu.so
nvcc -std=c++17 -O3 -shared -Xcompiler -fPIC transfer/orbit_reference.cu -o /tmp/orbit_cuda.so
python3 -m transfer.benchmark_orbit_split oracle.json --generate
python3 -m transfer.benchmark_orbit_split board.json --ternary --reference oracle.json --repeats 15
python3 -m transfer.benchmark_orbit_split gpu.json --ternary --reference oracle.json --library /tmp/orbit_cuda.so --repeats 15
```

位流、同名 HWH 和时序报告需放入 `transfer/output`。桌面用相同的三值表和空间分区，保留逐架构实现。准备模板、规则首次提交和常驻规则重复查询分别计时。一次性换规则时应把生成并上传表的成本算进去。

独立搜索对照使用上游 rlifesrc-lib 0.6.1。编译其正常发布版本，在构建的 Rust 依赖目录中指定 `--extern rlifesrc_lib` 和 `--extern serde_json` 即可用 `rustc --edition=2021 -C opt-level=3` 编译 [枚举驱动](rlifesrc_census.rs)。驱动参数依次是参考 JSON、重复次数和模板名。例如 `rlifesrc_census oracle.json 15 int_statorless20`。它用初态模板的显式已知格保留绝对位置、枚举至搜索树耗尽，再按相位交集筛无定子并返回计数和最小种子。时间包含创建搜索世界、完整搜索和归约。原始文件另给出扣除创建搜索世界后的时间。[上游源代码](https://github.com/AlephAlpha/rlifesrc)
