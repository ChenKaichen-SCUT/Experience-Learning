# 复核与重现

在仓库根目录运行。在普通 Python 环境中安装 NumPy 和 threadpoolctl 即可复算归档。远端核验通过 GitHub 建立单独检出，重新构造实际模型请求和 M2 特征，核对参数、分叉、费用、统计、工作区和两个历史标签。不会启动游戏或 Qwen。

~~~powershell
python -E -u experiments/expel_11/run.py verify --full
python -E -u experiments/expel_11/remote_verify.py --commit HEAD
~~~

若工作站使用 GitHub 代理，可以给第二条命令传入 --proxy。核验回执位于 .local/expel11/github-*/verification.json。归档中已保存所有新增文本的原生编码。安装原冻结 CPU MPNet 的工作站也可独立重编码每一个新向量。

~~~powershell
.local/fd2/env/Scripts/python.exe -E -u experiments/expel_11/native_audit.py
~~~

## 原始工作站采集顺序

实际采集依赖此前锁定的 Qwen GGUF、llama.cpp、CPU MPNet、本地 ALFWorld 游戏文件、固定 Docker 镜像以及原生 Python。另行重现时，分别设置 EXPEL11_OUT 和 EXPEL11_WORK 为专用目录。已完成的确定性条件不需要重复执行。每条正式路径先查已封存的结果，发生技术中断时只恢复同一次尝试。

~~~powershell
python -E experiments/expel_11/run.py checkpoint
python -E experiments/expel_11/run.py regression
python -E experiments/expel_11/run.py test
python -E experiments/expel_11/run.py freeze
python -E experiments/expel_11/run.py execute
python -E experiments/expel_11/run.py seal-results
python -E experiments/expel_11/run.py score-A
.local/fd2/env/Scripts/python.exe -E -u experiments/expel_11/native_audit.py --record
python -E experiments/expel_11/run.py analyze
~~~

原工作站将版本核对、算法、工程测试、正式配置及结果分别提交。结果封存后才运行 score-A。A 的诊断只读取当时已经可见的输入，无法更改 A 的动作。每个 B 决策的 ready 文件先于实际环境动作落盘，其完整内容及哈希保存在该条路径中。未执行动作的反馈在汇总轨迹中始终为空。全部首次分叉可通过两个组各自的真实回执核对。

native_reference.py 从旧静态 P1 请求及固定的上游观察显示函数取得独立复核参照。release.py 生成版本链和文件清单，供 verify.py 使用。完整性核验在没有原生游戏运行时的全新检出中也可执行。
