# 闪烁器前驱的独立通道

这套硬件扫描居中 5×5 种子框内的连续编号，从 0 开始，可指定终止编号和观测代数 T。命中条件是在第 T 代恰有三个活细胞，位移为零、最小周期为 2。整个演化使用旧种子引擎相同的 16×16 外圈保护条件。

每条通道自行取下一个种子。若相邻两代相等，就能确定固定点并剔除。若当前状态等于两代前、同时与前一代不同，即已证明最小二周期，按奇偶性选择 T 的相位并实际计算人口。只要出现外圈新生，立即淘汰该种子。直到 T+2 才进入二周期的种子也会得到检查。判定依据为完整位图的相等关系。

硬件分别累计每条通道的命中数和原始编号的 64 位和。需要样例时另外扫描一个递增的种子前缀，在命中时暂停对应通道，回读编号并按编号排序。样例经无限平面稀疏演化独立复核。

```python
from life_search import Query
from long_search.search import session

q = Query(transient=256, period=2, primitive=True, min_pop=3, max_pop=3)
with session() as accelerator:
    result = accelerator.run(q, sample_limit=2)
    print(result["hits"], result["sum_ids"], result["samples"])
```

24 条通道、100 MHz 的实板实现对全部 33,554,432 个编号计数用时 248.36 ms，七轮暖会话墙钟中位数；命中 1,599,112，编号之和 26,155,588,885,306。板上还在 T=0、1、8、256 验证了较小编号前缀的全部具体输出。用于比较的先前 24 通道固定位流用时 3.636 s。[实测记录](../bench/accelerators/long24.json)

从仓库根目录用 Vivado 生成位流。将 BIT/HWH 放入板上检出的仓库，再用 PYNQ 的 Python 环境运行基准。

```sh
build_dir=$(mktemp -d)
vivado -mode batch -source long_search/build.tcl -tclargs "$build_dir" long_search/output 100 24
python3 -m bench.accelerators.measure long life-long-results.json
```
