# AutoMem Hermes plugin

Agent-native, token-efficient **long-horizon memory** for Hermes agents,
ported from the Stanford **AutoMem** idea (the subject of the YouTube video
*"32B 逼近 Claude Opus｜斯坦福 AutoMem：不堆参数"*).

Instead of letting raw history flood the context window, the agent gets an
explicit file-system action space and **actively curates a compact scratchpad**
(Log/Plan phases). A 32B model trained this way beats its 72B sibling on
long-horizon tasks — the same principle keeps an agent's memory bounded
across a long session here.

## Install / enable

The plugin lives at `~/.hermes/plugins/automem/` (user-installed,
profile-aware, no core-tree modification). Enable once:

```bash
hermes plugins enable automem
```

Restart the session (CLI / gateway / TUI). The `automem` toolset then appears
and the agent can call the tools below. No API keys required.

## Tools (toolset: `automem`)

| Tool | What it does |
|------|--------------|
| `automem_store` | WRITE/APPEND a key into a namespace (upsert keeps memory compact). Accepts a `dsl` of multiple ops: `WRITE map (4,9)=wall\nSEARCH map wall`. |
| `automem_recall` | READ a key, or SEARCH a namespace by substring. Call before acting so the agent reasons from curated state, not raw history. |
| `automem_context` | Return the compacted serialized memory state (Log/Plan scratchpad) + char size. Inject into reasoning instead of pasting history. |
| `automem_compact` | Outer-Loop (dual-loop) step: detect redundant keys, restructure to keep memory bounded. Reports size before/after. |
| `automem_reset` | Clear the session's memory. |

Namespaces default to `map`, `inv`, `notes`, `facts`, `plan` (any string works).

## `/mem` slash command (ergonomic inspection)

Type `/mem` in the CLI/TUI/gateway during a session for a compact dashboard.
Subcommands:

| Command | What it does |
|---------|--------------|
| `/mem` | Dashboard: size, fact/notes/plan counts, namespaces, top facts |
| `/mem brief` | Show the one-line brief from the previous session |
| `/mem recall <ns> <key>` | Recall a specific key (ns defaults to `facts`) |
| `/mem search <query>` | Substring search across memory |
| `/mem compact` | Run the Outer-Loop compact (detect redundant + restructure) |
| `/mem reset` | Clear the session's memory |

## Session-start hint + session-end brief

The plugin makes memory **survive restarts** automatically:

- **`on_session_start` + `pre_llm_call`** — on the *first turn only* of a new
  session, a one-line hint is injected into the user message (NOT the system
  prompt, so prompt caching is preserved). It names the AutoMem tools and, if a
  prior session left a brief, shows it. The hint fires exactly once per
  session, then stops.
- **`on_session_end`** — writes a deterministic one-line **brief** to
  `$HERMES_HOME/automem/<session_id>.brief.txt` and appends to the global
  `$HERMES_HOME/automem/memory_log.txt` (capped at 200 lines). The next
  session's hint surfaces that brief, so the agent picks up where it left off.

No model call is involved — the brief/hint is derived from the memory state
(fact count + top keys), so it is instant and free.



- Memory is **per-session**, stored at `$HERMES_HOME/automem/<session_id>.json`
  (profile-aware — each Hermes profile has its own memory).
- The `on_session_end` hook snapshots/compacts the file so disk stays bounded.
- In-process instances are hydrated from disk on first use, so memory survives
  across subagent/tool boundaries within a session.

## How an agent should use it (the AutoMem loop)

```
1. (Log)   After each observation: automem_store (upsert key facts)
2. (Plan)  Before acting:          automem_context / automem_recall
3. (Act)   Execute the real action with the curated state in context
4. (Loop)  Periodically:           automem_compact to keep it bounded
```

## Verification

A real end-to-end check (`discover_plugins` → dispatch every tool → assert
JSON + persistence) passes against the live checkout. See the plugin source
and the companion framework at `~/.hermes/scripts/automem/` for the full
engine + benchmark (AutoMem 3/3 in ~18 steps / ~300 chars vs passive 0/3 in
250 steps / ~21K chars).

## Mapping to the AutoMem paper

| Paper concept | This plugin |
|---------------|-------------|
| Memory as explicit file system | `MemoryFS` namespaced KV + upsert |
| Log / Plan phase split | `automem_store` (log) + `automem_recall`/`automem_context` (plan) |
| Frozen base + Memory Specialist | agent calls tools; core reasoning sees only compact state |
| Outer-Loop structural optimization | `automem_compact` (detect redundant + restructure) |
| LoRA capability training | out of scope — export/collect op logs externally if desired |
