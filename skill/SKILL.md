---
name: automem
description: Bounded long-horizon memory for Hermes agents (Stanford AutoMem).
version: 0.1.0
author: Peter (lesterppo)
tags: [hermes, plugin, memory, long-horizon, token-efficiency]
platforms: [linux, macos, wsl]
---

# AutoMem Skill

Give a Hermes agent **bounded, long-horizon memory** so it stops re-pasting
raw history into every turn. Ported from the Stanford AutoMem idea: a model
self-manages an explicit memory file-system (Log/Plan phases + an Outer-Loop
that restructures to stay compact) and beats much larger models on long tasks
because its working context stays small.

This skill wraps the `automem` Hermes plugin (`~/.hermes/plugins/automem/`).
The plugin exposes a 5-tool `automem` toolset plus `/mem` slash command and
auto-survives restarts via a one-line session brief.

## When to Use

- A task spans many tool calls / turns and the agent risks losing earlier
  findings or bloating the context window with re-quoted history.
- Long investigations (codebase archaeology, multi-doc research, multi-step
  builds) where durable facts should persist across the session and across
  restarts.
- When you want the agent to offload state to disk instead of holding everything
  in chat.

## Prerequisites

- Hermes Agent with the plugin system available (any recent checkout).
- The `automem` plugin installed at `~/.hermes/plugins/automem/` and enabled:
  `hermes plugins enable automem`. (Install steps for a fresh machine are in
  `references/setup.md`.)
- No API keys required — memory is a local JSON file per session.

## How to Run

Enable once, then let the agent call the tools naturally:

```bash
hermes plugins enable automem
```

Inside a session the agent gets these tools (toolset `automem`):

| Tool | Purpose |
|------|---------|
| `automem_store` | WRITE/APPEND a fact into a namespace (upsert keeps memory compact). Supports a `dsl` of multiple ops. |
| `automem_recall` | READ a key, or SEARCH a namespace by substring. Call before acting. |
| `automem_context` | Return the compacted serialized state + char size. Inject into reasoning instead of pasting history. |
| `automem_compact` | Outer-Loop: detect redundant keys, restructure to stay bounded. Reports size before/after. |
| `automem_reset` | Clear the session's memory. |

Ergonomic inspection — type `/mem` in the CLI/TUI/gateway:

- `/mem` — dashboard (size, fact/notes/plan counts, top facts)
- `/mem brief` — the previous session's one-line brief
- `/mem recall <ns> <key>` — recall a key
- `/mem search <query>` — substring search
- `/mem compact` — run the Outer-Loop compact
- `/mem reset` — clear memory

## Quick Reference — the AutoMem loop

```
1. (Log)   After each observation: automem_store  (upsert key facts)
2. (Plan)  Before acting:          automem_context / automem_recall
3. (Act)   Execute the real action with curated state in context
4. (Loop)  Periodically:           automem_compact to keep it bounded
```

Hint: on the **first turn only** of each new session the plugin injects a
one-line `[AutoMem active]` hint + the last session's brief into the user
message (not the system prompt — prompt caching is preserved). The
`on_session_end` hook writes a one-line brief so memory survives restarts.

## Procedure

1. `hermes plugins enable automem` (or add `automem` under
   `plugins.enabled` in `~/.hermes/config.yaml`).
2. Start/restart the session. Confirm the `automem` toolset is available.
3. Instruct the agent: "Accumulate your findings in AutoMem memory as you go;
   before writing the final answer, call `automem_context` and synthesize from
   the curated state."
4. Watch `/mem` to inspect what it has stored. Use `/mem compact` if memory
   grows large; `/mem reset` to start clean.

## Pitfalls

- **Don't disable prompt caching** — the hint injection uses the `pre_llm_call`
  hook (user-message context), never the system prompt. Leave caching on.
- **Memory is per-session** by default (`$HERMES_HOME/automem/<session>.json`).
  Cross-session continuity comes only from the one-line brief, not the full
  state. For shared long-term memory, externalize the brief or use a fixed
  session id.
- **`automem_store` upserts** — re-storing a key overwrites it. If you need a
  growing list, use `op: "append"` or the `dsl` form with multiple `WRITE`s.
- **Profile-aware** — each Hermes profile has its own `automem/` dir; memory
  does not leak across profiles.

## Verification

The plugin passes a real E2E check: `discover_plugins` → dispatch every tool →
assert JSON + disk persistence, plus a 3-axis eval (usefulness / reliability /
token-efficiency) showing **~45% real prompt-token saving** vs no-memory on a
complex multi-step task, 100% vs 92% fact coverage, 13/13 reliability checks.

## References

- `references/setup.md` — fresh-machine install + the AI-agent setup recipe for
  a public fork (privacy-safe, no secrets).
- `~/.hermes/plugins/automem/README.md` — full plugin docs + paper mapping.
- `~/.hermes/scripts/automem/` — standalone framework (engine + benchmark) for
  experimenting with the memory specialist / outer-loop offline.
