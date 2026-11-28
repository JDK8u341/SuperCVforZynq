# 板上通用查询与 RTX 4060 Laptop GPU

Conway B3/S23，无限死背景。两侧使用同一 JSON 解析器、坐标和组合范围。Cortex-A9 路径在 Zynq-7020 的 ARM 上运行；CUDA 路径运行在本机 Windows 和 RTX 4060 Laptop GPU 上。板上通用查询沿用已部署的 `general.search` 和 `general.prepared` 接口。

## 2026-11-28 实测

在已准备好的八位置观测上，**板上公开 notebook 接口 `plan.count(mask)` 用时 9.836 µs，RTX 4060 Laptop CUDA 用时 14.800 µs，板上快 1.50 倍。** 两端从不同的 Python 整数模板开始，返回完整的 Python 任意精度整数。准备阶段只编译几何布局，运行期间每个模板都重新计算。测量前至少预热 250 ms，再以乱序遍历全部 256 个互异模板。Cortex-A9 的 P10–P90 为 9.615–10.131 µs，CUDA 为 13.6–35.4 µs。这项板上计算运行在 ARM。相同算法在本机 Ryzen 原生 CPU 上的中位数约 0.2 µs，接近本次桌面计时器分辨率。三端一次性准备与加载分别为 ARM 16.32 ms、RTX 110.44 ms、Ryzen 2.14 ms。[ARM 原始记录](bench_cuda_notebook_arm.json) · [RTX 原始记录](bench_cuda_notebook_rtx.json) · [Ryzen 原始记录](bench_cuda_notebook_x86.json)

完整 JSON 查询每次从已读入内存的字典重新建立搜索计划。以下含本机进程间提交、候选生成、匹配与计数回传，排除首次初始化和网络。两个硬件均使用同一个 Python 计时器脚本，各取 51 次稳态中位数。[ARM 逐轮记录](bench_cuda_arm.json) · [RTX 逐轮记录](bench_cuda_rtx.json)

| 每次重新规划的计数任务 | 命中 | Cortex-A9 | RTX CUDA |
| --- | ---: | ---: | ---: |
| 多时刻人口、模板和位移 | 4 | 2.049 ms | 0.1334 ms |
| Gosper 枪修复 | 1 | 7.239 ms | 0.2041 ms |
| 72 个未知位、八个相互独立的未来活格 | 147,578,905,600,000,000 | 5.966 ms | 0.2967 ms |

复用两个后端的几何布局，在常驻 Python 工作进程间传递变化的人口或模板参数，板上和 GPU 的中位数分别为多时刻查询 0.794 / 0.0644 ms，Gosper 枪修复 4.559 / 0.0764 ms，八位置观测 0.290 / 0.0507 ms。每个参数都会得到独立核对的命中数。[ARM 参数和计时](bench_cuda_prepared_arm.json) · [RTX 参数和计时](bench_cuda_prepared_rtx.json)

同一批局部观测的应用入口也影响延迟。通过八字节二进制进程协议调用原生引擎，普通模式的端到端中位数为 ARM 103.23 µs、RTX 41.05 µs、Ryzen 12.90 µs。单独打开原生计时模式后，从已收到模板到完整计数可供 C/C++ 调用者读取，ARM 用时 3.282 µs，RTX 用时 17.55 µs。该原生口径排除了两端进程通信与 Python 调用。[ARM 进程计时](bench_cuda_service_arm.json) · [RTX 进程计时](bench_cuda_service_rtx.json) · [Ryzen 进程计时](bench_cuda_service_x86.json)

批量接口接收新的模板数组，计算后返回连续的多字整数数组。256 个模板单次提交，板上用时 371.37 µs、RTX 用时 29.45 µs、Ryzen 用时 11.20 µs。其中前两者的 1 / 8 模板批次分别用时 53.53 / 63.24 µs 和 16.80 / 26.65 µs。GPU 将小批模板作为内核参数直接传入，256 个模板由一个内核并行处理。每个批量配置的 256 次调用均核对完整结果。[ARM 批量计时](bench_cuda_batch_arm.json) · [RTX 批量计时](bench_cuda_batch_rtx.json) · [Ryzen 批量计时](bench_cuda_batch_x86.json)

## 任务和核验

- 多时刻滑翔机查询从一个 3×3 初态中生成 126 个五活格组合，在第 1 代限制活死格，在第 3 代限制人口，并要求第 4 代反向平移后等于初态。两侧找出的四份完整解逐项相同。
- Gosper 枪修复有 34 个固定活格、4 个未知格，在第 30、34 代观测局部模板并在第 30 代限制人口。两侧都找到唯一解，补活 `(14,5)`、`(22,1)`。两项任务的完整见证均与原 MiniSat 路径核对，并逐个独立重放。
- 八个相距足够远的输出位置构成第三个查询。每个输出都受周围 3×3 的九个未知初态位影响。固定为活的输出有 140 种局部赋值，固定为死有 372 种。改变八位活死模板产生 256 个查询，总体答案按活输出数 `k` 等于 `140**k * 372**(8-k)`。每轮均校验完整整数。

任意时间点的人口及模板通过通用 CUDA 位板计算，一份候选使用一个线程块。此对照实现支持本次测试的紧凑工作区、完整计数和见证导出。初态人口范围通过组合枚举。输入有局部可分解观测时，两端执行相同的因果分解。对于已准备的一代独立观测，ARM 与 CUDA 直接编译同一份整数计算源码，均按模板实参重新计算。CUDA 每次把完整多字整数传回主机，Cortex-A9 直接写主机内存。[位板与 CUDA 接口](bench_cuda.cu) · [共用局部组合数公式](local_math.h)

## 复测

PYNQ 板与 Linux 桌面先构建原生引擎。安装 Python 头文件和 `python3-config` 后，构建脚本也会生成 CPython 快速绑定。板上运行以下命令可以测量直接的 notebook API 延迟。

```sh
cd /home/xilinx/jupyter_notebooks/LifeSearch
sh general/build.sh
/usr/local/share/pynq-venv/bin/python -m general.bench_cuda_notebook --output /tmp/life-notebook.json
```

Windows 使用 CUDA 12.8、Visual Studio 2022 Build Tools、Clang 和当前 Python 的开发头文件。下面以 Python 3.12 为例，DLL 和 GPU 扩展放在同一临时目录。

```powershell
$pyroot = python -c "import sys; print(sys.base_prefix)"
$py = Join-Path $pyroot 'python.exe'
$pylib = Join-Path $pyroot 'libs/python312.lib'
$gpu = Join-Path $env:TEMP 'life-general-cuda.dll'
$gpulib = Join-Path $env:TEMP 'life-general-cuda.lib'
$service = Join-Path $env:TEMP 'life-local-cuda.exe'
& .\general\build_windows.cmd
& .\general\build_python_windows.cmd $pyroot $pylib
& .\general\bench_cuda_build.cmd $gpu $service
& .\general\build_python_windows.cmd $pyroot $pylib $gpulib (Join-Path $env:TEMP '_local_cuda.pyd')
& $py -m general.bench_cuda_notebook --cuda $gpu --output (Join-Path $env:TEMP 'life-notebook.json')
```

其他入口包含重新规划的完整查询、预先准备布局后的动态人口和模板、批量缓冲区和两个原生进程之间的二进制协议。板上运行时省略桌面参数。各脚本会保存逐轮耗时。[完整查询](bench_cuda.py) · [可变参数查询](bench_cuda_prepared.py) · [批量缓冲区](bench_cuda_batch.py) · [二进制进程协议](bench_cuda_service.py)
