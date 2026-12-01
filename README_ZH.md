# ContextLite: Context Compression and Inference Cost Optimization for Long-Horizon Agents

[English](README.md) · [实验报告](docs/EXPERIMENTS.md) · [架构](docs/ARCHITECTURE.md)

面向长程工具型 Agent 的上下文压缩研究原型，研究完整任务累计输入与成本，同时保护完成任务所需的关键证据。提示缩短不必然节费，召回、重试和额外规划都需要计入成本。

## 三项技术贡献

1. **Structure-aware Deterministic Compression**：对 JSON、CSV、日志进行确定性结构编码，只选择本地 Token 估算不扩大的候选，V3 默认无需摘要模型。
2. **Evidence-aware Hierarchical Context Management**：按证据生命周期区分保护、活动与归档层，保留不可重复观察及工具调用配对。
3. **Reversible Compression and Exact Recall**：归档原文，通过 ref/path 精确恢复片段与来源，并保护召回内容。语义恢复与原文字节恢复分别验证。

算法流程：归档原文 → 证据分层 → 结构编码 → 非扩张选择 → 保护与卸载 → 精确召回 → 召回保留。系统 Mermaid 图见英文首页。

## 安装、测试及演示

Python 3.11+，创建并激活虚拟环境后：

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
python -m contextlite.cli run --task "List files."
python scripts/public_results.py
python scripts/public_static.py
python scripts/coverage_offline.py --output runs/coverage-reproduction
```

直接打开 [demo/index.html](demo/index.html) 查看交互演示，无需 API 或网络。输出目录必须不存在。上述命令不调用付费模型。

可选真实 API：复制 `.env.example` 为 `.env`，设置 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL`；可选 Embedding 采用 `EMBEDDING_*`。程序只读取项目根目录配置文件。不要提交真实凭据。

## 实验结论

|范围|基线|V3|边界|
|---|---:|---:|---|
|静态压缩|28,696|22,517|本地 Token 估算降低 21.53%，83/83 语义恢复|
|固定轨迹|63,273|49,396|累计输入估算降低 21.93%，受控恢复 3/3|
|在线 Full|39.644009 Credits|30.133342 Credits|三条任务各一次，降低 23.99%|
|在线 Compact|33.157351 Credits|30.133342 Credits|合计降低 9.12%，任务 2 反而增加 13.78%|

在线均为 3/3 正确正常完成，供应商 usage 为零或缺失，不能把本地估算写成真实计费 Token。详见 [实验规模、消融及负例](docs/EXPERIMENTS.md)。保留静态输入、逐样本与逐运行统计；完整 HTTP、Trace 和数据库因隐私风险排除。

## 目录、适用范围和许可

`contextlite/` 核心运行时；`tests/` 离线测试；`benchmarks/` 合成任务；`experiments/` 筛选实验数据；`scripts/` 复现；`demo/` 演示；`docs/` 技术文档。

适合小规模、结构化工具输出和明确来源的研究任务。数据以 JSON 为主，在线只有三条相近任务，不代表稳定节费或泛化。在线 V3 未主动召回；离线恢复是宿主控制验证。保护证据可能超过硬窗口，归档和恢复也有开销。

采用 [MIT](LICENSE)，参见 [许可审查](docs/LICENSE_REVIEW.md)。参考文献及第三方来源见 [RELATED_WORK](docs/RELATED_WORK.md) 和英文首页。

![Offline demonstration](demo/screenshot.png)
