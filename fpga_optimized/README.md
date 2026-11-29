# 四代对角飞船 FPGA 搜索器

该搜索器在 Zynq-7020 上枚举 Conway B3/S23 的初态，检查四代后的**整幅图样**是否沿任一单位对角线平移。支持 5×4 和 5×5 初始窗口。默认位流用片上 ROM 保存通过保守预筛的前缀或种子，每次请求都在 PL 上完成精确演化和比较。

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

生成器将初始窗口的一角留作未知，其余格子组成前缀。每个前缀同时维护必活格和可能活格，连续传播四代。如果某个格子的必然结果与初态向东南平移后的目标冲突，该前缀的所有补全都可以删除。逐格传播可能丢失格子间的关联，保留下来的候选仍需精确演化。

5×4 密集域的每个前缀留 5 个自由位。1,741 个通过初筛的前缀各展开 32 个初态，共 55,712 个。5×5 密集域的每个前缀留 8 个自由位。对精确人口 1–5，另从留 5 个自由位的前缀中生成指定人口的种子。5×5 五活格查询有 53,130 种组合，其中 1,541 个送入 PL。

每条流水线每拍接收一个候选，四次 B3/S23 更新分成八级，精确比较完整末态。搜索方向统一为东南，命中时按查询方向镜像种子，恢复原始编号。32 条通道分别累积命中数、64 位编号和及最多 64 个见证。驱动独立回放返回的见证。

候选表含 15,658 个 25 位字（含对齐填充），逻辑数据共 47.8 KiB。密集搜索从片上 ROM 读前缀，低位由计数器展开。此版本不访问 PL 外接 DDR3。可用 `python -m fpga_optimized.check_domain` 核对三态传播的全部 19,683 种局部输入，以及两个窗口中全部 1–5 活格初态。

## 重建与核验

生成器需 Python 3.10 以上，默认 32 通道。使用空构建目录。加上 `--legacy` 可重建旧反射枚举位流。

```sh
build_dir=$(mktemp -d)
python3 fpga_optimized/generate.py "$build_dir/rtl" --lanes 32
vivado -mode batch -source fpga_optimized/build.tcl -tclargs "$build_dir" fpga_optimized/output
iverilog -g2012 -s tb -o "$build_dir/p4-test" "$build_dir/rtl/design.v" fpga_optimized/tb.sv
vvp "$build_dir/p4-test" +dense
```

在 PYNQ 的 Python 环境中，从仓库根目录执行 `sh fpga_optimized/build_arm.sh` 构建原生驱动、Python 计数绑定和常驻测量程序。实板校验会核对 48 组人口、窗口尺寸及方向的全部见证，另含固定格、掩码别名、空态、大计数、步长和区间回绕的 6 组回归。

```sh
python3 -m fpga_optimized.bench_board bench/desktop/results/board.json p4-results.json --reload
python3 -m fpga_optimized.latency_board p4-latency.json
```

相同四代查询的 CUDA Python 对照直接绑定已有的 CUDA 内核。用 Visual Studio x64 开发者环境和 CUDA 12.8 编译后，在项目根目录运行。结果中 `native_seconds` 包含计数清零、kernel 启动、同步和结果回传，`wall_seconds` 还包含 Python 调用和返回。

```bat
nvcc -O3 -std=c++17 -arch=sm_89 -shared fpga_optimized/cuda_binding.cu -o "%TEMP%\p4_cuda.dll"
python -m fpga_optimized.latency_cuda "%TEMP%\p4_cuda.dll" "%TEMP%\p4_cuda.json"
python -m fpga_optimized.latency_cuda "%TEMP%\p4_cuda.dll" "%TEMP%\p4_cuda_quotient.json" --symmetry
python -m fpga_optimized.latency_cuda "%TEMP%\p4_cuda.dll" "%TEMP%\p4_cuda_sieve.json" --sieve --graph
```

`--symmetry` 使用旧位流的反射枚举。对照当前 PL 时使用 `--sieve --graph`，它从同一个生成器取得完全相同的候选，预先把输入编号放入显存。在每次计时调用中，GPU 重新演化四代、比较、清点并同步返回两个整数。

运行 `python -m fpga_optimized.bench_cuda_suite <DLL> <JSON>` 可比较直接枚举、对称枚举以及两者各自的 CUDA Graph 版本。Graph 会预先实例化计数清零、演化和到锁页主机内存的复制。每次调用均重新提交计算并等待同步。测试按正序、逆序各运行一遍，将同一配置的 102 轮计时合并。
