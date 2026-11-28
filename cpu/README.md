# ARM 搜索后端

此后端接受与 FPGA 搜索器相同的 `Query`，对相同的种子 ID 序列计数。两个 ARM 核共享只读配置，各自搜索一段连续的序列，输出按原始查询顺序合并。Python 通过 `ctypes.CDLL` 调用原生 C 代码，C 函数运行期间释放 GIL。

```sh
gcc -O3 -std=c99 -mcpu=cortex-a9 -mfpu=neon -mfloat-abi=hard -shared -fPIC cpu/life_cpu.c -o cpu/liblife_cpu.so
python3 -m cpu.native examples/glider.json --workers 2 --samples 3
python3 -m cpu.check
```

Python 调用方式为 `from cpu.native import search_cpu`，然后调用 `search_cpu(q, samples=3, workers=2)`。第四个参数 `library` 可指定共享库路径。在 x86 Linux 上可用 `gcc -O3 -std=c99 -shared -fPIC cpu/life_cpu.c -o cpu/liblife_cpu.so` 构建可移植位图版本。输出的 `engine` 给出实际编译的后端。

每个状态由两组 8×16 位 NEON 向量表示。行内移位产生左右邻居，向量抽取跨越上下半窗，以按位加法并行计算全部 256 个单元。检查覆盖从初态至末代的每一步，任何一代触及 16×16 窗口外圈都判为无效。长时间演化时，确认静止或二周期后可直接跳至目标代。需要最小周期时，演化中首次回到目标相位的时间必须等于查询周期。

当 `transient=0` 时，固定活格、种子掩码和所需活死格可编译为种子位约束。对连续 ID (`stride=1`)，每个二进制前缀代表一个范围。利用剩余可变位数给出种群上下界，整段跳过不可能满足查询的 ID。纯模板查询还能整段计入满足条件的后缀。`processed` 是完整覆盖的种子 ID 数，`state_trials` 是实际构造位图的次数。`batch_seconds` 包含分块与线程调度，不含命中模板的 Python 回放。在全域五细胞东南滑翔机查询中，共覆盖 33,554,432 个 ID，实际演化 53,130 个五细胞初态，命中 36 个。
