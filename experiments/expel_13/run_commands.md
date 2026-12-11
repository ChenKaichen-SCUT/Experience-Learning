# ExpeL-13 复核与运行命令

## 从已发布记录复核

在检出本轮提交的仓库根目录运行。使用 Python 3.10 或更新版本、NumPy 和 threadpoolctl。核验依赖三个里程碑标签及各冻结阶段的提交历史。该入口从已保存的身份回执、历史请求、模型参数和正式结果重建统计，可离线运行。

```sh
python -E -u experiments/expel_13/run.py verify
```

输出应包含 3,753 个官方游戏身份、3,489 份已核验的筛查回执、0 个正式游戏、3,795 项历史风险预测、15 个检索查询、30 个候选请求及历史 B/C 的 2、6 次替换。主终点可估计性应为 `false`。[发布文件哈希及分阶段提交](outputs/release_manifest.json)

## 从 GitHub 全新检出

在本轮发布提交执行以下命令。脚本从 GitHub 创建独立检出，拉取三个里程碑标签，在检出目录复算并检查工作区干净。提供本地锁定的数据压缩包目录时，它还会重新读取三份官方 ZIP 中的游戏、元数据和初态原始字节。

```sh
python -E -u experiments/expel_13/remote_verify.py --commit HEAD
python -E -u experiments/expel_13/remote_verify.py --commit HEAD --archives "E:/Experience Learning/.local/alf0/archives"
```

在需要代理的部署中，可追加 `--proxy http://127.0.0.1:7897`。发布当次另加 `--require-main-tip` 核验远端 main 正指向本次提交。脚本将 GitHub 引用、完整提交 SHA、核验输出和工作区状态写到控制台所列的 `verification.json`。如只需核对官方压缩包，可以单独运行下列命令。[原始文件索引摘要](outputs/official_catalog_audit.json)

```sh
python -E -u experiments/expel_13/catalog_audit13.py --archives "E:/Experience Learning/.local/alf0/archives"
```

## 原实验各阶段

下列顺序记录采集时使用的入口。身份筛查和原生接口工程测试使用仓库已有的 Windows Python 环境、固定的 ALFWorld/Docker 运行环境及数据。在线执行入口绑定原生 Qwen、MPNet 和 ExpeL 实现。封存后的日常核验使用上方的 `verify`。

```sh
python -E -u experiments/expel_13/run.py checkpoint
python -E -u experiments/expel_13/run.py screen
python -E -u experiments/expel_13/verify_cohort13.py
python -E -u experiments/expel_13/run.py regression
python -E -u experiments/expel_13/run.py freeze
python -E -u experiments/expel_13/run.py execute
python -E -u experiments/expel_13/run.py seal
python -E -u experiments/expel_13/run.py score-A
python -E -u experiments/expel_13/run.py analyze
python -E -u experiments/expel_13/costs13.py
python -E -u experiments/expel_13/source_audit13.py
python -E -u experiments/expel_13/catalog_audit13.py --record --archives "E:/Experience Learning/.local/alf0/archives"
python -E -u experiments/expel_13/opening_witnesses13.py
python -E -u experiments/expel_13/milestones13.py
python -E -u experiments/expel_13/release13.py
python -E -u experiments/expel_13/run.py verify
```

`checkpoint13.py` 也接受位置参数形式的 Git 代理地址。原生工程回归使用历史回复及模拟环境，真实筛查只执行 reset。此次正式名单为空，因此正式采集阶段的模型请求、环境动作以及逐游戏路径文件数均为 0。[筛查回执](outputs/new_screen_receipts.jsonl.gz) · [成本](outputs/cost_summary.json)
