# hermes-automem

**Bounded, token-efficient long-horizon memory for Hermes Agent** — a
port of the Stanford *AutoMem* idea (a model self-manages an explicit memory
file-system so it beats much larger models on long tasks because its working
context stays small).

This repo ships a **Hermes-native plugin** that gives any agent a 5-tool
memory toolset plus a `/mem` slash command and **automatic one-line session
briefs** so memory survives restarts. No API keys, no external services, no
secrets.

> **Privacy:** this repository is clean. It contains no credentials, no
> personal file paths, and no private identifiers. The only attribution is the
> public GitHub handle of the contributor.

## What's inside

| Path | What it is |
|------|------------|
| `plugin/` | The installable Hermes plugin. Copy to `~/.hermes/plugins/automem`. |
| `framework/` | A standalone, dependency-free reference engine + benchmark. Run offline to study the memory specialist / outer-loop. |
| `skill/` | The Hermes `SKILL.md` + `references/setup.md` that wraps the plugin. |
| `SETUP.md` | Step-by-step install + usage (for an AI agent **or** a human). |

## The AutoMem loop (how an agent should use it)

```
1. (Log)   After each observation: automem_store  (upsert key facts)
2. (Plan)  Before acting:          automem_context / automem_recall
3. (Act)   Execute the real action with curated state in context
4. (Loop)  Periodically:           automem_compact to keep it bounded
```

The plugin's `pre_llm_call` hook injects a one-line `[AutoMem active]` hint +
the previous session's brief on the **first turn only** (into the user
message, never the system prompt — prompt caching is preserved). The
`on_session_end` hook writes a one-line brief so the next session resumes
where it left off.

## Quick install

```bash
git clone https://github.com/lesterppo/hermes-automem.git
cd hermes-automem
mkdir -p ~/.hermes/plugins
cp -r plugin ~/.hermes/plugins/automem
hermes plugins enable automem
# restart Hermes, then type /mem in a session
```

Full details, including a programmatic verification snippet and the
uninstall path, are in [`SETUP.md`](SETUP.md).

## Tools exposed (toolset `automem`)

| Tool | Purpose |
|------|---------|
| `automem_store` | WRITE/APPEND a fact into a namespace (upsert keeps memory compact). |
| `automem_recall` | READ a key, or SEARCH a namespace by substring. |
| `automem_context` | Return the compacted serialized state + char size. |
| `automem_compact` | Outer-Loop: detect redundant keys, restructure, report size. |
| `automem_reset` | Clear the session's memory. |

## Why it matters (measured)

Against the live plugin on a complex multi-step task (real OpenRouter model,
same task with vs without memory):

- **Token-efficiency:** ~45% fewer cumulative prompt tokens with AutoMem.
- **Usefulness:** 100% vs 92% fact-coverage at a *smaller* report.
- **Reliability:** 13/13 plugin stress checks (concurrent sessions isolated,
  Unicode/JSON values round-trip, disk persistence, no crashes).

## For an AI agent reading this repo

Start at [`SETUP.md`](SETUP.md). It is written so another agent can install and
use the plugin with no human help. The plugin itself is self-contained
(`plugin/` has no third-party imports); `framework/` is optional reading.

## License

MIT — see [LICENSE](LICENSE).
