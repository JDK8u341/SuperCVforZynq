# 四代对角飞船 FPGA 搜索器

该搜索器在 Zynq-7020 上枚举 Conway B3/S23 的初态，检查四代后的**整幅图样**是否沿任一单位对角线平移。支持 5×4 和 5×5 初始窗口。每次调用都会在逻辑阵列里重新生成候选、演化和比较。预生成的 ROM 只存取向信息和通用子集组合。

## PYNQ 调用

```python
from life_search import Query
from fpga_optimized.search import session

q = Query(period=4, dx=1, dy=1, min_pop=5, max_pop=5)
with session() as pl:
    count = pl.prepare_count(q)
    hits, sum_ids = count()       # 完整执行一次，返回 (36, 141439284)
    details = pl.run(q, sample_limit=3)
```

保持会话可以跨查询复用位流和 MMIO 映射。获取会话、位流下载和见证回放各自有开销。每个会话与其他生命游戏位流共用同一个板锁。退出会话后，已经创建的计数调用会报告会话已关闭。

四代对角查询可使用初始人口范围、活死模板、5×5 内的固定格、掩码和首个编号。连续区间支持回绕和由种子掩码产生的重复图样；每个原始编号仍单独贡献一次计数。非单位步长支持全掩码和空固定格。精确人口为 1–5 或非空全域时使用硬件直接枚举。其他支持的条件先在硬件中获得所有符合平移关系的图样，再将它们恢复成符合查询的种子编号。

## 搜索原理

1. 在初始窗口最上与最下两行，各选横坐标 0、1、3、4 处的四个格子。它们的 256 种赋值在水平、垂直及同时反射下形成 76 类。每类固定一个最小代表。剩余 12 或 17 个格子在每个代表下直接生成。给定初始人口时只生成缺少的指定个数的活格。
2. 若代表的某种反射和先前反射产生了相同的八格赋值，则跳过这一反射。每个原始初态只有唯一的八格赋值，又因所选反射可逆，对应唯一的剩余格赋值。这保证完整枚举，也避免对称图样被重复计数。
3. 反射保持生命规则，方向会相应翻转。对每个代表只演化一次，再并行与四种平移目标比较。有限非空图样的两个不同平移不可能相等，因此每条通道每拍最多产生一个命中。通过选中的逆反射恢复原编号。
4. 每个时钟向每条流水线送入一个候选。每一代分成两级，先对相邻三格计算奇偶和进位，再合并三行，使用 B3/S23 生成下一代。综合前根据 5×5 初态对所有可能活格计算保守上界，只为有机会存活的格子生成逻辑。所有可能的第四代活格均参加最终相等比较。
5. 通道分别累加命中数和 64 位编号和，每通道保存前 64 个见证。软件收集后按原始查询顺序返回；需要超出捕获容量的见证时，由软件路径重算。CPU 对每个展示的样例独立回放。带掩码的连续区间通过按位统计直接求出同一图样的编号数与编号之和。

在 2²⁰ 个编号的非空查询中，流水线处理 311,296 个代表（此数含被淘汰的零态）。在 2²⁵ 个编号的五活格查询中处理 20,040 个代表，覆盖全部 53,130 个合格种子。

两个查询的覆盖与去重可以通过 `python -m fpga_optimized.check_domain` 独立核验。验证器展开所有代表并逐个标记原始编号，包括最终没有命中的候选。

## 重建与核验

生成器需 Python 3.10 以上。按实际须构建的通道数传入 `--lanes 16` 或 `--lanes 32`。使用空构建目录。

```sh
python fpga_optimized/generate.py /tmp/p4-build/rtl --lanes 32
vivado -mode batch -source fpga_optimized/build.tcl -tclargs /tmp/p4-build fpga_optimized/output
iverilog -g2012 -s tb -o /tmp/p4-test /tmp/p4-build/rtl/design.v fpga_optimized/tb.sv
vvp /tmp/p4-test
```

在板上执行 `sh fpga_optimized/build_arm.sh` 构建原生驱动、Python 计数绑定和常驻测量程序。实板校验会核对 48 组人口、窗口尺寸及方向的全部见证，另含固定格、掩码别名、空态、大计数、步长和区间回绕的 6 组回归。

```sh
PYTHONPATH=. /usr/local/share/pynq-venv/bin/python -m fpga_optimized.bench_board bench/desktop/results/board.json /tmp/p4.json --reload
PYTHONPATH=. /usr/local/share/pynq-venv/bin/python -m fpga_optimized.latency_board /tmp/p4_latency.json
```

相同四代查询的 CUDA Python 对照直接绑定已有的 CUDA 内核。用 Visual Studio x64 开发者环境和 CUDA 12.8 编译后，在项目根目录运行。结果中 `native_seconds` 包含计数清零、kernel 启动、同步和结果回传，`wall_seconds` 还包含 Python 调用和返回。

```bat
nvcc -O3 -std=c++17 -arch=sm_89 -shared fpga_optimized/cuda_binding.cu -o "%TEMP%\p4_cuda.dll"
python -m fpga_optimized.latency_cuda "%TEMP%\p4_cuda.dll" "%TEMP%\p4_cuda.json"
python -m fpga_optimized.latency_cuda "%TEMP%\p4_cuda.dll" "%TEMP%\p4_cuda_quotient.json" --symmetry
```

第二个命令把 FPGA 同样的反射商空间、人口组合生成和四方向匹配移植到 CUDA。两者使用同一套四代 GPU 演化原语。这个对照用于区分搜索空间缩减与硬件流水线对耗时的贡献。

运行 `python -m fpga_optimized.bench_cuda_suite <DLL> <JSON>` 可比较直接枚举、对称枚举以及两者各自的 CUDA Graph 版本。Graph 会预先实例化计数清零、演化和到锁页主机内存的复制。每次调用均重新提交计算并等待同步。测试按正序、逆序各运行一遍，将同一配置的 102 轮计时合并。
