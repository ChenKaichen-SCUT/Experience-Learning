# 运行与复核

在仓库根目录执行。已归档的研究结论可在没有 GPU、Docker、ALFWorld 或 Qwen 的机器上复核。完整复核需要 Python、NumPy、scikit-learn 和 threadpoolctl。

~~~powershell
python -E -u experiments/expel_10/run.py verify --full
python -E -u experiments/expel_10/remote_verify.py --commit HEAD
~~~

远端命令从 GitHub 创建全新的稀疏检出，核对 main、两个里程碑标签、冻结的文件和研究提交，重算历史接口、全部真实分支和指标，检查检出干净。可通过 --proxy 指定本机的 GitHub 代理。核验回执在 .local/expel10/github-*/verification.json。

## 原始采集顺序

运行实物采集需要此前封存的游戏、Docker 镜像、原生 Python、Qwen 和 MPNet。复现实验请使用独立检出或独立的 EXPEL10_OUT、EXPEL10_WORK，以免重复计入已完成的确定性实验。默认原生解释器为 .local/fd2/env/Scripts/python.exe。阶段名称对应下面的命令。

~~~powershell
python -E experiments/expel_10/run.py checkpoint
python -E experiments/expel_10/run.py regression
python -E experiments/expel_10/run.py prospective
python -E experiments/expel_10/run.py new-games
python -E experiments/expel_10/run.py select
python -E experiments/expel_10/run.py train
python -E experiments/expel_10/run.py freeze-controlled
python -E experiments/expel_10/run.py controlled
python -E experiments/expel_10/run.py analyze-controlled
python -E experiments/expel_10/run.py freeze-formal
~~~

原工作站的身份筛查与受控执行分别使用隔离的环境进程。提前排除完整的未来候选身份集合，因此仲裁训练无需等待所有筛查用 reset。正式游戏的最终清单及 reset 在任何 A/B/C 路径前冻结。只有 formal_evaluation_freeze.json 的 eligible 为 true 时才运行下面的第一条命令。第二条在门槛未通过时只发布“未运行”状态和空表。

~~~powershell
python -E experiments/expel_10/run.py formal
python -E experiments/expel_10/run.py analyze-formal
python -E experiments/expel_10/run.py costs
python -E experiments/expel_10/figure.py
~~~

原始回执在 outputs/controlled_raw 和实际启用时的 outputs/formal_raw。每份归档均含原环境回执、请求和回复、动作及停止原因。可根据 evidence_hashes.jsonl.gz 单独检查每条记录。成功距离是强制动作之后实际走到成功的动作数，失败距离为空。D̂ 的原始输入与预测在下一次模型调用前落盘。

单独封存筛查与分支回执的入口分别是 seal_screening.py 和 seal_conditions.py。原生缓存未命中核验使用原生 Python 运行 native_interface_audit.py，只重编码两个来自真实历史的文本，不增加环境交互。输出表由 summarize.py 汇总，控制案例由 casebook.py 按身份哈希选出。timing.py 记录并行阶段各自的耗时，costs.py 按物理事件记账。已发布的 stage_commits.json 给出阶段提交，release_manifest.json 覆盖本轮源文件与原始回执。协议单元测试可用 `python -E experiments/expel_10/test_policy.py` 独立运行。
