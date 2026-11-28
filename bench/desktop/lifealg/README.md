# 桌面 SIMD 对照：Rokicki lifealg AVX23

本程序使用 Tom Rokicki 的 `lifealg` 版本 `4ab7a8a154a81c6eeaee586a543aef8c8eefb20a`。每一代均调用上游 `avx23algo::nextstep(0,1,0)`，再调用 `swap()`。规则计算直接编译自未经修改的 `avx23.cpp`。适配器负责生成编号、打包初态、为 SIMD 分配对齐缓冲区、检查位移和汇总结果。上游引擎使用 256 位向量，构建参数 `-march=native` 允许编译器按构建机器的指令集优化。 [上游仓库](https://github.com/rokicki/lifealg/tree/4ab7a8a154a81c6eeaee586a543aef8c8eefb20a) [演化源码](https://github.com/rokicki/lifealg/blob/4ab7a8a154a81c6eeaee586a543aef8c8eefb20a/avx23.cpp)

查询固定为 B3/S23、T=0、P=4、位移 (1,1)。每批最多 256 个候选，每个候选独占 16×16 区域，5×5 初态位于两轴坐标 5..9。四代内最远可达 1..13，候选之间始终隔离。第四代的全部 256 个元胞与平移后的初态逐位比较。五细胞任务直接枚举组合，并按合格初态序号均分工作量。

在支持 AVX2 的 x86-64 Linux 环境中从项目根目录执行以下命令。若已在本地检出指定版本，可通过 `LIFEALG_SRC=/path/to/lifealg` 使用该副本。

```sh
work_dir=$(mktemp -d)
LIFEALG_SRC="$work_dir/lifealg" bash bench/desktop/lifealg/build.sh "$work_dir/lifealg-search"
"$work_dir/lifealg-search" 1048576 0 0 1
"$work_dir/lifealg-search" 33554432 5 0 1
```

参数依次为搜索上界（不含）、人口筛选（0 表示所有非空初态，5 表示恰好五个活细胞）、分片编号和进程总数。单个进程单线程运行。JSON 输出包含合格初态数 `eligible`、命中数 `hits`、命中编号的 64 位总和 `sum_ids` 和本进程耗时 `worker_seconds`。启用 `LIFE_BENCH_PERSIST=1` 后，进程输出 `READY`，每收到一行 `GO` 就完整执行一次指定分片，标准输入结束时退出。每轮包括引擎初始化、候选生成、模拟、比较及资源释放。

小规模校验使用前三位分片编号 0、1、2 和总分片数 3。编号范围 [0,8192) 内有 8191 个非空初态，其中 1287 个恰有五个活细胞。两种查询均得到 6 个命中，编号总和 30136，与 Python 无限平面参考实现一致。
