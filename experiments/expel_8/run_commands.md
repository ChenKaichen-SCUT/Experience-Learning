# ExpeL-8 复现与核验

在仓库根目录运行。归档阶段使用 Python 3.13.12、NumPy 2.4.2、SciPy 1.17.1、threadpoolctl 3.6.0，数值计算使用 4 个线程。脚本可直接复用已提交的 CPU 向量和参数。无需启动 Qwen、下载 MPNet 或安装运行游戏。图形脚本另需 Matplotlib。

## 核验现有结果

```powershell
python -E -u experiments/expel_8/run.py verify --full
```

默认只读发布目录。完整核验验证 Git 阶段树、全部旧模型和新文件哈希、读权限隔离、原始回执、续程去重计数、新头的带权目标与梯度、候选分数、每方向的游戏配对区间，以及所有评价表。数据重建与评分重放在系统临时目录完成。各模型验证最优条件时还独立将软标签拆为正负两项，截距单独验证。

## 从冻结输入重新训练和预测

```powershell
python -E -u experiments/expel_8/run.py replay
```

该命令只重建 ExpeL-8。默认使用新的 `.local/expel8/replay-*`，也可给 `--out` 指定空目录。最终比较归档预测文件及六份科学评价输出。压缩文件中不写当前时间；性能计时单独保存。精确字节重现适用于相同的数值环境，独立数值核验允许显式的浮点误差。

需要逐阶段操作时，可在空目录中复制发布的 checkpoint 清单，然后依次运行以下命令。训练和推断分别启动三个受限进程，每个进程只见自己的数据。若仅处理一个验证方向，可在 `train` 或 `predict` 后加 `--split UV_N`、`--split U_V` 或 `--split V_U`。

```powershell
$env:EXPEL8_OUT = Join-Path ([IO.Path]::GetTempPath()) ("expel8-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $env:EXPEL8_OUT | Out-Null
Copy-Item experiments/expel_8/outputs/checkpoint_manifest.json $env:EXPEL8_OUT
foreach ($stage in @('data','split','freeze-training','train','freeze-models','predict','freeze-predictions','evaluate','seal-evaluation')) {
    python -E -u experiments/expel_8/run.py $stage
    if ($LASTEXITCODE -ne 0) { throw "ExpeL-8 failed at $stage" }
}
Remove-Item Env:EXPEL8_OUT
```

## 从 GitHub 全新检出

```powershell
python -E -u experiments/expel_8/remote_verify.py --commit HEAD --full
```

工具从 GitHub 建立新的对象库，检出指定提交、完整的 ExpeL-8、所需的冻结依赖及 1,169 个早期回执文件，核对远端里程碑标签，然后在新检出内执行完整验证。可用 `--proxy` 提供所处网络的 Git HTTPS 代理。结束时输出实际远端 main、检出提交、干净工作区和本地 JSON 核验记录路径。

## 阶段顺序

| 封存内容 | Git 提交 |
|---|---|
| 用户协议、比较方法、权重和决策标准 | `50532dafff615352fa6be1da26353c8803660dbf` |
| 全部真实续程、原始游戏划分、训练与评价代码 | `899abeccd9f2bbd0a7999772f22f84506f502895` |
| 九个外部价值头 | `90847dc6d71eacc6f68ded0232bafba7556bda9f` |
| 全部验证预测，尚未连接验证标签评分 | `27b5f276aa79bc0cc802f3c9db4d3ac4e257be6e` |
| 独立评价、逐对结果、失败证据 | `d59f49872ea0f03b84439240cee981acee6bb9a5` |

ExpeL-7 的注解标签为 `expel-7-action-effect-v1`，解引用后指向 `55c97fa57e674375f5d7d40b513af867ed719dfe`。在任一 Git 检出中可用 `git rev-parse 'expel-7-action-effect-v1^{commit}'` 检查。
