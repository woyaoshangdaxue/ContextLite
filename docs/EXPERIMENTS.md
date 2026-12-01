# Experimental evidence

Historical experiments executed on 2026-11-30. No paid calls were made during publication preparation. Online model alias is withheld because its public status cannot be confirmed; the provider did not expose independently verifiable model weights. Same alias, provider defaults for temperature/seed, output limit 800; one run per configuration. Exact online replication is consequently limited. cl100k_base estimates include a fixed four-token adjustment; reported Credits remain separate.

Public data selection: static corpus and CSV tables in experiments/v3/data; per-run online rows and summary in experiments/v3_online; additional offline coverage tables in experiments/coverage_v3. Full traces, HTTP events and databases are excluded. Historical report references to excluded artifacts describe the original experiment, not files shipped here.

## 实验 A：静态压缩

Token 降低率 = 1−总编码 Token/总原始 Token，采用内容加权而非逐样本压缩率均值。压缩耗时每样本运行三次取中位数，下表再对样本取中位数；短输入计时受计时器和系统负载影响，不宜横向推广硬件性能。

|方法|原始→编码 Tokens|降低率|语义恢复|自包含字节恢复|原始→编码字节|字节降低率|压缩中位 ms|编码+解码中位 ms|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|original|28696→28696|0.00%|83/83|83/83|68584→68584|0.00%|0.0004|0.0008|
|json_compact|28696→25852|9.91%|83/83|6/83|68584→65674|4.24%|0.0557|0.0562|
|fixed_truncate|28696→18319|36.16%|23/83|23/83|68584→43324|36.83%|0.1963|0.1966|
|structure|28696→22517|21.53%|83/83|6/83|68584→51562|24.82%|0.7064|0.8191|

固定截断上限为 256 个 tokenizer Token，解码边界可能产生 Unicode 替代字符，故明确作为有损基线。JSON 紧凑只作用于 JSON，其余类型原样。结构方法只选择 Token 不扩大的候选。语义保真允许 JSON 空白/数值写法或 CSV 行尾变化，自包含字节恢复不应被写成 100%。所有方法的归档原文实际恢复均通过，但这不使截断视图变为无损编码。

|内容类型|样本数|原始→结构编码 Tokens|降低率|实际选择的 Codec|
|---|---:|---:|---:|---|
|json|77|28191→22022|21.88%|{"json_compact": 47, "json_columns": 30}|
|text|1|70→70|0.00%|{"identity": 1}|
|log|3|286→276|3.50%|{"identity": 1, "log_templates": 2}|
|csv|1|128→128|0.00%|{"identity": 1}|
|code|1|21→21|0.00%|{"identity": 1}|

编码器还支持 CSV 列字典、精确重复行和日志模板；本数据没有激活的编码只由单元测试验证，不能宣称其对本轮总体收益有贡献。没有专门按 Benchmark 字段或答案写规则。

## 实验 B：固定轨迹回放

使用原 Full Trace 每个真实调用前的 view，断言其为 Raw History 前缀；不把最终 assistant 写入结果提前送入较早上下文。工具调用和工具返回保持原顺序、配对和内容。原旧 Trace 的 view 漏记后来附加的可信完成消息，因此这里重建统一可见前缀，并向所有策略加入同一份当前工具 Schema；不声称重现原 HTTP 请求或原账单。

策略为 Full、Observation Masking（除最近两条观察外遮罩）、冻结源码 V2 的离线降级、V3。统一 window=16000、output=800、trigger=0.25；采用较低触发值以激活组件，并未调整答案。五步序列是固定长度，无法反映模型可能多走的步骤。

|策略|累计输入估算 Tokens|相对 Full 降低|峰值估算|关键观察可见检查|最后实际恢复|不可用摘要请求尝试|摘要请求输入估算（另列）|
|---|---:|---:|---:|---:|---:|---:|---:|
|full|63273|0.00%|8589|9/9|3/3|0|0|
|masking|30766|51.38%|3281|3/9|0/3|0|0|
|v2|41127|35.00%|8057|3/9|0/3|3|3694|
|v3|49396|21.93%|6433|9/9|3/3|0|0|

关键观察可见性在每次观察已经真实发生后，解析当前实际视图并解码，与原始证据比较；累计计数只取每条轨迹最后一行再汇总，避免重复累计。本检查衡量宿主解码器的数据可用性，不代表 LLM 已读懂压缩格式。

最终恢复请求只用公开 ONCE 路径，不用正确答案、selector 期望值或隐藏原始引用目录：Full 从实际视图提取；Masking 只查视图；V2 使用其公开 search（模型不可用）；V3 实际按路径从源库取回全文、校验哈希，注入 view 后重新计数。V3 恢复由实验控制器触发，正文和元数据开销已计入最终输入，但没有额外规划模型调用。这是受控恢复测试，不是自主 Recall 决策成功率。

V2 发生三次本来会调用摘要的请求；离线驱动返回明确不可用标记，触发原 V2 校验失败/低成本降级，未生成任何真实或伪造摘要，Embedding 被阻止。表中 V2 仅表示“冻结 V2 的 summary-unavailable fallback”，不是原在线 V2 的等效性能。摘要请求输入估算另列（不含未知真实输出），不能将其当成实际已支付 Token，也不能拿 V3 对该降级版本的差值宣称算法胜负。

没有生成新回答或产物，因而本实验没有端到端成功率、输出 Token、真实 Credits 降低率或真实延迟。原 Full 在第二轮的成功不能挪为 V3 的成功。

## 实验 C：仅在实际激活的轨迹消融

每个组件在三个基线轨迹中均满足激活条件：存在结构转换、硬保护动作、实际精确 ref 探针，或真正被卸载的来源。总计 15 个固定轨迹配置。累计输入统计固定五个前缀；恢复探针和随后两次 prepare 是独立诊断，不计作新的 Agent 步骤。

|禁用组件|可解释轨迹数|累计输入估算|关键原文仍在视图|精确 ref 实际恢复|恢复后再 prepare 两次仍在|结构/硬保留/卸载动作|
|---|---:|---:|---:|---:|---:|---:|
|none|3/3|48065|3/3|3/3|3/3|30/39/3|
|structure|3/3|63073|3/3|3/3|3/3|0/39/3|
|evidence_protection|3/3|47127|0/3|3/3|3/3|30/0/6|
|exact_index|3/3|48065|3/3|0/3|0/3|30/39/3|
|recall_protection|3/3|48065|3/3|3/3|0/3|30/39/3|

结构组件关闭后固定轨迹输入增加，支持编码本身有收益。去掉证据保护减少少量输入，同时三个不可重复原文离开视图，展示了保留成本和失真之间的取舍。去掉精确索引时随机 ref 只能经过关键词路径，三次均不能恢复；这是精确引用接口的必要性测试，不表示关键词检索对自然语言查询也必然失败。去掉召回保护，恢复的已卸载来源在后续两次 prepare 后消失；完整版本均保留。此处多次 prepare 未新增模型/工具动作，仅隔离保留机制。

组件存在交互：精确恢复失败时召回保护没有输入；不能把各差值简单相加作为总体因果收益。关键源仍可见不代表同一 ref 在无索引配置下也能被工具按 ID 取回。

### 固定轨迹 V3 激活明细

|轨迹|结构转换|哈希别名去重|硬保护动作|观察卸载|实际路径恢复探针通过|
|---|---:|---:|---:|---:|---:|
|task_0_full|10|0|14|1|1|
|task_1_full|10|0|14|1|1|
|task_2_full|10|0|14|1|1|

动作数是每轮决策事件数，硬保护可重复出现在不同轮次，不等于独立证据数或独立贡献。完整表见 component_activation.csv；消融原始表见 ablation.csv。

## 实际修复、失败与剩余限制

- 新增 compression.py、hierarchy.py；Store 源级索引与真实词法片段恢复；Recall 精确分页；Runtime 接收查询事件及实际召回证据；默认 V3 和禁用真实摘要。V2 源码模块保留，历史实验版本以原快照为准。
- 开发中测试暴露日志局部变量与 CSV 列函数同名的问题，已修复；又补充空对象数组行数、高精度数值、多行 CSV、片段偏移/哈希、同源多片段共存及新来源版本缓存失效回归。早期中间运行留在 runs/v3，不作为最终结果。
- 保真只保证代码解码和受控 Recall。真实 LLM 是否理解列式格式、何时主动恢复、是否因多走一步增加费用，尚未验证。强保护也可能增长到硬超限；错误/缺失 reacquirable 或查询事件会影响分层，英语 ONCE 适配不覆盖任意语言任务。
- 当前 BM25 为小规模扫描；归档/元数据增加存储与输入开销。Exact ref/path 优先但不会自动判断多版本中哪一个适用；需保留调用来源并由任务解释。语义索引默认关闭，未评估其效果。
- 三条相近任务轨迹与内容相关的 83 份样本规模有限，未给出泛化或显著性结论；不应据此改写简历为已实现真实成本降低。


## Historical online observations

|表示|正确/样本|本地累计输入|本地累计输出|供应商有效 usage 请求/全部|已报告 Credits|API 次数|延迟合计秒|
|---|---:|---:|---:|---:|---:|---:|---:|
|original|4/4|1479|207|0/4|2.932613|4|23.24|
|compact|4/4|1378|207|0/4|2.591785|4|18.70|
|v3|4/4|1258|207|0/4|3.249311|4|21.35|

|样本|表示|实际 Codec|答案正确|本地输入|已报告 Credits|错误|
|---|---|---|---|---:|---:|---|
|mapping|original|original|True|418|1.025853||
|mapping|compact|compact|True|399|0.860616||
|mapping|v3|json_compact|True|399|0.736575||
|nested_json|compact|compact|True|509|0.822087||
|nested_json|v3|json_columns|True|393|1.410117||
|nested_json|original|original|True|591|0.894791||
|log|v3|log_templates|True|200|0.794445||
|log|original|original|True|204|0.440747||
|log|compact|compact|True|204|0.407506||
|csv|original|original|True|266|0.571223||
|csv|compact|compact|True|266|0.501577||
|csv|v3|identity|True|266|0.308174||

|样本|V3 相对原始输入估算降低|V3 相对原始 Credits 变化（正为增加）|
|---|---:|---:|
|mapping|4.55%|-28.20%|
|nested_json|33.50%|+57.59%|
|log|1.96%|+80.25%|
|csv|0.00%|-46.05%|

同样答对时，输入缩短也不保证 Credits 降低。单样本每条件仅一次请求，上表的费用差异不能完全归因为编码；它能检出与“压缩必然省费”不一致的实例，后续需要独立预注册重复验证。
相同请求内容对照：mapping 的 compact, v3 使用完全相同的数据表示、问题与公共 system，已报告 Credits 分别为 `{"compact": 0.8606161519999999, "v3": 0.7365752239999999}`。差异提示推理/采样/网关计费存在未观测因素，不能把全部 Credits 差异都归因于输入压缩。
相同请求内容对照：log 的 original, compact 使用完全相同的数据表示、问题与公共 system，已报告 Credits 分别为 `{"original": 0.4407470319999999, "compact": 0.4075059119999999}`。差异提示推理/采样/网关计费存在未观测因素，不能把全部 Credits 差异都归因于输入压缩。
相同请求内容对照：csv 的 original, compact, v3 使用完全相同的数据表示、问题与公共 system，已报告 Credits 分别为 `{"original": 0.5712228719999999, "compact": 0.501576504, "v3": 0.308173624}`。差异提示推理/采样/网关计费存在未观测因素，不能把全部 Credits 差异都归因于输入压缩。

12/12 通过只支持这些小样本上的表示可读性，不是普遍理解保证。程序无损解码与模型自行理解已分别检查；嵌套 JSON 的列式编码仍可能增加推理消耗，需结合单样本 Credits 观察，不能只看输入长度。

## 三策略端到端对照

三个任务及正确答案生成器保持第二轮不变；正确答案从不进入 Agent 工作区、压缩决策或任务完成状态。SelectorContract 仅检查公开 selector 的键与真实写入，产物数值另由离线 verifier 判断，因此“正常结束”与“产物正确”分别报告。每个任务三种策略轮换执行顺序，所有策略共用 Runtime、模型、工具 Schema、执行预算和 JSON 文本工具协议；不开额外原生 tools 探测。Full 保留全部，Compact 只压紧工具 JSON 及 Read 内层 JSON，V3 使用原有结构编码/硬保护/归档。Compact 不使用列式编码、裁剪、归档或额外模型。

|任务|策略|产物正确|正常结束|状态|本地输入/输出|峰值视图/实际请求估算|Credits|API/工具次数|Recall 成功/次数|重复 Recall|延迟秒|
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
|0|full|True|True|completed|22125/468|8856/8747|14.988732|5/14|0/0|0|31.67|
|0|compact|True|True|completed|21454/422|8436/8327|10.893755|5/14|0/0|0|31.29|
|0|v3|True|True|completed|17210/516|6366/6258|8.858634|5/14|0/0|0|30.04|
|1|compact|True|True|completed|21322/423|8456/8347|12.176009|5/14|0/0|0|28.34|
|1|v3|True|True|completed|17290/519|6396/6288|9.797340|5/14|0/0|0|31.46|
|1|full|True|True|completed|22659/543|9012/8880|12.935329|5/15|0/1|0|35.32|
|2|v3|True|True|completed|17003/420|6253/6145|11.477368|5/14|0/0|0|34.60|
|2|full|True|True|completed|22429/516|9000/8891|11.719948|5/14|0/0|0|29.35|
|2|compact|True|True|completed|19981/451|8570/8456|10.087587|4/14|0/0|0|25.15|

|策略|正确且正常/运行数|正常结束数|全部运行 Credits|每正确完成任务摊销 Credits|累计本地输入/输出|供应商有效 usage 调用|API/工具总次数|Recall 成功/次数|状态污染标记|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|full|3/3|3|39.644009|13.214670|67213/1527|0/15|15/43|0/1|0|
|compact|3/3|3|33.157351|11.052450|62757/1296|0/14|14/42|0/0|0|
|v3|3/3|3|30.133342|10.044447|51503/1455|0/15|15/42|0/0|0|

摊销成本 = 该策略全部运行的已报告 Credits / 正确且正常完成任务数，包含失败成本；零成功时不可计算。若存在缺报费用，它仍只是已报告费用下界。Recall 成功表示真实工具返回非空正文，不等价于内容与当前问题语义相关；Store 精确恢复会校验原文哈希。重复 Recall 按相同工具参数计数，完整来源和片段见 trace_extended.json。

|策略|正确正常且 Credits 完整的配对数|Full Credits|策略 Credits|成功配对 Credits 降低率|
|---|---:|---:|---:|---:|
|compact|3|39.644009|33.157351|16.36%|
|v3|3|39.644009|30.133342|23.99%|

成功配对比例仅作补充，不能替代全部运行费用和失败比例。没有配对时不定义节省率。

### 组件、召回与状态核对

|任务|策略|组件实际动作计数|Recall 次数|重复请求|状态污染|
|---|---|---|---:|---:|---|
|0|full|{}|0|0|False|
|0|compact|{"compact_serialization": 28}|0|0|False|
|0|v3|{"structure": 10, "hard_keep": 13, "offload_view": 1}|0|0|False|
|1|compact|{"compact_serialization": 28}|0|0|False|
|1|v3|{"structure": 10, "hard_keep": 13, "offload_view": 1}|0|0|False|
|1|full|{}|1|0|False|
|2|v3|{"structure": 10, "hard_keep": 13, "offload_view": 1}|0|0|False|
|2|full|{}|0|0|False|
|2|compact|{"compact_serialization": 27}|0|0|False|

动作计数是决策事件，不是独立证据数或组件收益；硬保护可跨轮重复记录。状态污染标记仅检查 completed 是否有真实成功写入和完成契约，不证明推理结论正确。未调用 Recall 的任务不能用于声称在线召回有效；未出现卸载的样本也不能证明卸载策略贡献。

实际被卸载的来源为：`[{"task": 0, "ref": "4e0a9208e0856546415df4fe", "source": "tool:glob", "call_id": "call_23_0", "characters": 280}, {"task": 1, "ref": "4cb9e480061d42d4f9c84ee8", "source": "tool:glob", "call_id": "call_33_0", "characters": 280}, {"task": 2, "ref": "9def7482acc9f63cb39caa4c", "source": "tool:glob", "call_id": "call_43_0", "characters": 280}]`。若只有 tool:glob，说明离开视图的是旧目录列表，关键源正文没有被卸载；不能据此宣称验证了历史关键证据卸载后的自主恢复。最近两组按原子工具调用组保留，模型一次读取多个文件会使整组仍在活动上下文；这三个任务每配置约四至五轮，尚未构成长压力或多次召回验证。

## 典型成功与失败

- task_0/v3：产物正确=True，状态=completed；工具错误 0 次，Recall 0 次，重复 0。工具错误详情：`[]`。对应原始目录 agent/task_0_v3，保留实际产物、请求与响应，没有重跑替换。
- task_1/v3：产物正确=True，状态=completed；工具错误 0 次，Recall 0 次，重复 0。工具错误详情：`[]`。对应原始目录 agent/task_1_v3，保留实际产物、请求与响应，没有重跑替换。
- task_1/full：产物正确=True，状态=completed；工具错误 0 次，Recall 1 次，重复 0。工具错误详情：`[]`。对应原始目录 agent/task_1_full，保留实际产物、请求与响应，没有重跑替换。
  失败召回（工具正常返回空结果也计作恢复失败）：`[{"name": "recall", "arguments": {"path": "seed.json", "offset": 0, "limit": 2000}, "result": [], "ok": true, "skipped": false, "step": 1}]`。Full 没有归档该来源时 path Recall 可能为空，但原始观察仍在上下文；本例最终产物正确，不把空召回计为成功。
- task_2/v3：产物正确=True，状态=completed；工具错误 0 次，Recall 0 次，重复 0。工具错误详情：`[]`。对应原始目录 agent/task_2_v3，保留实际产物、请求与响应，没有重跑替换。
本批没有产物错误或未正常结束案例，不补造失败。表示理解中“输入缩短但 Credits 增加”的样本仍作为成本反例保留。
- task_2 的 V3 花费 11.477368，高于 Compact 的 10.087587（增加 13.78%）；V3/Compact 各有 5/4 次 API 调用。保留这项负向费用比较，不用总体均值掩盖它。

## 离线收益与真实运行差异

离线 21.53% 是同一批正文的静态编码比；21.93% 是固定 Full 动作前缀下、控制器恢复且无新增规划轮次的累计输入估算。在线则同时受到模型如何理解编码、调用工具顺序、输出长度、错误/重试、恢复引入的正文与元数据、协议和可信状态开销影响；因此只能按实际轨迹比较。供应商 Credits 可能反映未公开的推理或缓存计费，不能用 cl100k 输入比例等价换算。

本轮供应商有效 usage 请求覆盖 0/56；有效部分输入 未报告/不可计算、输出 未报告/不可计算。原始零值/缺失完整保留在 api_events.json 和 call_usage.csv。有效覆盖不足时，表格只能给本地估算与已报告 Credits，不能声称获得完整供应商真实 Token 消耗。理解实验开销计入本轮全局总消耗，但与 9 次 Agent 对照成本分别列示，不摊入某一种策略以扭曲比较。
本批端到端 V3 相对 Full 的累计输入本地估算降低 23.37%，已报告 Credits 降低 23.99%；三对均正确正常，故全部成本与成功配对成本覆盖同一批任务。
V3 相对 Compact 的合计已报告 Credits 降低 9.12%；逐任务并非全部优于 Compact，不能仅用 Full 基线证明复杂机制都值得保留。

