# Zynq-7020 与桌面生命游戏搜索基准

2026 年 11 月 28 日在 Zynq-7020 PYNQ 和搭载 Ryzen 7 8745H 的桌面测试平台上实测。三项查询中，RTX 4060 Laptop GPU 的用时最短。四代密集搜索中，FPGA 以 2.997 ms 完成，速度是桌面 Golly QuickLife 的 29.8 倍。Windows 原生 lifealg 用时 1.528 ms，专用 CUDA 用时 0.308 ms。

## 四代平移搜索

规则为 Conway B3/S23，要求完整图样在四代后恰好向右、向下各移动一格。种子按 5 列逐行编码，平移放置和不同初相分别计数。两组均穷尽指定空间。

| 搜索后端 | 密集搜索，前 1,048,576 个编号 | 五活格搜索，全域 33,554,432 个编号 | 两列对应的并行配置 |
| --- | ---: | ---: | --- |
| Zynq-7020 FPGA | 2.997 ms | 70.719 ms | 24 通道，100 MHz |
| RTX 4060 Laptop，专用 CUDA | **0.3077 ms** | **0.0694 ms** | 1 个 GPU |
| Rokicki lifealg AVX23，Windows 原生 | 1.528 ms | 0.1177 ms | 16 / 16 进程 |
| Rokicki lifealg AVX23，WSL2 | 1.967 ms | 0.299 ms | 12 / 6 进程 |
| lifelib AVX-512，WSL2 | 3.065 ms | 0.356 ms | 12 / 6 进程 |
| Golly QuickLife，WSL2 | 89.180 ms | 4.810 ms | 12 / 12 进程 |
| Golly HashLife，WSL2 | 319.825 ms | 12.323 ms | 12 / 12 进程 |
| Logic Life Search + PicoSAT，WSL2 | 1,801.626 ms | 2,723.918 ms | 单求解进程，枚举到 UNSAT |

密集查询只排除空态，桌面模拟器演化 1,048,575 个非空种子。五活格查询允许在全部 25 个位置里任选 5 个，只有 53,130 个合格初态。桌面模拟器和 CUDA 直接生成这些组合；当前 FPGA 位流仍按编号扫描全域。该任务里，桌面组合枚举省去了约 632 倍的候选量。Windows lifealg 比 FPGA 快约 601 倍，CUDA 快约 1,019 倍。计时差距同时反映硬件和候选生成算法。

密集查询中，FPGA 和 lifelib 的耗时接近。按 51 轮排序的第 10 至 90 百分位，FPGA 为 2.987–3.034 ms，lifelib 为 2.602–3.851 ms。热身一轮的另一组测试中，lifelib 为 2.639 ms、FPGA 为 3.048 ms。这两者的先后次序会随测量条件变化。[FPGA 逐轮计时](results/board_steady.json) · [lifelib 逐轮计时](results/lifelib_steady.json)

## 第 256 代闪烁器前驱

穷尽全部 33,554,432 个种子。要求第 256 代人口为 3、零位移最小周期为 2，并剔除演化中触及 16×16 工作区外圈的候选。三种实现均找到 **1,599,112** 个前驱。

| 搜索后端 | 墙钟中位数 | 种子/秒 | 计时轮数 |
| --- | ---: | ---: | ---: |
| RTX 4060 Laptop，专用 CUDA | **0.1502 s** | 2.23 亿 | 7 |
| 项目 CPU 位板引擎，Ryzen / WSL2，12 进程 | 2.2220 s | 1,510 万 | 3 |
| Zynq-7020 FPGA，24 通道 | 3.6360 s | 923 万 | 5 |

CPU 和 CUDA 在证明状态已经固定或进入二周期后，跳过剩余的等价演化。当前 FPGA 的通道按相同的代数同步推进。CUDA 比 FPGA 快 24.2 倍，桌面 CPU 快 1.64 倍。FPGA 单独完整导出 1,599,112 个编号时，板上导出器报告 4.541 s，共 6,396,448 字节。[FPGA 原始数据](results/board.json) · [CUDA 原始数据](results/cuda.json) · [CPU 原始数据](results/native.json)

## 校验和计时

| 查询 | 命中数 | 命中编号之和 |
| --- | ---: | ---: |
| 四代密集搜索 | 24 | 4,415,796 |
| 四代五活格搜索 | 36 | 141,439,284 |
| 256 代前驱搜索 | 1,599,112 | 26,155,588,885,306 |

桌面每轮都校验命中数和编号之和。FPGA 的编号通过另一次实板全量导出核验。两项四代搜索还用独立的 Logic Life Search 枚举到最后一个 UNSAT，各运行三次，所有编号逐项等于 FPGA 导出，并逐个用稀疏元胞模拟重放。长查询检查了全部 FPGA 导出编号的范围、顺序、唯一性和校验和，另取首、中、末三个见证独立重放。[SAT 全解记录](results/lls.json) · [板上导出与回放记录](results/board.json)

四代主表采用至少 250 ms 连续预热后 51 次独立完整查询的墙钟中位数。CPU 各分片通过常驻进程接收命令，从发出搜索指令计到最后一个进程返回结果，包含候选生成、演化和判定。CUDA 包含任务提交、设备计数清零、同步和计数回传。FPGA 在板上计时，包含 ARM 配置 MMIO、等待及读回计数。三者均从引擎就绪开始，排除程序构建、首次初始化及网络。FPGA 的完整编号导出另计，桌面对照在计数时同时累计编号之和。

LLS 使用独立命令行全解流程，表中取三次完整启动的中位数，包含 Python 启动、编码、求解、读出全部见证和稀疏回放。256 代各引擎先完整预热一次。桌面各引擎的计时串行执行。首次短测另保留了 Windows 的 1/8/16 进程、WSL 的 1/6/12 进程数据。主表选用稳态复测配置中各查询的最低中位数。[逐轮数据目录](results/) · [统一计时器](run_workers.py)

## 运行环境与复测

- Windows 11 专业版 build 26200，Ryzen 7 8745H，8 核 16 线程，系统可见内存约 15.3 GiB。Windows CPU 对照使用 Clang 22.1.8 构建原生 x64 程序。RTX 4060 Laptop GPU 有 8,188 MiB 显存，驱动 621.01，CUDA 12.8.93，目标 sm_89。
- WSL2 测试环境 使用 Ubuntu 22.04.5、内核 6.6.87.2、GCC 11.4.0，为虚拟机分配了 6 核 12 线程。原生 Windows 和 WSL2 的结果同时受编译器、调度和可用核心数影响。
- PYNQ 2.7.0，Zynq-7020，PL 实测 99.999999 MHz。三组计数分别消耗 218,457、6,990,512、363,506,522 个 PL 活动时钟。位流 SHA-256 为 `cd22d028153974dd3c3c75b901388bd0ed4321959a359377907d69dfafbe0b24`。
- QuickLife、HashLife、lifelib 和 lifealg 使用固定版本的上游演化内核，专门编写的适配器负责批量装填、分片及特征匹配。LLS 直接运行上游命令行。CUDA 和长查询 CPU 行均为本项目实现。构建说明见 [Golly](golly/README.md)、[lifelib](lifelib/README.md)、[lifealg](lifealg/README.md)、[Logic Life Search](lls/README.md)、[CUDA](cuda/README.md) 和 [CPU 位板](native/README.md)。

例如，在项目根目录构建 lifelib 后，可用以下命令复测同一组短查询。

```sh
work_dir=$(mktemp -d)
LIFELIB_SOURCE="$work_dir/lifelib" sh bench/desktop/lifelib/build.sh "$work_dir/lifelib-search"
python3 bench/desktop/run_workers.py --engine lifelib --binary "$work_dir/lifelib-search" \
  --workers 6 12 --warmup-ms 250 --repeats 51 --job 1048576:0 --job 33554432:5 \
  --out "$work_dir/lifelib-steady.json"
```

在 PYNQ 的 Python 环境中，从仓库根目录运行 [board.py](board.py)。传入 `--steady-short` 执行四代稳态测试，省略 `--steady-short` 执行全部查询及完整编号导出校验。
