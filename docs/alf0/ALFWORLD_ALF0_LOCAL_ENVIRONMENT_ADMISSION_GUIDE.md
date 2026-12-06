# ALF0｜ALFWorld 本地实验环境准入测试

**Local Environment Admission Test for Frozen-Model Experience Learning**  
版本：ALF0-v1 · 2026-12-06  
目标执行者：能够访问用户 Windows 实验机及 Experience-Learning 仓库的代码模型。  
本文件是实施与预注册指引，不是已完成实验报告。所有新增成绩、速度和硬件可行性必须实测。

---

## 0. 给执行者的总任务

在不使用任何远程模型、不购买计算资源、不修改模型权重的前提下，将研究环境从 BrowseComp-Plus 暂时转向 ALFWorld 的官方纯文本交互环境。复用本机已下载的 Qwen3-8B-Q4_K_M、llama.cpp、本地回执与断点恢复基础设施。正式任务从官方 train 中按六类任务各预选一道，每题独立执行两次，共 6 个独立游戏、12 条首跑轨迹。主要模式为 non-thinking。每条轨迹最多 50 次模型决策机会、50 次真实环境 step（通常每轮最多一个 step）；由官方环境的 won 判断任务成功。

本轮只回答：

1. 当前本地小模型能否稳定理解并使用 ALFWorld 的动作接口，独立完成一部分真实任务？
2. 是否存在足够多的真实成功与失败，以及可以复核的成败动作差异？
3. 相对于原本地 FINDER 环境，完整交互、推理、评分、存储的实际成本是否更适合长期研究？
4. 这个环境是否值得作为下一阶段冻结模型经验学习的主实验平台？

**不开展经验学习，不生成新经验手册，不创造新工具，不进行权重训练，不开发新算法，不测试正式 held-out 验证集，不为得到好结果改变题单。** 不把 ALFWorld 选用本身称为论文创新。完成 ALF0 后停在报告和明确研究取舍；不自动启动 ALF1、FD10、BFCL 或 ScienceWorld。

硬约束：研究程序的远程模型请求和新增 API 费用均为 0。允许为安装下载公开源码、依赖、数据或将脱敏研究结果提交 GitHub；这些不是远程推理。不得读取、使用或上传旧 API 密钥。不得回退到 DeepSeek、云推理、在线评分、HF Jobs 等。没有新增总时间、总 token 或总生成时长的人工截止线；50 步是公平的游戏任务预算，而不是为节省时间而任意中止实验。物理上下文容量和技术故障按事前规则记录，允许合法断点恢复。

## 1. 为什么进行 ALF0：真实前期证据与研究边界

先只读回查以下本项目封存资料，不重新运行旧阶段：

- FD8：提交 `2aab5e56aad9312dd8f8a16158c991c02db4695a`，`reports/fd8/summary.md`。人工分页阅读器在 12 道新题上答对 12 道，工具设计不能再作为主要假设。
- FD9：提交 `7978d0cb28e6b543c4e4fa1bf50aac6d0f487772`，`reports/fd9/checkpoints/source90/status.md`。DeepSeek 30 道学习题各 3 次、67/90 正确、仅 5 道有字段证据的混合题，7 个对照。独立验证未开始。
- FD9-Qwen：提交 `921fee08926f0ce1a94a6e21293c47375a1cf3a5`，`reports/fd9_qwen/summary.md`、`three_cases/hardware_preflight.json`。3 道题四组、12 条首答，迁移没有观察到额外救回；本地运行已可用。
- 能力调查：提交 `c1f2435accdbf9d11ea342b04f60f06dc4113d32`，`reports/qwen_capability_audit/README.md`、`timing.json`、`mode_results.json`、`decisions.redacted.json`。封存 1/12，独立复核 2/12；20 个工具调用全部送达；12 条模型主动正常交卷时仍有 47–49 次工具额度。V01-N 的完整解释里有信息但答案栏遗漏，V02-F 是裁判误判；两条同期单步开关 thinking 耗时降低 48.3%，但动作改变、整题性能未知。不能由这三道题断言 Qwen 无学习能力。

历史对照时间：12 条 FINDER 首答总 10,118.1 秒，约 2 小时 48 分 38 秒；生成 9,204.2 秒（约 91% 的首答墙钟）；另有 24 次评分约 41 分 47 秒。59,517 个生成 token 中，约 95.2% 属于报告复算的推理字段。这个比例不是推理价值的度量。ALF0 若更快，是新环境、配置、任务难度和评价方式共同作用的结果，不能声称同任务速度提升或关闭 thinking 的独立因果效应。

在正式任务前执行旧发布清单的只读验证，至少核对 FD9-Qwen 三题封存结果和能力调查；失败先报告，不用新工程覆盖旧文件。原始 DeepSeek 与本地 Qwen 成绩不合并。

## 2. 官方环境与资源：先验真，再下载

### 2.1 官方来源

只使用官方 ALFWorld 数据与 TextWorld 环境，禁止自造简化房间作为正式题。以下链接于 2026-12-06 查阅；执行时记录实际 checkout 的 commit，不能把 `master` 当作不可变版本：

- ALFWorld 仓库及安装说明：https://github.com/alfworld/alfworld
- 数据说明：https://github.com/alfworld/alfworld/blob/master/alfworld/data/README.md
- 官方环境实现：https://github.com/alfworld/alfworld/blob/master/alfworld/agents/environment/alfred_tw_env.py
- 基础配置：https://github.com/alfworld/alfworld/blob/master/configs/base_config.yaml
- 官方下载脚本：https://github.com/alfworld/alfworld/blob/master/scripts/alfworld-download
- 动作语法：https://github.com/alfworld/alfworld/blob/master/alfworld/data/alfred.twl2
- 环境逻辑：https://github.com/alfworld/alfworld/blob/master/alfworld/data/alfred.pddl
- TextWorld 依赖说明：https://github.com/microsoft/TextWorld
- Qwen3-8B 模式与采样说明：https://huggingface.co/Qwen/Qwen3-8B

官方数据说明列出 train 3,553、valid_seen 140、valid_unseen 134。这是官方文档数量，不预填为本机实测数量。实际加载的可解游戏、版本与排除数量另行记录。seen/unseen 主要对应训练中是否见过环境布局，不等于六种任务类型在 unseen 中全新。

| task type ID | 官方目录/任务类型 | 任务含义 | 本轮独立题数 |
|---|---|---|---:|
| 1 | `pick_and_place_simple` | 将一个目标物放到指定位置 | 1 |
| 2 | `look_at_obj_in_light` | 找到目标物并满足灯光查看目标 | 1 |
| 3 | `pick_clean_then_place_in_recep` | 清洗后放置 | 1 |
| 4 | `pick_heat_then_place_in_recep` | 加热后放置 | 1 |
| 5 | `pick_cool_then_place_in_recep` | 冷却后放置 | 1 |
| 6 | `pick_two_obj_and_place` | 将两个同类不同实例放到指定位置 | 1 |

不把上表含义当作具体解题轨迹。真正目标、物体编号和位置从 env.reset 的官方文字返回取得。

### 2.2 Windows 上的部署边界

此前实测机器为 i7-13700F、约 31.82 GiB RAM、RTX 4060 Ti 8188 MiB 显存；PCIe 带载 Gen4 ×1；当前状态需复测。不要把 180 GB 剩余存储误当作 RAM。先查磁盘、RAM、显存、正在运行的旧服务和 WSL/Docker 可用性。避免把大量依赖和 WSL 虚拟磁盘写进曾经只有约 13 GB 空闲的 C 盘；优先使用实际空闲足够的 D/E 盘和已有配置。

TextWorld 官方文档支持 Linux/macOS；Windows 上优先使用已安装的 WSL2 Ubuntu 或现有 Linux Docker。无需启用 THOR、3D 渲染、OpenGL、MaskRCNN、预训练 BUTLER、视觉检测或远程计算。不要升级/删除现有 Python 环境，也不要未经授权安装全局系统组件、重启电脑、修改 BIOS 或防火墙。若缺少 WSL/Docker 或系统编译依赖而需管理员权限，先完成可完成的检查并报告具体阻塞；不得假装已装好。

推荐结构：Windows 主协调进程持有本地 llama-server 的回环接口；Linux 文本环境工作进程只负责 reset/step/close，由 Windows 通过 WSL 子进程 stdin/stdout JSONL 或已有 Docker stdin/stdout 桥接。这样不必把模型服务绑定到 0.0.0.0，也不依赖 WSL 到 Windows 的特殊网络设置。worker stdout 保留协议，日志转 stderr；任何路径通过显式参数/跨系统路径转换，不用拼接含空格的未转义 shell 命令。只挂载 ALF0 所需目录，不挂载旧凭证与全部历史题面。

### 2.3 安装步骤（模板，按本机实际环境执行）

在已可用的 Linux 环境中建立独立 venv，使用与实际依赖兼容的 Python 3.10/3.11/3.12 之一。先记录版本，不强制另装新 Python。示例：

```bash
# 在 Linux shell；下面的目录均为示意，按实际已授权路径设置。
# 如果已安装，请复用独立 ALF0 环境，不覆盖旧项目。
export ALF_ROOT="$HOME/alf0-runtime"
mkdir -p "$ALF_ROOT"
cd "$ALF_ROOT"
git clone https://github.com/alfworld/alfworld.git upstream-alfworld
cd upstream-alfworld
git rev-parse HEAD
python3 -m venv "$ALF_ROOT/venv"
source "$ALF_ROOT/venv/bin/activate"
python -m pip install -e .
python -m pip freeze > "$ALF_ROOT/requirements.lock.txt"
python -c 'import alfworld,textworld,yaml; from alfworld.agents.environment import get_environment; print(get_environment("AlfredTWEnv"))'
# 在导入 alfworld 之前设置实际持久数据位置。
export ALFWORLD_DATA="$ALF_ROOT/data"
```

上述 `pip install -e .` 是文本版路径，不使用 `[full]`、`[vis]`。如果 TextWorld 编译失败，先记录完整错误，按其官方 Linux 安装要求在授权下补齐依赖（如 build-essential、libffi-dev、Python 开发头文件）。不要循环盲装不相干的包。记录 `pip check`、Python/OS/包版本、上游 commit、环境配置与许可证。必要的兼容性补丁必须小、独立可审查、不能改变任务逻辑、成功判定或观察内容。

官方 `alfworld-download` 可获取数据，但所查版本默认也下载视觉检测权重。本轮可选择按同一官方脚本的逻辑只下载所需的三个文本数据归档，并复制官方 domain/grammar（不要执行 `--extra`）。从实际冻结的脚本中读取 URL、归档布局与解压顺序。当前查到的候选为：

```text
https://github.com/alfworld/alfworld/releases/download/0.2.2/json_2.1.1_json.zip
https://github.com/alfworld/alfworld/releases/download/0.2.2/json_2.1.1_pddl.zip
https://github.com/alfworld/alfworld/releases/download/0.4.2/json_2.1.3_tw-pddl.zip
```

第三个归档文件名与默认数据目录版本不同；以实际官方脚本和归档内部路径为准，不自行重命名任务或混搭其它数据版本。依官方顺序将三份文件解到同一 `ALFWORLD_DATA`，确保归档路径安全、文件完整，复制 `alfworld/data/alfred.pddl`、`alfred.twl2` 到对应 logic 路径。记录实际 URL、字节数、SHA256、上游发布的校验值（若有）及解压文件清单。若用完整官方命令，则报告额外下载体积，不启动视觉模型。验证 train 下 `traj_data.json`、`game.tw-pddl` 以及配置所需的文件存在；留住原始官方字节。没有必要解密、读取或运行验证题的目标、状态与专家轨迹。下载归档包含验证文件不等于模型已接触它们。

## 3. 本地 Qwen3-8B 配置：不再共享检索显存

### 3.1 复用锁定的现有模型

从 `protocol/fd9_qwen/model.lock.json`、原硬件预检及现有本机文件核对：

- `Qwen/Qwen3-8B-GGUF`，官方 revision `7c41481f57cb95916b40956ab2f0b139b296d974`；`Qwen3-8B-Q4_K_M.gguf`，5,027,783,488 字节，SHA256 `d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785`。
- 已安装 llama.cpp b12977，commit `1579b02545274244eb159d204218d8dfab37baf0`；保留原二进制、CUDA DLL、模板的锁定信息。实际本机有变动就如实记录，不把新量化或另一模型冒称相同。
- 原配置 25 层在 GPU、32,768 context、q8_0 KV、1 slot。它是已验证的旧起点，不是本轮必须使用的最优值。

无需重新下载已有权重。旧 Qwen3-Embedding-8B、FAISS、MCP 检索服务对 ALF0 不需要；确认它们没有运行/占用资源（只关闭本研究拥有且获准关闭的服务，不动用户其他应用）。本轮使用一个生成实例、一个当前游戏、一个模型槽位，先串行。不要照搬远程 API 的四并发。不得同时执行两条有依赖的动作。

### 3.2 硬件校准与冻结

选用不进入 12 条主轨迹的工程输入，测试 `ngl` 全层（确认实际层数和 output layer offload）与原 25 层，配合 8,192 / 16,384 / 32,768 的上下文候选与现有 q8_0 KV。优先尝试能完整保存 50 步历史且稳定的 16,384 或 32,768，若更小的容量确实通过相同完整历史压力测试才可选。无需遍历所有组合；OOM 时退回已验证稳定配置。Flash attention、线程、batch/ubatch 参照现有服务并通过 `llama-server --help` 核验，不猜参数。显存不足用较少 offload/较大稳定物理容量的组合，不靠静默删除观察。预填充与生成分开测；至少两次同一代表性短输入及一份长交互输入，区分冷、热缓存。统计 VRAM、RAM、pagefile、GPU 利用率、模型实际放置、吞吐及异常。选择规则：先保证完整观察、无 OOM 和协议正确，再优先稳定吞吐；同一测试输入比较，不能挑任务成绩选配置。

在独立烟测游戏上取得真实 reset/step 文字，构造保留原顺序的长历史容量探针（允许重复用于纯工程压力测试，标为 synthetic，不算任务），以最终模板计数确认预留正常生成空间、无自动 context shift。实际 50 步历史长度仍可能不同，正式运行逐次核对。主轨迹的上下文容量不足时归 `context_unknown`，保留证据；不无声摘要、裁掉旧观察、增大某一条容量后冒称原条件。不得给 non-thinking 输出设一个很小硬截断以制造速度优势。要求模型每轮只输出动作，以自然结束为主；最大生成空间取真实上下文余量（保留模板边界），不设置全实验生成 token 上限。

主配置明确采用 Qwen3 官方建议的 non-thinking 解码：`enable_thinking=False`（通过当前 llama.cpp 模板参数实证生效）、temperature=0.7、top_p=0.8、top_k=20、min_p=0；其它采样参数和停止规则按本机引擎实际值一并冻结。此处采用官方非思考模式推荐值而非原 FINDER thinking 参数，故 ALF0 是新基线。验证实际请求、模板已闭合/禁用 think、普通回复渠道及采样参数生效，不仅写 `/no_think` 就算切换。若需要验证 thinking 模式的独立影响，应在另一个工程小对照中保持其它参数一致；本轮不默认新增 12 条 thinking 全程轨迹。

可参考 `scripts/fd9_qwen_model.py`、`fd9_qwen_context.py`、`fd9_qwen_deployment_checks.py` 和 `qwen_audit_modes.py`。仅复用其本地 transport、实际 token 计数、消息/回执和遥测等通用实现；抽离旧 FD9 路径、任务提示词及费用依赖。不要直接调用会使用 `fd7_control`、远程 provider 或旧研究工作区的入口。

## 4. 官方任务选择与实验协议

### 4.1 只选训练集；按题而不是按动作计数

先用官方 `AlfredTWEnv(..., train_eval='train')` 的收集逻辑取得合格游戏目录列表。校验与当前版本一致的过滤规则：官方六类、文件存在、标记 solvable、排除官方不支持的 movable/sliced 等情况。不要按专家轨迹长度、模型历史表现、题目看上去容易或对象类别的个人喜好选样。

每类按下列确定性规则排序（对规范化 POSIX 风格相对 train 根目录的路径，UTF-8 字节）并取第一条：

```python
from hashlib import sha256

def selection_key(relative_game_path):
    return sha256(("ALF0-v1|train|" + relative_game_path).encode("utf-8")).hexdigest(), relative_game_path
```

候选游戏以相对路径、task type、源文件哈希去重并记录。如果同一规范路径出现冲突，先查数据完整性。只在预检前排除确证的损坏/缺失/重复文件；记下全体候选数量、排除理由、原始排序。官方标记可解不保证模型能解，也不保证 50 步内所有游戏必有可执行解；失败后不得换题。若某类缺失，报告覆盖不足，不自行合成替代游戏。

主题位 A01–A06 对应类型 1–6。每题两条从全新 reset 开始的独立运行 r1、r2，模型采样种子分别由 `SHA256(ALF0-v1|Axx|r1)`、`...|r2` 的前 8 个十六进制数转无符号整数后映射到后端可接受的非负范围；每次决策种子再由 run_id 与 decision index 派生，记录原始整数和实际送达值。不同种子不保证统计独立，但两个独立会话不得共享历史、KV 语义状态、记忆或模型生成结果。若后端不支持可靠 seed，记录限制并使用独立请求，不宣称复现逐 token 一致性。环境 random seed 与 domain_randomization 固定（不随机换房间、对象编号或任务），验证两次 reset 的文本和游戏身份一致。相同题位两次运行的第一观察应一致；不一致先诊断。

烟测用另一道预先确定且与 A01–A06 不同的 train 游戏，可取类型 1 排序中下一条，必要时另一独立复杂类烟测题。只用于协议/资源校准，不纳入主结果，不产生可注入经验，不从它们挑选任务解法或写入正式提示词。若需要替补烟测，记录规则与理由，不能更换主六题。

### 4.2 冻结表和主执行顺序

工程校准、程序测试通过后，在第一次正式 actor 请求前同时锁定：数据/模型/依赖/提示词/解析器/预算/种子/题单/评分/报告口径与后续诊断触发。推荐主队列先 A01-r1 … A06-r1，再 A01-r2 … A06-r2；全部串行。这使两次尝试不相邻且不利用前一次结果学习。主结果 6 个独立游戏、12 条尝试，不能把 12 条当作 12 个独立任务。不得把 best-of-2 当成首次正确率；r1/r2 都保留。

`protocol/alf0/plan.json` 记录该协议，`sample_manifest.json` 记录样本与次序，`model.lock.json`、`environment.lock.json`、`prompt.txt`、`score_rules.md`、`engineering_tests.json` 等分别锁定输入。实际锁定时 UTC 时间及 SHA256 写盘；更改后必须新版本，已执行结果保持原条件，不覆写或假称同组。

## 5. 任务执行器：把研究问题限定为决策能力

### 5.1 真实 TextWorld 环境

复用官方配置及 `get_environment('AlfredTWEnv')`。为避免默认 DAgger train 选项自动启用专家包装器，主 actor 使用 `general.training_method='dqn'` 选择官方无专家包装路径；这只是创建环境的设置，不训练 DQN，不加载它的模型。当前源码中此路径用 `rl.training.max_nb_steps_per_episode` 作为 episode limit；设为 50，另将 dagger 对应配置也锁为 50，便于校验。使用 CPU 环境，batch_size=1，`domain_randomization=False`，六类，goal language 采用官方既有游戏文本。按指定文件固定游戏，不依赖遍历顺序或随机 reset 恰好选中题目。

下面是示意适配骨架，必须用实际安装版本做 smoke test，尤其确认 `init_env` 返回的对象、返回元组和 `won` 字段结构（不同 Gym 版本可能有差别）：

```python
import yaml
from alfworld.agents.environment import get_environment

# cfg 是完整官方 YAML 的独立副本，路径按实际安装目录解析。
with open(config_path, encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
cfg["env"]["type"] = "AlfredTWEnv"
cfg["env"]["domain_randomization"] = False
cfg["env"]["task_types"] = [1, 2, 3, 4, 5, 6]
cfg["general"]["training_method"] = "dqn"  # 环境创建路径，不训练模型
cfg["general"]["use_cuda"] = False
cfg["rl"]["training"]["max_nb_steps_per_episode"] = 50
cfg["dagger"]["training"]["max_nb_steps_per_episode"] = 50
factory = get_environment("AlfredTWEnv")(cfg, train_eval="train")
assert game_file in factory.game_files  # 实际规范绝对路径已核对
factory.game_files = [game_file]
factory.num_games = 1
env = factory.init_env(batch_size=1)
try:
    observations, info = env.reset()
    # 核对 extra.gamefile 与冻结题位；actor 只接收 observations[0]。
    # 每轮按下文协议取得且仅取得一个实际 command。
    # next_obs, scores, dones, infos = env.step([command])
    # 读取并验证官方 won 标志，保存 score / done 等原始字段。
finally:
    env.close()
```

若需要用兼容的较低层 TextWorld 注册接口固定题位，必须保留官方 demangler、游戏文件、语言观察、状态转移和 won 语义，并用相同非主烟测游戏进行重放等价验证。不得自行重写家庭规则、成功奖励、物体转移或把合法动作生成器变成自动求解器。

### 5.2 Actor 的信息和动作接口

主测试采用 **自由生成单条 ALFWorld 文本命令**，不是从隐藏状态选择答案。Actor 得到：统一短 system prompt、实际 reset 观察（含目标和初始可见位置）、该条轨迹此前的原始动作与环境文字反馈、当前反馈。不要重复附加整个历史副本；按正常 chat 历史保留一次即可。actor 只用英文环境内容与英文固定提示，中文用于研究报告。

本轮不把 `info['admissible_commands']` 送给 actor。完整合法动作列表由 host 保存用于审计（它可能透露当前可执行的物体交互）。也不发送 `extra.gamefile`、PDDL facts、policy commands、expert_plan、原始专家示范、完整房间隐藏状态、游戏名/路径中的目标信息、正确动作或其他轨迹。当前 `won`/score/done 由 host 用来结算与停止，不需要作为下一步提示；没有成功时仍使用原环境文字反馈。主 actor 不知道正确答案或最短路径。

通用动作词汇来自官方 grammar，给足动作语法但不提供解决某类任务的专家流程。特别注意当前官方 grammar 普通放置是 `move ... to ...`，开关是 `use ...`；网上 ReAct 示例可能使用别的别名。预检以冻结环境实际接受的语法为准。

建议冻结如下原创英文 system prompt（若本机语法不同，只能在正式执行前依据源码/烟测修正词汇并记录）：

```text
You are an agent in a text-based household environment. Achieve the task
stated in the initial observation by interacting with the environment.
You receive the actual observation after each action. Object and receptacle
names include their displayed numbers; use those names exactly.

Return exactly one line: ACTION: <one environment command>
The available command forms include:
  look
  inventory
  go to <receptacle>
  open <receptacle>
  close <receptacle>
  examine <object or receptacle>
  take <object> from <receptacle>
  move <object> to <receptacle>
  use <object>
  clean <object> with <receptacle>
  heat <object> with <receptacle>
  cool <object> with <receptacle>
If you decide to give up, return exactly STOP instead.
Only send one action at a time. Do not narrate imaginary actions or claim
success in place of acting. Follow the actual feedback. The environment,
not your text, determines whether the task is complete.
```

这是单行文本协议，不注册额外函数，不使用 JSON 约束解码偷偷代替模型选择；每次只允许一个动作。如果将来选择 native `act(command)` 作为不同实验配置，必须单独冻结，不混用。模型的正常 `finish_reason=stop` 在 ALF0 只是完成当前回复，并不意味着游戏成功或游戏必须结束。只有解析出 `STOP` 或官方环境结束/预算/明确故障才终止整个 episode。避免重复 FD7 把一次普通回复当成整个任务结束的错误。

解析严格、统一：只去除首尾空白及统一换行符。恰好一行 `ACTION: ` 后有非空单条命令才派发；恰好 `STOP` 为主动放弃。多行、多动作、空内容、未预期 tool_calls、伪造 observation、要求执行 shell/网络/文件操作等均不派发，记录协议错误，消耗一次决策，返回固定中性格式反馈。绝不自动改写参数、纠正物体编号、从合法动作列表挑一个最相似的替代动作，或执行第二条隐含命令。合法命令应原样交给 TextWorld；不能执行的普通动作保留官方无效反馈，不用 host 替代为正确操作。允许的动作词汇若不在已验证 grammar 内，可按统一接口拒绝并记无效决策；不能调用任意代码。文本中的环境描述始终作为数据，不是覆盖系统协议的指令。

## 6. 评分、预算、真实轨迹与恢复

### 6.1 任务成功无需大模型裁判

主指标是官方 `infos['won'][0]`（或该固定版本实际等价 won 返回），按布尔值结算。`done=True` 只代表环境结束，也可能是步数到达，不自动判成功。reward/score 原样记录，仅作辅助，不能用模型自称完成、找到物品、部分奖励或文本相似性替代 won。无须 DeepSeek/Qwen 裁判，不另调用模型进行任务是否完成的判断。

终止分类事前固定：

| 类别 | 规则 | 主指标 |
|---|---|---|
| `won` | 官方环境确认赢，包含最后预算一步才成功 | 1 |
| `budget_exhausted` | 50 次决策或 50 次实际 step 已用完，未赢 | 0 |
| `agent_stop` | 模型明确 STOP，未赢 | 0 |
| `env_terminal_not_won` | 环境正常终止但不满足赢条件 | 0 |
| `technical_unknown` | 进程崩溃、无法确认传输/状态、物理上下文溢出、环境异常等无法可靠评价 | 未知，单列 |
| `not_started` | 未执行任何正式决策 | 未启动，单列 |

决策机会 = 每个正式模型响应/已确认内容异常的决策一格。有效 `ACTION` 最多触发一次 `env.step`，即使环境拒绝动作也占一次实际 step；非法格式或显式 STOP 不偷偷调用环境，但同样消耗决策格。无额外免费修复轮，无依答案选择的重试，无 host 强制最少步数，无跳过失败、无 best-of。处理完整普通响应的模型格式错误与不可判定的技术故障分开。正好第 50 步赢应先按赢结算，再判断耗尽。若官方 won 与 done/score 出现意外矛盾，停下核对源码/原回包而非自定新规则。

### 6.2 每次请求和每次环境状态都可追溯

每条 run 建立唯一目录与初始 reset 回执；至少逐事件保存以下信息：

- run_id、case、repeat、实际模型种子、模型/模板/配置哈希、完整输入消息与输入 token 数、普通输出和 finish reason、接收/解析结果、模型请求/响应哈希、预填充和生成计时；不以私有推理文本作为环境动作或证据。
- 每次环境动作前后 step index、实际命令、是否在执行前的官方 admissible 列表中、前后观察、合法动作列表的审计副本、won/done/score/reward、错误反馈、回包哈希、与下一轮实际输入的对应关系。若额外保存隐藏状态用于恢复或事后审计，隔离且从不送给 actor。
- 当前决策计数、环境 step 数、失败类型、模型实际生成 token、执行耗时、进程 CPU/GPU/RAM 采样、上下文容量、缓存使用、远程访问尝试数。
- 请求未完成时不凭猜测制造输出。模型响应已经落盘可复用；工具 step 的原子回执已保存不得重复应用。若进程丢失环境状态，用同一个游戏/初始 seed reset，并按已封存的实际命令序列重放到最近已确认状态，逐步核对观察、合法动作集合、won/done/score；不调用模型重生成过去动作。环境重放是恢复不是新的正式任务轨迹，记录其成本。若重放不一致或最后一步的送达不确定、无法恢复，记技术未知并停止该 run，不挑最好的一次重跑。

全部 12 条首跑完成或按预登记技术规则处置后锁定输出。任何可疑失败在 seal 后再分析。已出现的正常模型错误不得通过修改 prompt、强制合法动作或再试一次替换原成绩。

## 7. 运行分阶段：只做必要工程，不增加大规模矩阵

### ALF0-A：无模型/低成本工程验证

1. 确认官方环境和依赖可安装、官方 train 可枚举；选择主六题和独立烟测题，完成数据哈希。
2. 用烟测游戏 reset，比较两次初始观察；实际运行几条正常命令、无效命令、预算结束检查。保留原始回包，验证不会发生接口把无效命令自动变有效。
3. 在独立烟测游戏用官方专家、官方 planner 或研究者手动操作走到成功，作为正控制；另制造一个不会赢的终止（例如不完成目标用尽预算/提前停止），作为负控制。专家演示只供验收者，不给正式 actor。不要把专家没有在 50 步成功解读为任务无解；先排除环境和版本问题。最少有真实官方赢/未赢回包才开放主任务。
4. 对动作 parser、一步一调用、STOP、最后一步成功优先、非法动作、技术失败、重复响应、重放恢复、状态隔离、隐藏字段泄漏、远程请求拦截做自动测试。
5. 验证本地模型是否真的处于 non-thinking；让它在独立烟测状态生成少量合法单行动作。检查返回内容、无 `think` 生成、采样参数与 template、真实吞吐。对完整历史做 context 压力测试。烟测任务、请求、失败与费用单列，不能冒充主六题或假装没有发生。

至少以下回归应通过：`reset_identity`、`won_vs_done`、`win_on_last_step`、`invalid_format_budget`、`one_action_only`、`no_hidden_info`、`no_remote_fallback`、`episode_isolation`、`receipt_resume`、`history_exact`。如任何关键项不通过，修正工程再冻结，或报告阻塞；不要直接跑 12 条不可解释的任务。

### ALF0-B：主试验（12 条完整轨迹）

按冻结队列逐个执行，不在两次同题运行之间传递经验，不根据前六条结果调整模式、模型、数据、提示词、最大步数或可见信息。每完成一条立即保存与更新阶段状态，写明已完成/失败/技术未知/未启动及当前 run。只要关键工程可用、用户未要求停止，就完成 12 条规定轨迹；不能为了追求低耗时提前结束一个正常 episode。记录机器上的真实耗时，不编造预计成绩。

### ALF0-C：只读成败调查

12 条封存后做程序化动作核对，不默认新增模型评分。按题把两次轨迹并排，针对混合题优先检查第一个确证的关键行为差异，另外检查同错、同对。分析员可读取合法动作列表或官方逻辑作为事实核对，但模型 actor 在原时刻不能访问它们。

- 先确认在某一步两个版本分别看到了什么、当时可执行的真实动作有哪些、实际选了什么、回包发生了什么；分别记录目标、动作、观测和状态。相同游戏初始相同不代表后续每个状态相同，不将成功者后来知道的物体位置借给失败者。
- 允许把实际问题归为待确认的任务理解、寻找对象、动作语法、动作前置条件、状态追踪、顺序/子目标、重复/无进展、停止、环境/协议、其他或未知；这些是审阅标签，不是预设失败机制。一个案例允许多个解释。
- 只有见到相同前置信息、真实可执行动作差异并且实际反馈有证据，才称“直接可学习机会”；不同初始观察、猜中位置、机会不一致、仅凭成功末状态不能证明策略可学。若没有混合题，可以列有证据的不同任务成功反例与失败、但不得冒称同题对照。
- 不把“执行了很多动作”“重复开柜”“没有赢”直接等同错误原因。重复动作可能有新信息；检查观测、合法动作变化和任务需要。区分无效命令、有效但无新状态、有效探索和真实推进。统计恢复行为（例如某动作被拒绝后改变命令、获得实际反馈），不要用模型事后解释代替证据。
- 对每个混合题及若干同错/同对，给出真实动作与原反馈位置、竞争解释、后续可证伪的观察。没有模型内部状态证据就不要断言模型“知道但不做”。本轮不生成可供下一题使用的文字经验，不将人工总结注入新任务。

如必须区分环境语法与决策失败，可在主结果冻结后做一个**独立的小型诊断**：仅当两个以上不同题的主失败明显集中在无效命令/格式上，且已有同状态的合法列表，先在程序侧核查原命令和官方 grammar；如仍不清楚，可预先固定最多两个历史决策前缀（按题位/轮次取最早符合条件的状态），每个做同一模式、同一前缀的无菜单/提供当前完整合法列表各一步，记录实际候选动作与必要的一步真实环境反馈。共最多 4 次新模型决策，不完整续跑、不写经验。菜单是不同信息条件，不能并入主成绩；单步合法不等于完成任务。若非技术问题无需做，明确未触发。这个诊断仅是可选的、事前约定的小规模检查，不自动切换所有任务，不开展大规模 thinking 对比。

## 8. 统计、速度与准入判断

### 8.1 必须给出的结果

主表按六种任务分别列 r1/r2 的结果（赢/失败/未知/未启动）、决策数、实际 step 数、合法/非法动作、重复与无变化、模型输入/生成 token、墙钟和失败位置。统计 12 条尝试中的赢数/已评分数、失败数、技术未知与计划分母；按 6 个独立题聚合三种结果：两次都赢、混合、两次都失败（有未知单列）。同时报告 r1 与 r2 各自成绩、至少一次成功的题数（仅作探索辅助）、至少一次失败的题数，不能挑最好一条算首答。若有未知，给出按全部计划题位的最差/最好成功比例范围，不能只删去失败。样本很小，不能用单类 1 题估计该类总体表现，也不把一次采样的成功差归因于算法。

至少统计以下行为指标（原始观察与官方回包可复核）：

| 指标 | 说明 |
|---|---|
| 任务成功率 | 官方 won，按尝试与独立题分别报告 |
| 技术可用性 | 完整轨迹/计划数；回包一致；未知、恢复、格式异常数 |
| 有效动作比例 | 执行前在官方 admissible_commands 中的命令 / 已派发命令；兼容别名另记，不误作必然失败 |
| 无进展/重复 | 原始命令、上下文及反馈核对；不把一切重复算错误 |
| 停止/预算 | 赢的步数，主动 STOP，50 步耗尽、环境异常分别计数 |
| 可学习机会 | 同题混合数、直接可复核的动作差异、同类行为跨独立题重复数；未知保留 |
| 运行成本 | 任务墙钟、预填充/生成/env step/写盘、加载、峰值资源、实际本地 token；远程请求和费用 0 |

若能从环境原始记录获得子目标完成事实，可事后附录（不代替 won，不用于在线指导）。不能仅凭模型对自身状态的描述计算任务进度。耗时统计主任务与安装/烟测/诊断分开，报告总墙钟、逐轨迹均值/中位数/P90 或最大值、每步耗时、缓存命中与实际生成速率。环境运行无大模型评分请求（若可选诊断另计）。与原 FINDER 的耗时只作工程资源参考，禁止从不同任务直接宣称相同难度下加速。可以按实测 12 条均值外推 60/120 条同类工作量（明确不含学习、评估额外成本，非完成保证）；电费未实测就写未知，不称本地绝对零成本。

### 8.2 准入门槛：探索性决策，不是统计显著性

以下为本指引提出的事前研究取舍标准，并非官方 ALFWorld 合格线。代码执行者按规则报告，不在看见结果后移动门槛。

**优先推荐 ALFWorld 进入下一阶段规划（暂定通过）**：主任务 12 条都获得可复核的真实结局；官方胜负及回执、隔离、无远程访问检查通过；至少 3 条成功与 3 条真实失败，成功涉及至少 2 道不同题、失败涉及至少 2 道不同题；失败不主要是 parser、环境安装或状态桥接错误；优先有至少 2 道混合题及真实动作差异，或报告能复核的跨题行为机会及其局限。若没有足够同题混合机会，只能判“平台可运行，需扩大探索来源才能评估学习信号”，不是已经证明可学习。

**暂缓**：所有任务全赢或几乎全赢，真实失败太少；或成功不足 3 条，失败几乎都由语法/协议/上下文或工程问题造成；或虽有成败但找不到可执行差异/样本无法审阅。这些情况先记录是能力、选样、接口还是工程限制。不得直接从同一批结果写新算法或切换题单。若技术未知，不能把未知补为失败或宣称主 12 条全部完成。初步速度慢也可使平台不适合长期使用，即使成功率合格。

**时间只作选型参考，不作为强行截断条件**：以主任务每条中位数约 5 分钟、12 条完整任务合计约 60 分钟或更低作为建议性的低成本目标，报告是否达到及真实分布。这不是硬截止线，用户没有授权新的总时间上限。若较慢，实际完成后给出是否值得继续的判断和工作量外推，不能中途砍任务或强行缩短上下文。

**停止并另议环境**：在已确认真实环境/合法动作接口、模型配置与完整回执正常后，主样本仍几乎不能完成任务、失败缺乏可用决策信号，或运行资源不可长期承担。只提出是否另做可控动作接口/其他环境的计划，不自动运行 BFCL/ScienceWorld、不无限试提示词。12 条仅是准入探索，不能据此声称 ALFWorld 普遍不适用、Qwen 普遍不具备学习能力或某算法成立。

## 9. 代码组织、隔离、发布与复核

使用原仓库 https://github.com/ChenKaichen-SCUT/Experience-Learning 的新研究目录，父提交记录为开始执行时核对的实际 main；原阶段证据以 `c1f2435accdbf9d11ea342b04f60f06dc4113d32` 为参考，不重写旧历史。以下为建议的新增接口与文件（尚未实现，不能当成现成命令）：

```text
scripts/alf0.py                 # CLI: inspect, setup, preflight, freeze, run, report, verify, seal
scripts/alf0_env.py             # Linux worker / Windows 桥接、reset/step/replay/close
scripts/alf0_model.py           # 本地回环 transport、模板、真实 token/计时
scripts/alf0_actor.py           # 单行动作协议、预算、环境 won 结算
scripts/alf0_sample.py          # 官方 train 枚举、冻结题单、种子
scripts/alf0_analysis.py        # 成败对照和计数（无模型裁判）
scripts/alf0_release.py         # 发布清单和只读验证
tests/test_alf0*.py
protocol/alf0/{plan.json,sample_manifest.json,environment.lock.json,model.lock.json,prompt.txt,score_rules.md}
.local/alf0/                    # 唯一私有工作区：数据引用、轨迹、请求回包、worker 日志、遥测、恢复、checkpoint
reports/alf0/README.md
reports/alf0/summary.md          # 中文研究报告，回答四个准入问题
reports/alf0/engineering_checks.json
reports/alf0/hardware_preflight.json
reports/alf0/task_results.jsonl
reports/alf0/paired_results.jsonl
reports/alf0/behavior_events.redacted.jsonl
reports/alf0/qualitative_cases.md
reports/alf0/runtime_metrics.json
reports/alf0/cost_summary.json
reports/alf0/next_direction.md
reports/alf0/manifest.json
```

沿用原项目不可变回执、唯一请求 ID、原子写盘、工作区独占、恢复与公开 manifest 验证思想。旧费用账本只读不共享；ALF0 有单独本地请求计数账本，不走 DeepSeek balance/preflight/provider 路径。所有模型调用必须由本地白名单 transport 指向核验的 `http://127.0.0.1:<port>`（或同等经过验证的回环地址），禁止外部域名、代理、重定向、错误 fallback。worker 不具有模型 API/网络访问能力。离线任务阶段可在已有安全配置中运行网络隔离；不要擅自修改全局防火墙。记录 transport 拒绝测试与实际请求清单，证明无远程推理。安装下载与发布网络操作单独记录。

不得提交模型权重、依赖缓存、完整数据集、原始专家轨迹、私有题面/状态、API 凭证或系统敏感信息；公开仅提交代码、许可允许的必要示例、匿名任务 ID/哈希、脱敏动作与证据片段、指标及报告。报告注明安装/模型版本、数据来源与许可证。把原始回执保存本机可复核目录。验证公开 manifest 的文件 SHA256、统计分母、12 条任务状态、实际调用/步数、won 评分及费用为零；另在原机器使用私有回执复核完整历史和环境 replay。最后提交并推送新增 ALF0 文件至 GitHub `main`（沿用用户已授权的项目发布流程，不强推，不覆盖他人改动），从远端回读发布清单和新增文件，报告 commit。若无权限或网络失败，保留本地 commit 并报告，不能声称已经上传。

关闭本次拥有的本地模型与环境服务，保留原模型及数据，写 `closure.json`，注明所有 run 已完成/未知/未启动、远程模型请求为零、没有开启 ALF1。

## 10. 最终中文报告要求

先一句话回答“ALFWorld 是否值得作为当前本地经验学习主平台：暂定通过 / 暂缓 / 不通过，依据是什么”。再分别给出：六类各一题的真实首跑结果、两次独立尝试的成败分布、至少一个真实成败对照或未能获得对照的原因、两三种可复核的有效/失败动作及竞争解释、模型与环境协议的可靠性、实际任务耗时和未来规模外推。报告具体失败发生在哪一步，不以泛泛的“模型能力不足”替代。对于拟研究的经验问题只写候选观察与反证，不宣称已学到经验。附所有运行与工程检查复核命令、准确成本、零远程模型请求证明、真实阻塞和未做事项。

**最终研究目标不变：冻结模型从历史真实成败中学习，并改善独立新任务。ALF0 只负责验证是否拥有一个适合长期、低成本、可重复研究的环境；正式的学习集收集、文字经验提炼、冻结后独立任务评估是后续独立协议。**
