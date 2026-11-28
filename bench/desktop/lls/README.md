# Logic Life Search 与 PicoSAT 对照

通过 Oscar Cunningham 的 Logic Life Search v6 命令行枚举解，版本固定为 `8ba22e1f77ceda9ceb52d02c33c4bbe091265242`，求解器为 Ubuntu Jammy 的 PicoSAT 965-2。使用上游的 B3/S23 转移编码方法 1 和 `-n` 全解枚举。每次 SAT 后由上游加入排除该解的约束，再次运行 PicoSAT。 [上游源代码](https://github.com/OscarCunningham/logic-life-search/tree/8ba22e1f77ceda9ceb52d02c33c4bbe091265242)

在 Ubuntu 22.04 amd64 的项目根目录运行下列命令。安装脚本把程序和提取的发行包放在指定临时目录，无需系统级安装。

```sh
work_dir=$(mktemp -d)
bash bench/desktop/lls/setup.sh "$work_dir"
python3 bench/desktop/lls/search.py smoke --lls "$work_dir/upstream/lls"
python3 bench/desktop/lls/search.py nonempty20 --lls "$work_dir/upstream/lls" --seconds 180
python3 bench/desktop/lls/search.py five25 --lls "$work_dir/upstream/lls" --seconds 180
```

输入为真空背景中的五张 16×16 网格。第零代使用居中的种子变量，第四代将同一变量向右、向下各平移一格。第一至三代只在从初始边界每代扩张一格可触及的范围内允许未知细胞。其余位置均强制为空。`nonempty20` 的五列四行表示编号 0 至 2²⁰−1，并要求非空。`five25` 使用整个 5×5 初态框并约束第零代恰有五个活细胞。

脚本从每份 SAT 解的完整 CSV 初态恢复编号，用独立的稀疏元胞算法重放四代。仅当所有编号互异、重放均符合位移、且枚举最终返回 UNSAT 时输出完整 JSON，其中 `seed_ids` 已排序，`sum_ids` 是编号之和。`seconds` 含生成输入、启动 LLS、编码、所有求解及重放。超时会终止整个子进程组并以失败状态退出。3×3 五细胞小样例解为 2245、3265、6308、7298，随后 PicoSAT 证明无其他解。
