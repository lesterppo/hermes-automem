# AutoMem — Setup & Usage (for an AI agent or human)

This guide is **privacy-safe**: it contains no secrets, no personal paths, and
no credentials. Follow it to install the AutoMem memory plugin into any Hermes
Agent install and use it.

## What you get

- A Hermes **plugin** (`automem`) that adds a 5-tool memory toolset the agent
  can call during a session.
- A `/mem` slash command for quick inspection.
- Automatic one-line session briefs so memory **survives restarts**.
- **No API keys.** Memory is a local JSON file per session.

## 1. Prerequisites

- A working Hermes Agent installation (CLI, gateway, or TUI).
- `git` and (optionally) the `gh` CLI for cloning.
- The plugin directory is **user-installed**, so you do NOT need to modify the
  Hermes core tree.

## 2. Install the plugin

Clone (or copy) this repo's `plugin/` directory into your Hermes plugins dir:

```bash
# from this repo root
mkdir -p ~/.hermes/plugins
cp -r plugin ~/.hermes/plugins/automem
```

Or, if you prefer a symlink during development:

```bash
ln -s "$(pwd)/plugin" ~/.hermes/plugins/automem
```

The plugin dir must contain:
- `plugin.yaml` (manifest; declares `hooks: [on_session_end]`)
- `__init__.py` (registers 5 tools + 3 hooks + the `/mem` command)
- `automem_engine.py` (the embedded memory engine — no external imports)

## 3. Enable it

```bash
hermes plugins enable automem
```

This adds `automem` to `plugins.enabled` in `~/.hermes/config.yaml`. If you
edit config by hand instead, add it under:

```yaml
plugins:
  enabled:
    - automem
```

Restart the Hermes session (CLI / gateway / TUI) so the plugin is discovered.

## 4. Verify it loaded

```bash
hermes plugins list
# expect: automem  (enabled)
```

Or, programmatically (no model needed):

```python
import hermes_cli.plugins as P
P.discover_plugins()
mgr = P.get_plugin_manager()
assert "automem" in mgr._plugins
assert "mem" in P.get_plugin_commands()   # /mem slash command
print("automem OK:", mgr._plugins["automem"].tools_registered)
```

## 5. Use it in a session

Once enabled, the agent has these tools (toolset `automem`):

| Tool | Purpose |
|------|---------|
| `automem_store` | WRITE/APPEND a fact into a namespace (upsert keeps memory compact). |
| `automem_recall` | READ a key, or SEARCH a namespace by substring. |
| `automem_context` | Return the compacted serialized state + char size. |
| `automem_compact` | Outer-Loop: detect redundant keys, restructure, report size. |
| `automem_reset` | Clear the session's memory. |

Type `/mem` in the REPL for a dashboard; subcommands: `brief`, `recall <ns>
<key>`, `search <q>`, `compact`, `reset`.

### Recommended prompt to the agent

> Accumulate your findings in AutoMem memory as you work. After each major
> discovery call `automem_store`; before writing the final answer call
> `automem_context` and synthesize from the curated state instead of pasting
> raw history.

## 6. How memory survives restarts

- On the **first turn only** of a new session, a one-line `[AutoMem active]`
  hint + the previous session's brief is injected into the user message
  (never the system prompt — prompt caching is preserved).
- On **session end**, the plugin writes a one-line brief to
  `~/.hermes/automem/<session>.brief.txt` and appends it to
  `~/.hermes/automem/memory_log.txt`.

## 7. Uninstall

```bash
hermes plugins disable automem
rm -rf ~/.hermes/plugins/automem
```

## Files reference

- `plugin/` — the installable Hermes plugin (copy to `~/.hermes/plugins/automem`).
- `framework/` — a standalone, dependency-free reference engine + benchmark you
  can run offline (`python3 framework/demo.py`) to study the memory specialist
  and outer-loop without Hermes.
- `SKILL.md` — the Hermes skill that wraps this plugin (drop into
  `~/.hermes/skills/devops/automem/`).
