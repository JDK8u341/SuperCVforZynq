# v0.2.0 搜索器选型实测

2026 年 11 月 29 日，在发布 v0.2.0 后，用 Zynq-7020、Ryzen 7 8745H 和 RTX 4060 Laptop 重新跑了三类任务。四代飞船有五种第三方引擎参与核对，非标规则由 rlifesrc 和 NumPy 穷举独立核对。表格报告从调用到获得完整答案的墙钟时间，网络和用户界面均在计时区间之外。[版本及可运行归档](https://github.com/JDK8u341/SuperCVforZynq/releases/tag/v0.2.0) · [逐轮数据](results/)

## Conway 四代对角飞船

从无限死背景出发，检查第四代是否等于初态向右下各平移一格，保留绝对位置及相位。5×4 搜索全部 1,048,575 个非空初态，得到 **24 解，编号和 4,415,796**。5×5 限五活格有 53,130 个初态，得到 **36 解，编号和 141,439,284**。板端另取回全部命中并回放，Logic Life Search 枚举到 UNSAT 并独立回放每个解。

| 工具和入口 | 5×4 非空 | 5×5 五活格 |
|---|---:|---:|
| Zynq PL，32 路、100 MHz，同候选预筛 | **23.25 µs** | **6.23 µs** |
| RTX，CUDA Graph，同候选预筛 | 33.90 µs | 19.50 µs |
| lifealg AVX23，Ryzen 原生、同候选预筛，8 线程 | 107.60 µs | **6.20 µs** |
| lifealg AVX23，Ryzen 原生、同候选预筛，单线程 | 428.0 µs | 15.7 µs |
| lifealg AVX23，Windows、反射剪枝 | 623.6 µs | 91.9 µs |
| lifealg AVX23，WSL2、反射剪枝 | 845.7 µs | 191.4 µs |
| lifelib 2.5.9，WSL2、反射剪枝 | 1.531 ms | 0.276 ms |
| Golly QuickLife，WSL2、反射剪枝 | 27.70 ms | 1.640 ms |
| Golly HashLife，WSL2、反射剪枝 | 96.40 ms | 5.010 ms |
| Logic Life Search v6 + PicoSAT 965，完整命令行枚举 | 1.402 s | 2.630 s |

前三种实现复用相同的预筛，分别对 **55,712** 和 **1,541** 个候选重新演化四代并同步返回两个整数。PL 把前缀放进 ROM，桌面在计时前生成候选。lifealg 使用新增的进程内适配器和上游原版 AVX23 演化内核，实测 1、4、8、16 线程。三次独立进程、每次预热至少 250 ms、各测 51 轮，表中取三个中位数的中位数。五活格的 lifealg 八线程三次为 **6.2、5.9、17.7 µs**，PL 为 **6.23、6.17、6.38 µs**。两者的典型延迟接近，本轮 PL 的进程间波动较小。密集 5×4 的 PL 比同候选 CUDA 快 **1.46 倍**，比同候选八线程 lifealg 快 **4.63 倍**。把范围扩大到 **5×5 全部非空初态**，两端均精确演化 2,546,944 个候选，CUDA **715.5 µs**，PL **801.9 µs**。[同候选适配器](lifealg_sieve.cpp) · [板端原始记录](results/p4_pl.json) · [CUDA 原始记录](results/p4_cuda_sieve.json)

反射剪枝的桌面适配器每项演化 311,296 或 20,040 个代表，墙钟包含向常驻进程派发和收齐分片的管道开销。每组预热 300 ms、测 15 轮，各列取 Windows 8/16 或 WSL2 6/12 进程中较快的中位数。LLS 每题独立启动三次，耗时包含编码、所有求解、解的导出及回放。LLS 提供完整解集及搜索耗尽状态。上表其余常驻计数入口只请求命中数与编号和。P4 首轮 PL 强制下载并打开会话花了 **5.14 s**；同候选 CUDA 的首轮打开用 **140 ms**，准备两项候选各用 **380、209 ms**。这些开销只需在相应会话或候选表的生命周期内支付一次。[反射适配器](../accelerators/quotient_desktop.cpp) · [LLS 全部见证](results/p4_lls.json)

## 非标规则的单份模板

规则为 **B2en3-an6n8/S2345a**。两个 8×8 模板各有 20 个自由格。要求非空、各相位满足边界、返回精确周期的完整解数与最小初态位图。无定子 P2 还要求两相的活格交集为空。P2 得到 **56 解，最小值 33816576**。静物得到 **1,124 解，最小值 13889101250810609664**。[模板和 NumPy 穷举答案](../../transfer/results/orbit_split_oracle.json)

| 搜索器 | P2 已准备模板 | P2 含模板准备 | 静物已准备模板 | 静物含模板准备 |
|---|---:|---:|---:|---:|
| 四路三值 PL，142.857 MHz | **41.83 µs** | 292.38 µs | **52.95 µs** | 302.16 µs |
| 三值 CUDA | 53.10 µs | **59.90 µs** | 62.10 µs | **72.30 µs** |
| 三值 Ryzen，单线程 | 425.00 µs | 454.40 µs | 506.20 µs | 525.30 µs |
| rlifesrc-lib 0.6.1，单线程 | 1,815.38 µs | 4,158.88 µs | 810.14 µs | 3,071.77 µs |

这里每项取 15 次中位数。前三行的“已准备”复用调用对象，仍重新进行投影、演化和归约。“含模板准备”从已经解析的模板开始，每次重新准备并搜索，复用进程、已打开的设备与规则缓存。rlifesrc 的两列分别从建好搜索世界和开始建搜索世界时计时，均枚举到搜索树耗尽。P2 的 208 个普通周期二初态中有 56 个通过无定子检查。需要运行时传入新模板时，应优先参考含准备的列。全新进程或首次切换规则的成本另外记录。[PL 热查询](results/ternary_pl.json) · [PL 含准备](results/fresh_pl.json) · [CUDA 含准备](results/fresh_cuda.json) · [rlifesrc 每轮分项](results/ternary_rlifesrc.json)

## 同域内同时提交 128 个不同模板

在上述两域分别用固定种子生成 128 组互不重复的掩码，每组钉住 1–7 个自由格，P2 有 69 份非空答复，静物有 101 份。每次提交全部 128 组并同步取回 128 对计数和最小位图，逐项对照 NumPy 独立枚举。各轮轮换次序，每配置开三个进程，各测 15 轮。[全部模板和期望答案](templates.json)

| 后端与建表方式 | P2 建表至首批完成 | P2 复用，整批 | 静物建表至首批完成 | 静物复用，整批 |
|---|---:|---:|---:|---:|
| Ryzen，项目符号索引 | **0.808 ms** | 9.70 µs | **1.673 ms** | 127.90 µs |
| RTX，项目符号索引 | 1.776 ms | 26.80 µs | 2.324 ms | **26.30 µs** |
| Zynq，PL 二分建表、DMA 查询 | 27.261 ms | 82.51 µs | 27.025 ms | 192.47 µs |
| Zynq，ARM 符号建表、DMA 查询 | 48.697 ms | 81.40 µs | 59.392 ms | 190.89 µs |
| rlifesrc 全枚举 + Rust 位掩码过滤，单线程 | 5.137 ms | **4.29 µs** | 4.036 ms | 87.81 µs |

“建表至首批完成”在常驻会话中重新建表，计入创建批缓冲、填入输入、首次提交和同步返回。“复用”使用已建表和已有缓冲，从装好输入到取得全部输出计时。板端用 156.25 MHz 常驻位流，两种建表方式都走 DMA。Rust 对照只用 rlifesrc 枚举基础域，再用本次适配器逐个匹配保存的位图。其热时间反映已枚举解集上的过滤成本。静物的 CUDA 三进程中位数为 **111.4、23.8、26.3 µs**，对延迟敏感的工作负载应同时看分布。单次建立索引并只查一批，本轮两域都是项目 Ryzen 最快；多次复用时，小解集适合直接过滤，大解集的静物由 CUDA 最快。[批量驱动](template_batch.py) · [Rust 对照](rlifesrc_batch.rs) · [原始样本](results/)

## 复现

从包含本报告的源码版本根目录运行。板端使用与发行归档匹配的 PYNQ 环境，位流及本机扩展取自 v0.2.0 归档。桌面的动态库按各引擎文档构建。运行数据文件名带 `_r2` 和 `_r3` 的配置需开启新进程重复两次。汇总检查可直接使用仓库中的原始结果，仅依赖 Python 标准库。

```sh
python -m bench.guide_v020.summarize
python -m bench.guide_v020.template_batch generate new-templates.json
python -m fpga_optimized.latency_board p4_pl.json
python -m fpga_optimized.latency_cuda "$P4_CUDA_LIBRARY" p4_cuda_sieve.json --sieve --graph
python -m transfer.benchmark_orbit_split ternary_pl.json --ternary --reference transfer/results/orbit_split_oracle.json --repeats 15
python -m bench.guide_v020.template_batch single fresh_pl.json
python -m bench.guide_v020.template_batch batch batch_pl_capture.json --builder capture
python -m bench.guide_v020.template_batch batch batch_pl.json --builder software
python -m bench.guide_v020.template_batch batch batch_desktop.json --library "$CUBES_LIBRARY"
```

三值桌面计时在 `benchmark_orbit_split` 和 `template_batch single` 命令末尾加 `--library "$TERNARY_LIBRARY"`。参考答案和搜索器读同一份域。飞船反射适配器可用仓库的构建脚本生成，下面命令示例测 lifealg，换 lifelib 时一并更换可执行文件，Golly 同一可执行文件分别加 `--prefix quicklife`、`--prefix hashlife`。LLS 用 `bench/desktop/lls/search.py` 的 `nonempty20` 和 `five25` 两项，各跑三次。[演化器构建脚本](../accelerators/build_desktop_adapters.sh) · [LLS 安装及用法](../desktop/lls/README.md) · [CUDA 和实板构建](../../fpga_optimized/README.md) · [三值库构建](../../transfer/ORBIT_TERNARY.md)

```sh
python bench/desktop/run_workers.py --binary "$ADAPTERS/quotient-lifealg" --engine lifealg \
  --workers 6 12 --warmup-ms 300 --repeats 15 --job 1048576:0 --job 33554432:5 --out p4_lifealg.json
```

同候选适配器使用 lifealg 提交 `4ab7a8a154a81c6eeaee586a543aef8c8eefb20a`。本轮用 Windows x64 开发者环境、Clang 和 LLVM OpenMP，在 DLL 同目录放入匹配的 `libomp.dll`。依次用 `--workers 1`、`4`、`8`、`16` 测量。rlifesrc 两个 Rust 驱动链接启用 serde 的 rlifesrc-lib 0.6.1 与 serde_json，在依赖库的构建环境中运行。批量驱动额外启用 `-C target-cpu=native`。[lifealg 版本说明](../desktop/lifealg/README.md) · [rlifesrc 单份驱动](../../transfer/rlifesrc_census.rs)

```sh
clang++ -std=c++17 -O3 -march=native -fno-strict-aliasing -shared -fopenmp -I"$LIFEALG_SRC" bench/guide_v020/lifealg_sieve.cpp -o lifealg_sieve.dll
python -m bench.guide_v020.lifealg_sieve ./lifealg_sieve.dll lifealg_sieve_8.json --workers 8
rustc --edition=2021 -O -C target-cpu=native -L "dependency=$DEPS" --extern "rlifesrc_lib=$RLIFESRC_RLIB" --extern "serde_json=$SERDE_JSON_RLIB" bench/guide_v020/rlifesrc_batch.rs -o rlifesrc_batch
./rlifesrc_batch bench/guide_v020/templates.json 15 > batch_rlifesrc.json
rustc --edition=2021 -O -L "dependency=$DEPS" --extern "rlifesrc_lib=$RLIFESRC_RLIB" --extern "serde_json=$SERDE_JSON_RLIB" transfer/rlifesrc_census.rs -o rlifesrc_census
./rlifesrc_census transfer/results/orbit_split_oracle.json 15 int_statorless20 int_still20 > ternary_rlifesrc.json
```
