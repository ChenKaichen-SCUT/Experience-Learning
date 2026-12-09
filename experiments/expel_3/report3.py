"""Build the readable report from the frozen comparisons and seed-level outputs."""
from io3 import OUT,csvrows,get,raw,ungz


def table(head,rows):
    return "\n".join("| "+" | ".join(map(str,row))+" |" for row in [head,["---"]*len(head),*rows])


def report():
    m=get(OUT/"metrics_summary.json")["studies"]
    sig=get(OUT/"prediction_analysis.json")
    cost=get(OUT/"prediction_timing.json")
    idx=ungz(OUT/"training_samples.json.gz")
    summ=csvrows(OUT/"efficiency_summary.csv")
    text=[]
    def add(s): text.append(s.strip())
    def arm(d,slot,k,scope="all"): return m[d][scope][str(slot)]["arms"][k]
    def interval(x):return f"[{x[0]:+.1f}, {x[1]:+.1f}]"
    add("""# ExpeL-3 研究报告
## 历史使用反馈能否帮助冻结的 Agent 选对经验？

**在两个方向的跨集合诊断中，真实反馈最明确的用途是允许 Agent 放弃一次可能有害的召回。它没有让 Agent 稳定地挑对具体经验，也没有让预先指定的策略超过静态对照。** 固定第一位置时，情境加权方法在允许拒绝后由 130 胜升至 156 胜，静态对照为 162 胜，已发布的完整 ExpeL-P1 为 133 胜。相同 262 题上的比较均为离线回放。

两个集合都参加过前期研究。下面先报告跨集合的两个方向，再报告同集合的分组五折。观察到的组内收益不能直接外推到新分布。此次新增环境执行、Qwen 推理及经验规则均为零。

## 设计与证据

起点为 [ExpeL-2 的固定提交](https://github.com/ChenKaichen-SCUT/Experience-Learning/commit/694a715b55066e20961d3ec5fe9dc211f9b75211)。从 90 条原始历史轨迹中保留全部 27 次成功尝试，按实际示例字节归一为 19 份内容。1,167 个尝试与目标组合、2,334 条逻辑位置记录对应 1,604 个不同的历史干预。加上全部 262 个静态对照，本研究用到 1,866 个不同执行条件。ExpeL-2 原有 2,099 个不同执行还包括原召回、顺序等其他条件。1,604 个配对中有 203 次败转胜、283 次胜转败、577 次双方胜、541 次双方败。底层回执已经逐条核验。

方向 A 用 valid_unseen 的 134 个游戏学习，在 valid_seen 的 128 个游戏上测试。方向 B 对调。完整初始可见文本含任务描述和初始观察，两个方向均未发现跨侧相同游戏或完整可见文本，学习侧排除数为零。组内五折按该文本整组分配，U 有 78 组、V 有 127 组。只看目标句会丢失初始观察。候选沿用此前矩阵的范围，核心选择器不使用任务类别、游戏路径、真实未来轨迹、隐藏状态或测试标签。

[事前冻结算法与划分](https://github.com/ChenKaichen-SCUT/Experience-Learning/commit/19f47bc76cd105dfde6eaee6fe008804f7c935f6)后，单独进程仅接受可见候选、与学习情境的距离和获准的历史反馈。每条反馈是同题历史干预胜负减去原静态对照胜负。学习值按规范化内容、位置和同伴内容单独估计。所有主实验和少量反馈预测都在[独立提交中封存](https://github.com/ChenKaichen-SCUT/Experience-Learning/commit/5905ff9704341b5ee9b125c134cfd40231e64f84)，随后评估器才查表。每个候选的支持记录、最近记录、预测值和最终选择均可重算。

G0 沿用 17 条 P1 规则与两个原始静态示例。G1 选择原 MPNet 检索中最近历史文档的原最短尝试。G2 对同一范围内的不同内容均匀抽样，同时给出固定种子 42 与精确期望。G3 用相同使用方式的历史平均收益。G4 对相同反馈按当前可见任务与过去使用任务的 MPNet 距离加权。带宽是学习侧不同可见情境间非零平方距离的中位数，方向 A 为 0.6382，B 为 0.7184。完整反馈下两方向全部候选均有支持。

表中 F 表示有候选时强制选择，R 允许在最高有支持的预测收益不大于零时保持静态。无支持记录为未知，强制版退回 G1，允许拒绝版保持静态。无历史候选时所有新策略均保持静态。完整 ExpeL 是原始两示例执行，可能使用两条历史，或调整静态顺序。它的成本和成功数都取其原始回执。事前主策略是第一位置的 G4R，位置二和联合选择只作单列对照。""")
    add("## 两个方向的成功数\n\n每格为成功题数。G2 的期望允许非整数，两种位置使用同一固定随机内容。")
    names=("G0","G1","G2","G2E","G3F","G4F","G3R","G4R","FULL")
    def fmt(z):return f"{z:.2f}" if z!=int(z) else str(int(z))
    def wins(d,s,scope):
        a=arm(d,s,"G0",scope)
        return [d,s,a["n"],*[fmt(arm(d,s,k,scope)["wins"]) for k in names]]
    header=["验证","位置","题数","静态","G1","G2 种子","G2 期望","G3F","G4F","G3R","G4R","完整 ExpeL"]
    add(table(header,[wins(d,s,"all") for d in ("A","B","cross262") for s in (1,2)]))
    add("其中 224 题有合格历史候选。其余 38 题保留在总体分母中。以下只改变统计分母。")
    add(table(header,[wins(d,s,"eligible") for d in ("A","B","cross262") for s in (1,2)]))
    add("## 第一位置的主要配对比较\n\n差值单位为成功率百分点，方向均为前者减后者。游戏为统计单位。两种区间分别按游戏、按完整可见文本簇进行 10,000 次配对自助抽样。精确 McNemar 为双侧且未做多重校正。随机策略期望的逐题值为概率，只报告配对区间。")
    pairs=[("G3F-G1","G3F 与 G1"),("G4F-G3F","G4F 与 G3F"),("G4F-G2E","G4F 与随机期望"),("G4R-G4F","G4R 与 G4F"),("G4R-G0","G4R 与静态"),("G4R-FULL","G4R 与完整 ExpeL")]
    rs=[]
    for d in ("A","B"):
        for k,label in pairs:
            r=m[d]["all"]["1"]["paired"][k]
            prob=r["mcnemar_exact"]
            rs.append([d,label,f"{r['difference_pp']:+.2f}",interval(r["game95_pp"]),interval(r["visible_cluster95_pp"]),f"{prob:.4f}" if prob is not None else "不适用"])
    add(table(["方向","配对","差值","游戏 95% 区间","文本簇 95% 区间","精确 p"],rs))
    add("""第一位置，G3F 相对 G1 在 A 少 1 胜、在 B 多 2 胜。G4F 相对 G3F 两方向均少 2 胜，也均低于均匀随机的期望。允许拒绝后，两方向各比强制 G4 多 13 胜。对静态示例，A 有 4 题转胜、4 题转败，B 有 4 题转胜、10 题转败。合并描述时，G4R 相对静态为 −2.29 个百分点，游戏配对 95% 区间为 [−5.73, +1.15]。相对完整 ExpeL 为 +8.78 个百分点，[+2.67, +15.27]。G3R 合计 163 胜，相对静态仅多 1 胜，精确 p = 1.00。

第一位置的 G4R 在 224 个有候选的游戏中使用历史 90 次，拒绝 134 次，另有 38 次无候选回退。它在 A 拒绝 71 次，保住 20 次原本会发生的负迁移，也放弃 7 次正迁移。在 B 拒绝 63 次，分别保住 17 次、放弃 4 次。其余 86 次拒绝不改变胜负。若在同一方向、同样数量的有候选游戏上均匀拒绝，预计也会相对强制选择多 8.17 和 10.78 胜。实际比同拒绝率随机方案多出的 4.83 和 2.22 胜，事后条件随机化双侧概率为 0.108 和 0.478。全部增益不能归因于学会了精准识别坏经验。[拒绝收益归因](abstention_audit.json)

第二位置的 G4F 和 G3F 在两个方向均同胜数。G4R 在 A 为 82 胜，在 B 为 78 胜，相对各自静态对照分别多 3 和少 5。允许同时选内容与位置后，G4R 为 77 和 78 胜，相对第一固定位置分别少 2 和多 1。位置本身可以改变结果，自主选位置在本轮没有稳定增益。两种固定位置、联合选择、各分母的逐项转胜转败、成本和配对区间见[完整统计](metrics_summary.json)。""")
    add("## 组内五折与可达上界\n\n五个测试折各预测一次后再按游戏汇总。U 与 V 的训练和测试始终分开，表中没有把跨集合和组内预测算作两倍样本。")
    add(table(header,[wins(d,s,"all") for d in ("CV_U","CV_V") for s in (1,2)]))
    add("""在 V 组内，第一位置 G4R 有 90/128 胜，静态为 79/128，配对差 +8.59 个百分点，游戏 95% 区间 [+2.34, +14.84]，精确 p = 0.0127。在 U 组内为 79/134 与 83/134，相差 −2.99 个百分点，区间 [−8.96, +2.99]。同一 V 测试集改用 U 学习时，G4R 回到 79 胜。组内有可用规律，跨集合的结果限制了对其适用范围的推断。

若事后读取每个候选的实际胜负，并允许保留静态，A 在第一、第二、任一位置的上界分别为 103、106、113 胜，B 分别为 104、111、115 胜。联合上界 228/262 只是已测动作集合中的诊断上限，无法在预测时读取。""")
    add("## 反馈量、采集成本与任务表现\n\n下表给出第一位置、全部测试题的八个固定种子均值。括号内为跨种子标准差，单位为百分点。每个学习游戏的静态对照只计一次。稀疏配置为每种抽中内容随机选择一个位置，完整配置包括所有既有位置。")
    def ff(st,frac,dep,kind):
        return next(r for r in summ if (r["split"],float(r["fraction"]),r["depth"],r["slot"],r["scope"],r["policy"])==(st,frac,dep,"1","all",kind))
    labels={"one":"一份","two":"两份","all":"全部位置"}
    rs=[]
    for d in ("A","B"):
        for f,dep in ((.1,"all"),(.25,"all"),(.5,"all"),(1,"all"),(1,"one"),(1,"two")):
            v=ff(d,f,dep,"G4R")
            rates=[]
            for armname in ("G3F","G4F","G3R","G4R"):
                q=ff(d,f,dep,armname)
                rates.append(f"{100*float(q['success_rate_mean']):.1f} ({100*float(q['success_rate_sd']):.1f})")
            rs.append([d,f"{100*f:.0f}%",labels[dep],f"{float(v['distinct_attempts_mean']):.1f}",*rates])
    add(table(["方向","学习游戏","每题探索","平均尝试数","G3F %","G4F %","G3R %","G4R %"],rs))
    add("""在全覆盖学习游戏上，G4R 用一份、两份、完整反馈，在 A 的均值为 61.2%、61.7%、61.7%，在 B 为 58.7%、59.2%、57.5%。一份方案把尝试数降至完整方案的 27.1% 和 25.1%，但种子波动可见。完整反馈重复八次的零标准差来自学习输入完全相同，不代表抽样不确定性为零。

最稀疏配置每方向只抽 13 个学习游戏、每题最多一份经验，连对照在内平均为 23.9 和 24.1 次。第一位置约 76% 和 74% 的候选缺支持，G4R 每个种子平均拒绝 97.4 和 92.1 个有候选游戏，成功率 60.7% 和 60.9% 接近各自静态基准。由此不能推出二十多次尝试足以学会排序。完整探索时，把学习游戏从 10% 增至 100%，G4 的逐游戏平均收益预测均方误差从 0.432 降至 0.300、从 0.487 降至 0.339，但第一位置的任务成功率未单调上升。缺支持候选不计入误差，其覆盖率另列。

两种采集思路没有稳定优胜者。例如 A 中用 10% 游戏做完整探索约 84 次，G4R 为 62.0%，用 25% 游戏各探索两份约 84.5 次，为 60.7%。B 中相应成本约 101.8 与 82.0 次，结果为 59.9% 与 59.7%。两种预算并非严格相等，不能据此声称某种分配策略最优。完整的四个比例、三种深度、两个固定位置及两类测试分母均已发布。

![学习游戏比例与第一位置成功率](feedback_efficiency.png)

![独立采集尝试数与第一位置成功率](feedback_collection_cost.png)

[第二位置的反馈量曲线](feedback_efficiency_slot2.png)和[第二位置的成本曲线](feedback_collection_cost_slot2.png)用于检查位置敏感性。范围和逐种子结果见[效果表](feedback_efficiency.csv)、[均值与波动](efficiency_summary.csv)及[实际采集成本](feedback_collection_cost.csv)。""")
    add("## 模型与环境成本\n\n以下为第一位置主策略所选原始执行的资源总量，以及相对已发布完整 ExpeL 的差值。完成响应和实际尝试请求分开统计，未被模型接受的输入 token 单列。")
    rs=[]
    for d in ("A","B","cross262"):
        ar=arm(d,1,"G4R")
        for title,v in (("所选回执",ar["archived_cost"]),("减完整 ExpeL",ar["cost_difference"]["FULL"]),("减静态",ar["cost_difference"]["G0"])):
            rs.append([d,title,*[f"{v[k]:,.0f}" for k in ("calls","requests_attempted","input_tokens","output_tokens","env_steps","seconds")]])
    add(table(["方向","口径","模型响应","尝试请求","输入 token","输出 token","环境步","执行秒数"],rs))
    em=get(OUT/"embedding_manifest.json")
    ti=get(OUT/"evaluation_timing.json")
    add(f"在本机用 CPU 编码 205 个不同的初始可见文本并建立距离表用时 {em['wall_seconds']:.2f} 秒。生成全部 204 个情形的预测用时 {cost['wall_seconds']:.2f} 秒，其中 188 份输入不同，重复的完整学习样本复用同一预测。主实验两个方向的独立进程含启动与传输分别用时 "+
        "、".join(f"{cost['worker_seconds_by_distinct_plan'][idx['scenarios'][d+'-main']['plan']]:.3f}" for d in ("A","B"))+
        f" 秒。后续回执查询、统计和数据效率回放用时 {ti['wall_seconds']:.2f} 秒。这些是本轮离线时间，表中的执行秒数来自历史执行。")
    add("""## 研究判断

1. 在已有反馈中可以发现有害召回集中的使用条件。两个跨集合方向的强制选择未稳定超过原相似度或随机期望。
2. 当前 MPNet 情境加权没有提供稳定的跨集合排序增益。V 的同分布五折有正信号，换学习集合后未保持。
3. 在不人工写经验的条件下，第一位置的拒绝决策将负迁移从 51 题降到 14 题，同时正迁移从 19 题降到 8 题。
4. 今后的选择器值得保留静态选项。比较时也应加入同使用率的随机拒绝，区分总体减少暴露和准确识别有害情境的作用。
5. 尚不能确定取得超越静态基准的最低反馈量。扩大反馈降低了估计误差，未带来稳定单调的任务收益。
6. 较少探索可以接近完整回放成绩，且常伴随更高缺失率、更多回退及种子波动。没有足够证据证明学到了等价的选择能力。
7. 任务描述和初始观察足以生成可复现的预测，但不足以区分所有实际收益相反的情境。[真实失败调查](EXPEL_3_FAILURE_INVESTIGATION.md)列出同文本、同内容、同位置、同同伴却收益相反的回执。
8. 下一步值得优先验证的是有限反馈下可校准的“是否使用经验”决策。可以预先固定保守回退、比较相同召回率的随机对照，在此前未参与研究的游戏上做一次真实首次执行。若要研究实时观察，需另行收集决策时刻可见状态与匹配对照。本轮没有启动这些实验。

**通用性自检。** 把环境替换为其他 Agent 任务，核心只需可见情境的相似度、候选内容、使用位置、同伴内容和历史配对反馈。它不读取 ALFWorld 的动作或物品知识。候选枚举、两示例接口和已有回执属于此实验的适配条件。其他环境能否取得同样收益尚待实测。""")
    raw(OUT/"EXPEL_3_REPORT.md",("\n\n".join(text)+"\n").encode())


if __name__=="__main__":
    report()
