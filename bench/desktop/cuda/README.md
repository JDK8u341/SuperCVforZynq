# RTX 4060 Laptop GPU 对照

这个 CUDA 程序专用于本次测试的三个 B3/S23 查询。程序在 GPU 生成候选并校验匹配，仅将命中数和命中编号之和传回主机。桌面端计时包含任务提交、设备计数器清零、同步及结果回传。一次预热后复用 CUDA 上下文。

四代平移查询用 16 个线程处理 16 行，每行一个 32 位字并排存放两个种子。水平邻居直接移位取得，竖直邻居通过半个 warp 内的 shuffle 交换。GPU 演化四代后逐位核对完整平移图样。五细胞模式将组合序号还原为种子编号，整个搜索空间共有 53,130 个合格初态。

长暂态模式检查种子在第 256 代是否为恰好三个活细胞的最小二周期结构。每一代都检查 16×16 的外圈。发现固定点立即淘汰，首次证明二周期后按奇偶性计算第 256 代的人口。单次提交最多覆盖 131,072 个种子。

在装有 CUDA 12.8 和 Visual Studio 2022 Build Tools 的 Windows 机器上，从项目根目录执行以下 PowerShell 命令。目标架构为 Ada 的 sm_89。

```powershell
$bin = Join-Path $env:TEMP 'life-desktop-cuda.exe'
& .\bench\desktop\cuda\build.cmd $bin
python bench/desktop/run_workers.py --binary $bin --engine cuda --workers 1 --repeats 7 --job 1048576:0 --job 33554432:5 --job 33554432:256 --out bench/desktop/results/cuda.json
```
