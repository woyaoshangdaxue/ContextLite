# Offline validation

2026-12-01: runtime module root explicitly verified as this release using PYTHONPATH; the existing Python 3.11 environment supplied dependencies only.

- pytest: 98 passed in 16.02 seconds. Autouse fixture forbids real model clients and credential loading. Local MCP subprocess transport included.
- Static corpus: 83 samples, 28,696 → 22,517 estimated tokens; 83/83 semantic round trips.
- Coverage: 36/36 programmatic artifact checks across 12 tasks × three strategies; zero model calls. This is not LLM accuracy.
- Historical Credits recalculation: Full 39.644008536, Compact 33.1573506, V3 30.13334192.
- Headless Chromium screenshot generated and visually inspected.
- All 20 runtime source hashes match originals byte-for-byte. Packaging drivers were adjusted to avoid dependencies on excluded raw traces. No original files edited.

Commands appear in README. GitHub-hosted CI is configured but has not yet run. No paid model or embedding API calls were made.
