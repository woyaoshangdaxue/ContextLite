# ContextLite: Context Compression and Inference Cost Optimization for Long-Horizon Agents

[中文](README_ZH.md) · [Experiments](docs/EXPERIMENTS.md) · [Architecture](docs/ARCHITECTURE.md)

ContextLite is a Python research prototype for long-horizon tool-using agents. It studies how to reduce cumulative inference input while retaining evidence needed to finish a task. Shorter prompts alone do not guarantee lower task cost: additional planning, recall and retries can erase the savings.

## Technical contributions

- **Structure-aware Deterministic Compression**: reversible structured representations for JSON, CSV and logs; select a codec only when the local token estimate does not grow. No summarization model is required by V3.
- **Evidence-aware Hierarchical Context Management**: distinguish protected evidence, active observations and archived sources; preserve tool call/response ordering and non-repeatable evidence.
- **Reversible Compression and Exact Recall**: retain original sources in SQLite, index references and paths, recover exact fragments with provenance, and protect recalled evidence in later context preparation.

```mermaid
flowchart LR
    Task --> Runtime[Agent Runtime]
    Runtime --> Engine[V3 Context Engine]
    Engine --> Codec[Deterministic codecs]
    Engine --> Layers[Evidence hierarchy]
    Layers --> View[Active model context]
    Layers --> Store[(Original source archive)]
    Store --> Recall[Exact ref / path recall]
    Recall --> View
    View --> Provider[Model provider or mock]
    Provider --> Runtime
    Runtime --> Tools[Workspace tools / MCP / Skills]
    Tools --> Runtime
```

Compression flow: archive original observations → classify evidence and query lifecycle → encode structure → choose a non-expanding representation → retain protected evidence and offload eligible sources → resolve explicit recall requests → protect restored fragments. Semantic round-trip equivalence and exact archived-byte recovery are distinct guarantees.

## Install and run offline

Python 3.11+:

```sh
python -m venv .venv
# Activate .venv using your platform's activation command.
python -m pip install -e ".[dev]"
python -m pytest -q
python -m contextlite.cli run --task "List files."
python scripts/public_results.py
python scripts/public_static.py
python scripts/coverage_offline.py --output runs/coverage-reproduction
```

The CLI defaults to mock mode. Tests forbid real model clients. Open [demo/index.html](demo/index.html) directly for the self-contained interactive demonstration; no server, credentials or network is required. The demo is a presentation of historical results, not a live model evaluation.

## Optional API configuration

Copy `.env.example` to `.env` and fill only values needed for your provider. `OPENAI_API_KEY`, `OPENAI_BASE_URL` and `OPENAI_MODEL` configure an OpenAI-compatible service; `EMBEDDING_*` configure optional embeddings. Configuration is read strictly from the project-root `.env`, not parent directories or inherited API environment variables. V3 disables LLM summaries by default. Credentials are unnecessary for every offline command above. Live usage incurs provider charges and is outside this release validation.

## Results and baselines

Historical measurements, not newly rerun paid experiments:

| Evaluation | Baseline | V3 | Interpretation |
|---|---:|---:|---|
| Static corpus, 83 correlated samples | 28,696 local tokens | 22,517 | 21.53% reduction; semantic round trip 83/83 |
| Fixed trajectories, 3 tasks | 63,273 local input tokens | 49,396 | 21.93% reduction; controlled recovery 3/3 |
| Online Full, 3 tasks | 67,213 local input; 39.644009 Credits | 51,503; 30.133342 | 23.37% less estimated input; 23.99% less reported Credits |
| Online Compact, same tasks | 62,757 local input; 33.157351 Credits | 51,503; 30.133342 | V3 Credits 9.12% lower in aggregate |

All three online configurations finished correctly on 3/3 tasks, with one run per configuration. Provider token usage was unusable (zero/missing); local cl100k_base estimates are **not provider-billed tokens**. Credits are separately reported provider units, not a currency conversion. V3 cost 13.78% more than Compact on task 2. Representation comprehension passed 12/12 cases, but some shorter representations cost more. See [full scope, ablations and failures](docs/EXPERIMENTS.md).

## Reproduction and layout

`public_results.py` recalculates aggregates from retained per-run CSVs; `public_static.py` recomputes deterministic compression on the original benchmark corpus without model calls. Coverage reproduction checks 12 programmatically solved task fixtures across JSON/CSV/log/history; it does not measure LLM task success. Original paid requests, full traces and databases are excluded, so the public release cannot reconstruct their complete HTTP history.

```text
contextlite/   Agent runtime, codecs, hierarchy, archive, provider, MCP
benchmarks/    Synthetic tasks and verifiers
tests/         Offline tests and minimal historical regression extracts
scripts/       Reproduction and historical online benchmark driver
experiments/   Selected corpus and original aggregate/per-run tables
demo/          Standalone interactive HTML
docs/          Design, evidence, security and provenance
```

## Scope and limitations

Best suited to small research workloads with structured tool outputs and explicit provenance. The 83 samples are dominated by JSON and are not independent tasks. Three related online tasks cannot establish generalization or statistical significance. Online V3 made no recall calls: recall success is established by host-controlled offline tests, not autonomous model decisions. Protected evidence can exceed a hard context limit; retrieval and SQLite metadata introduce overhead. Historical V2/legacy modules remain for comparisons, not as equivalent current baselines.

## License and references

MIT; see [LICENSE](LICENSE) and [provenance review](docs/LICENSE_REVIEW.md). ContextLite is independent of similarly named projects. Conceptual references include [Anthropic context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents), [OpenAI Codex](https://github.com/openai/codex), [LLMLingua](https://github.com/microsoft/LLMLingua), [LongLLMLingua](https://aclanthology.org/2024.acl-long.91/), and the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk). See [related work](docs/RELATED_WORK.md) for distinctions; these are not reproduced baseline claims.

![Offline demonstration](demo/screenshot.png)
