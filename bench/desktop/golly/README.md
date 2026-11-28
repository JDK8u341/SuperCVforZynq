# Golly 桌面基准

适配器直接调用 Golly 的 QuickLife 和 HashLife 引擎。两者使用同一组 5×5 种子，检查 Conway B3/S23 下四代后是否恰好向右、向下各平移一格。

在 x86-64 Linux 或 WSL2 的项目根目录中构建。使用与板上基准相同的 Golly 源码版本。

```sh
work_dir=$(mktemp -d)
git clone https://github.com/AlephAlpha/golly.git "$work_dir/golly"
git -C "$work_dir/golly" checkout 53bdb74e48cd0792f87a2e3e6a5bb0c5d7d5af0e
sh bench/desktop/golly/build.sh "$work_dir/golly" "$work_dir/golly-search"
"$work_dir/golly-search" quicklife 1048576 0 0 1
"$work_dir/golly-search" hashlife 33554432 5 0 1
```

参数依次为引擎名、种子编号上界（不含）、人口筛选、分片编号、分片总数和可选的批大小。人口参数 0 枚举所有非空种子；参数 5 用组合数定位分片起点，再按编号递增枚举恰有五个活格的种子。多核运行时同时启动分片 0 到 N−1，测量所有分片完成的墙钟时间。各分片的 `hits`、`sum_ids` 和 `evolved` 可以相加，`xor_ids` 可以按位异或。

默认每批 1,024 个种子，可指定 1 到 2,048。每批创建一个新的 Golly 世界，各种子之间的间距为 16 格。四代后每个种子的活动区域仍在各自 13×13 的范围内。适配器先检查平移目标的全部活格，再核对活动区域总人口，以排除额外的活格。

设置 `LIFE_BENCH_PERSIST=1` 可保持工作进程。进程打印 `READY` 后，每收到一行 `GO` 就重新执行同一分片并输出一行 JSON。关闭标准输入会结束进程。每次执行都包含候选生成、批内世界的构造、演化和结果验证。
