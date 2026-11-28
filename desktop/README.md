# Ryzen 和 CUDA 生命游戏搜索工具

先按文末命令把所需的 Ryzen 或 CUDA 后端构建到 `desktop/bin`。在项目根目录运行 `python -m desktop.search`，Windows 也可使用 `.\desktop\search.ps1`。PowerShell 入口会查找 `LIFE_PYTHON`、PATH 中的 Python 或本机 Codex Python。两个后端共用查询格式，已有的 PYNQ 查询文件可以直接复用。Python 3.8 或更新版本即可运行，无需安装 Python 第三方包。选择依据和完整测量条件见[搜索选型建议](../SEARCH_GUIDE.md)。

## 运行

```powershell
# 找出 8×8 框内的全部无定子 P2
python -m desktop.search exact examples/statorless_phoenix.json --backend ryzen

# 从含未知格的模板恢复无定子 P15
python -m desktop.search exact examples/statorless_pentadecathlon.json --backend cuda

# 在整个模板范围内找出符合多时刻约束的初态
python -m desktop.search general general/gosper_recovery.json --backend cuda

# 用同样的查询在 Ryzen 上计数
python -m desktop.search general general/gosper_recovery.json --backend ryzen --count-only

# 对前 2^25 个种子搜索 256 代闪烁器前驱
python -m desktop.search seed examples/blinker_precursors_256.json --backend cuda

# 同时求两个独立观测点的四种活死组合
.\desktop\search.ps1 local examples/local_observations.json --masks examples/local_masks.json --backend ryzen
```

| 命令 | 输入与输出 | 后端适用范围 |
|---|---|---|
| `exact` | [矩形与周期 JSON](../exact/README.md)，逐行 JSON 返回完整位图和末尾汇总。可用 `--count-only` 或 `--limit N` | Ryzen 支持整个原生查询格式，含人口、连通、对称和边界。CUDA 支持下述紧凑搜索 |
| `general` | [多时刻约束 JSON](../general/README.md)，一个 JSON 对象返回 `hits`、`solutions`、`exhaustive`。默认返回全部解，支持 `--count-only`、`--limit N`、`--timeout 秒` | 两端共用因果分解与独立回放。CUDA 紧凑位板每个分量最多 30 个相关未知格，并要求位板与快照能放进每块约 48 KiB 的共享内存。Ryzen 可用 `--solver` 指向本机 MiniSat 作 SAT 搜索 |
| `seed` | [5×5 种子编号查询 JSON](../README.md)，返回完整命中数。CUDA 和 Ryzen 的 D4 前驱还返回 `sum_ids`。Ryzen 可用 `--samples N` 返回重放过的样本，`--workers N` 调整线程数 | Ryzen 通用位板接受完整种子格式，匹配的三活格 P2 前驱计数会使用并行 D4 后端。CUDA 支持下述两个四代域和三活格 P2 前驱 |
| `local` | 用 `--masks masks.json` 提交非空整数数组。返回每个模板的完整整数计数和位序 `sites` | 适用于第 1 代的 1–64 个独立观测点，各点依赖的初态未知格不能重叠 |

CUDA 的 `exact` 支持空白框内 P1、P2 和无定子 P2，框宽至多 8、高至多 16、面积至多 64。普通 P2 枚举见证的面积上限为 36，计数可用宽至多 5、高至多 10 的转移法。静物计数支持至多 8×8。带初态模板或 `on`、`off` 的查询支持宽 1–28、高 1–16、至多 16 个未知格、最小周期 1–64。人口、对称、连通等附加筛选交给 Ryzen。GPU 枚举行前沿超过容量时会返回错误。用于精确搜索的 CUDA 位板见证和计数均检查无限死背景。

CUDA 的 `seed` 支持 5×4 全部非空种子和 5×5 恰有五活格的四代右下平移。三活格 P2 前驱支持以编号零开头的任意连续前缀和 0–65535 代的目标时刻。前缀越短时，D4 后端仍扫描整个代表域。CUDA 种子入口返回计数和编号和，导出种子样本可用 Ryzen 或 PYNQ。四代接口的一次性命令含 GPU 初始化开销，基准报告中的微秒数来自常驻会话。

查询失败返回非零退出码。可中断的一般查询会在 JSON 标明 `stop` 与 `exhaustive`。CUDA 一般查询在两个内核批次之间检查超时，整批结束后才返回。精确搜索的 `--limit` 控制输出见证数，共用 CPU/CUDA 的紧凑内核会先完成搜索。使用附加筛选时，Ryzen 原生精确搜索支持提前停止和 `max_nodes`。

## 在 Python 中复用

通用搜索可以在同一个进程中复用 CUDA 扫描器，节省反复启动进程的时间。下面的 `binary()` 会按操作系统找到本机已构建的动态库。

```python
import json
from pathlib import Path
from desktop.search import binary
from general.cuda import CUDAScanner
from general.search import search_general

scanner = CUDAScanner(binary("general-cuda", library=True))
spec = json.loads(Path("general/gosper_recovery.json").read_text())
result = search_general(spec, limit=0, scanner=scanner)
```

改用 Ryzen 时，省略 `scanner`。重复改变观测位图时可用 `prepare_general(spec)`，将 `GPUBackend(binary("general-cuda", library=True))` 传给 `backend` 即可使用 CUDA。常驻计划支持 `plan.count(mask)` 和 `plan.batch(n)`。[常驻计划和多字整数接口](../general/README.md)

批量提交紧凑振荡器查询时，用 `with exact_session("cuda") as session:` 持有工作进程，循环调用 `exact(spec, "cuda", session=session)`。两个函数都在 `desktop.search`，将 `"cuda"` 改为 `"ryzen"` 即可用同源 CPU 内核。每次仍完成一轮新搜索。

重复运行同一个专用种子查询时，可用 `desktop.seed_cuda.seed_session(binary("seed-cuda", library=True), query)`。传入 `life_search.Query`，在 `with` 块中重复调用返回的计数函数。密集四代域会复用 CUDA Graph，五活格域和 D4 前驱复用设备缓冲区。

## 重新构建

Windows 下需要 PATH 中的 LLVM Clang 及 OpenMP 运行库构建 Ryzen，需要 CUDA Toolkit 和 Visual Studio 2022 C++ Build Tools 构建 CUDA。默认 CUDA 目标为 RTX 4060 使用的 `sm_89`，其他 GPU 可通过环境变量 `LIFE_CUDA_ARCH` 指定。Python 装在其他位置时，可设置 `LIFE_PYTHON` 指向实际解释器。

```powershell
.\desktop\build_windows.cmd ryzen
.\desktop\build_windows.cmd cuda
```

Linux 或 WSL 下，Ryzen 构建需要支持 OpenMP 的 C/C++ 编译器和 Python 3。CUDA 构建需要 NVIDIA 驱动与 `nvcc`。Windows 和 Linux 会各自查找对应平台的二进制。

```sh
sh desktop/build_linux.sh ryzen
sh desktop/build_linux.sh cuda
```
