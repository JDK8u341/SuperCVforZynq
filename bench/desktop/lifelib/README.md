# lifelib 桌面对照

适配器调用 Adam P. Goucher 的 lifelib 2.5.9 上游 B3/S23 SIMD 内核。编译固定到提交 `05632e382096925c0b1724fd59d2f0784f0213d6`；Ryzen 7 8745H 的 `-march=native` 选择 AVX-512，支持 AVX2 的其他 x86-64 机器可走 AVX2 分支。[上游源码](https://gitlab.com/apgoucher/lifelib/-/tree/05632e382096925c0b1724fd59d2f0784f0213d6)

```sh
work_dir=$(mktemp -d)
LIFELIB_SOURCE="$work_dir/lifelib" sh bench/desktop/lifelib/build.sh "$work_dir/lifelib-search"
python3 bench/desktop/lifelib/support_check.py
"$work_dir/lifelib-search" 1048576 0 0 1
"$work_dir/lifelib-search" 33554432 5 0 1
```

四个参数依次为不含的种子 ID 上界、种群筛选值、从零起算的分片编号、分片总数。种群值 0 要求非空，值 5 只枚举五位为 1 的 ID。工作进程可分片并行，以各分片返回的 `eligible`、`hits`、`sum_ids` 之和验证完整结果。`eligible` 是实际送入模拟器的种子数。

每个 32×32 图块容纳四份互不影响的 5×5 初态。连续调用上游的两代迭代内核两次，再对完整的有效区域逐位比较是否等于初态平移 `(+1,+1)` 后的图样。种子生成、图块填充、演化、全图匹配和校验和计算都在计时段内。

设置 `LIFE_BENCH_PERSIST=1` 后进程先输出 `READY`，每收到一行 `GO` 就重新执行完整分片并输出一行 JSON。该方式可单独测量已加载进程的运行时间。小样本可用 `8192 0 0 1` 核查，预期 8,191 个非空候选、6 个命中、ID 校验和 30,136；种群值 5 时预期 1,287 个候选，命中及校验和相同。
