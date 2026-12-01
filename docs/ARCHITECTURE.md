# 架构与模块职责

## 当前 V3 与评估边界

本阶段 contextlite 下 20 个模块哈希冻结。新增代码在 benchmarks/coverage_tasks.py、scripts/coverage_offline.py、scripts/coverage_report.py 和测试中；V3 压缩、Runtime、Provider、工具实现均未改动。

|层|代码|职责|
|---|---|---|
|执行|runtime.py、protocol.py|行动—观察循环、Schema 校验、有限恢复、真实工具状态|
|策略|engine.py、serialization.py、hierarchy.py|Full、完整 JSON 紧凑对照、V3 增量活动上下文|
|表示|compression.py|JSON 列式/字典、CSV、日志与重复行编码，保真标记与解码|
|证据|store.py|正文哈希去重、来源与字符片段索引、精确恢复和 BM25|
|台账|provider.py|实际请求/返回、raw usage、本地估算、已报告/未知 Credits|
|环境|benchmarks/coverage_tasks.py|共同归档服务、后置 query、一次性快照、公开完成契约|
|评估|coverage_offline.py|实际工具回放、活动视图恢复、工作区外参考验证，禁止 API|
|展示|demo/index.html|只读内嵌数据页，切换费用/估算、逐轮轨迹和新任务类型|

Raw History 只追加，V3 cursor 只接收新增消息；Active Context 独立编码和卸载。系统目标与约束保留，工具调用与所有返回配对。真实恢复正文注入上下文并保护，完成检查只看公开 Schema 和成功执行，产物数值另由 evaluator 核对。

新环境给所有策略提供同样的 archive_ref 和历史快照恢复能力，不为制造优势强行删除 Full/Compact 的活动历史。环境归档采用独立 observatio<local-path> 来源，V3 自身的按调用归档可共存；内容存储仍哈希去重。参考答案在工作区外，Registry 只能操作公开输入与 answer.json。

旧真实结果位于 experiments/v3_online；新四类 12 题、36 次检查是无模型的程序控制回放，实际新在线单元全部待确认。以下通用模块说明及原始架构图继续适用；旧摘要/Embedding 能力属于历史策略，V3 默认不额外调用它们。

```mermaid
flowchart LR
 CLI --> Agent
 Agent --> ContextEngine
 Agent --> Registry
 Registry --> Workspace
 Registry --> MCP
 ContextEngine --> Store
 ContextEngine --> Provider
 Store --> Provider
 Provider --> API
 Agent --> Trace
 Benchmark --> Agent
 Trace --> Web
```

`runtime.py` 自主实现循环：构建视图、发起 Function Calling、验证参数、逐个执行工具、返回观察，直到最终回答、预算耗尽或步数限制。采用 ReAct 的行动—观察循环，不要求模型泄露内部思维链。

`engine.py` 接收原始消息并返回深复制视图。系统指令、原始用户任务固定保留；调用与全部结果为原子组。运行时不依赖具体策略。`provider.py` 统一记录 agent、summary、embedding 调用；关闭 SDK 自动重试，失败请求也消耗调用额度。

`store.py` SQLite 保存原始工具结果、来源、分片和 Embedding 缓存。每次运行独立数据库，避免不同任务互相污染。当前使用 NumPy 精确扫描，不需要向量服务。

`tools.py` 本地文件操作限制在 Workspace 内，解析符号链接后再检查路径。禁止访问 .env、.git、.venv；Grep 使用字面匹配。此保护针对非对抗单机实验，不承诺阻止并发恶意文件替换的 TOCTOU 攻击。MCP 外部服务必须自行提供沙箱。

`mcp_client.py` 使用官方 SDK 连接显式配置的 stdio 服务并动态注册工具。异步上下文负责连接生命周期。Skills 由 glob 发现路径，再按需 load_skill 加载正文；未预装完整技能正文。

Trace 保存完整原始交互、每轮视图、工具观察、用量来源、压缩决策与延迟。Web 是本地只读查看器，CLI 执行任务；使用浏览器查看记录即可演示，无须独立前端构建环境。
