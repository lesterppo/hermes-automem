"""AutoMem Hermes plugin — agent-native, token-efficient long-horizon memory.

Registers an ``automem`` toolset the agent can call during long sessions to
actively manage a compact scratchpad (Log/Plan phases) instead of letting
raw history flood the context window. Memory persists per-session under
``$HERMES_HOME/automem/<session_id>.json`` (profile-aware).

Tools:
  automem_store    - WRITE/APPEND a key into a namespace (upsert, bounded)
  automem_recall   - READ a key or SEARCH a namespace
  automem_context  - return the compacted serialized state (inject into reasoning)
  automem_compact  - Outer-Loop: detect redundant keys, restructure, report size
  automem_reset    - clear the session's memory

Plus an ``on_session_end`` hook that compacts the session file to bound disk.

No API keys required. Gated by ``check_fn`` so the tools only appear when the
plugin is enabled (``plugins.enabled: [automem]``).
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from hermes_constants import get_hermes_home

from .automem_engine import MemoryFS, parse_dsl

# Per-session MemoryFS instances kept in-process for the live session.
_SESSIONS: Dict[str, MemoryFS] = {}
_SESSIONS_LOCK = threading.Lock()

# Toolset key for all AutoMem tools.
TOOLSET = "automem"


def _home_dir() -> Path:
    try:
        return Path(get_hermes_home()) / "automem"
    except Exception:
        return Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))) / "automem"


def _session_file(session_id: str) -> Path:
    safe = "".join(c for c in (session_id or "default") if c.isalnum() or c in "-_")
    return _home_dir() / f"{safe}.json"


def _get_fs(session_id: str) -> MemoryFS:
    key = session_id or "default"
    with _SESSIONS_LOCK:
        fs = _SESSIONS.get(key)
        if fs is None:
            fs = MemoryFS(["map", "inv", "notes", "facts", "plan"])
            # hydrate from disk if it exists
            f = _session_file(key)
            if f.exists():
                try:
                    fs.hydrate(f.read_text(encoding="utf-8"))
                except Exception:
                    pass
            _SESSIONS[key] = fs
    return fs


def _persist(session_id: str, fs: MemoryFS) -> None:
    try:
        _home_dir().mkdir(parents=True, exist_ok=True)
        _session_file(session_id or "default").write_text(fs.serialize(), encoding="utf-8")
    except Exception:
        pass


def _check_available() -> bool:
    # Always available once the plugin is enabled; memory is local.
    return True


# ── handlers (must return JSON strings) ─────────────────────────────────────
def _store(args: Dict[str, Any], **kwargs) -> str:
    session_id = kwargs.get("task_id") or kwargs.get("session_id") or "default"
    namespace = args.get("namespace", "facts")
    key = args.get("key")
    value = args.get("value", "")
    dsl = args.get("dsl")
    op = args.get("op", "upsert")
    fs = _get_fs(session_id)
    try:
        if dsl:
            ops = parse_dsl(dsl)
            reports = fs.apply_dsl(ops)
            _persist(session_id, fs)
            return json.dumps({"success": True, "applied": reports,
                               "mem_chars": fs.char_size()}, ensure_ascii=False)
        if not key:
            return json.dumps({"error": "provide 'key' or 'dsl'"})
        # value may be JSON
        try:
            val = json.loads(value) if isinstance(value, str) and value else value
        except Exception:
            val = value
        r = fs.write(namespace, key, val, op=("append" if op == "append" else "upsert"))
        _persist(session_id, fs)
        return json.dumps({"success": True, "result": r,
                           "mem_chars": fs.char_size()}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e)})


def _recall(args: Dict[str, Any], **kwargs) -> str:
    session_id = kwargs.get("task_id") or kwargs.get("session_id") or "default"
    namespace = args.get("namespace", "facts")
    key = args.get("key")
    query = args.get("query")
    fs = _get_fs(session_id)
    try:
        if query is not None:
            hits = fs.search(query, [namespace] if namespace else None)
            return json.dumps({"success": True, "hits": hits, "count": len(hits)},
                              ensure_ascii=False)
        val = fs.read(namespace, key)
        return json.dumps({"success": True, "value": val}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e)})


def _context(args: Dict[str, Any], **kwargs) -> str:
    session_id = kwargs.get("task_id") or kwargs.get("session_id") or "default"
    fs = _get_fs(session_id)
    return json.dumps({
        "success": True,
        "session": session_id,
        "mem_chars": fs.char_size(),
        "state": fs.serialize(),
        "namespaces": fs.namespaces(),
    }, ensure_ascii=False)


def _compact(args: Dict[str, Any], **kwargs) -> str:
    session_id = kwargs.get("task_id") or kwargs.get("session_id") or "default"
    fs = _get_fs(session_id)
    redundant = fs.find_redundant()
    before = fs.char_size()
    if redundant and args.get("apply", True):
        fs.restructure(fs.namespaces())
    _persist(session_id, fs)
    return json.dumps({
        "success": True,
        "redundant_keys": redundant,
        "applied_restructure": bool(redundant) and bool(args.get("apply", True)),
        "mem_chars_before": before,
        "mem_chars_after": fs.char_size(),
    }, ensure_ascii=False)


def _reset(args: Dict[str, Any], **kwargs) -> str:
    session_id = kwargs.get("task_id") or kwargs.get("session_id") or "default"
    fs = _get_fs(session_id)
    fs.reset()
    _persist(session_id, fs)
    return json.dumps({"success": True, "mem_chars": fs.char_size()})


# ── schemas (flat format per AGENTS.md) ─────────────────────────────────────
_STORE_SCHEMA = {
    "name": "automem_store",
    "description": (
        "AutoMem: write a fact/observation into long-horizon memory. Upsert keeps "
        "memory compact (overwrites keys) so context never floods. Use 'dsl' to emit "
        "multiple ops per call, e.g. 'WRITE map (4,9)=wall\\nSEARCH map wall'. "
        "Namespaces: map, inv, notes, facts, plan (or any string)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "namespace": {"type": "string", "description": "Memory namespace (default 'facts')"},
            "key": {"type": "string", "description": "Key to write (omit if using 'dsl')"},
            "value": {"type": "string", "description": "Value to store (JSON allowed)"},
            "op": {"type": "string", "enum": ["upsert", "append"], "description": "upsert=overwrite, append=list-extend"},
            "dsl": {"type": "string", "description": "Multi-line DSL of WRITE/READ/SEARCH/APPEND ops"},
        },
    },
}
_RECALL_SCHEMA = {
    "name": "automem_recall",
    "description": (
        "AutoMem: retrieve from long-horizon memory. READ a key, or SEARCH a namespace "
        "by substring. Use before acting so the agent reasons from curated state, not "
        "raw history."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "namespace": {"type": "string", "description": "Namespace to read/search (default 'facts')"},
            "key": {"type": "string", "description": "Key to read (omit for search)"},
            "query": {"type": "string", "description": "Substring query for SEARCH (omit for key read)"},
        },
    },
}
_CONTEXT_SCHEMA = {
    "name": "automem_context",
    "description": (
        "AutoMem: return the compacted serialized memory state (Log/Plan scratchpad). "
        "Inject this into reasoning instead of pasting raw history. Reports char size."
    ),
    "parameters": {"type": "object", "properties": {}},
}
_COMPACT_SCHEMA = {
    "name": "automem_compact" if False else "automem_compact",
    "description": (
        "AutoMem Outer-Loop: detect redundant (repeated) keys and restructure memory to "
        "keep it bounded. Reports memory size before/after. Set apply=false to preview only."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "apply": {"type": "boolean", "description": "Apply restructure (default true)"},
        },
    },
}
_RESET_SCHEMA = {
    "name": "automem_reset",
    "description": "AutoMem: clear the current session's long-horizon memory.",
    "parameters": {"type": "object", "properties": {}},
}


# ── session-start hint + session-end one-line brief ────────────────────────
# Sessions that have already received their first-turn hint (so we inject the
# hint exactly once, then stop — keeps the conversation clean).
_HINTED_SESSIONS: set = set()
_HINTED_LOCK = threading.Lock()


def _global_log_path() -> Path:
    return _home_dir() / "memory_log.txt"


def _brief_path(session_id: str) -> Path:
    safe = "".join(c for c in (session_id or "default") if c.isalnum() or c in "-_")
    return _home_dir() / f"{safe}.brief.txt"


def _make_brief(session_id: str) -> str:
    """Deterministic one-line summary of the session's memory (no model)."""
    fs = _SESSIONS.get(session_id or "default")
    if fs is None:
        return "(no memory this session)"
    facts = fs.read("facts") or {}
    n_facts = len(facts)
    keys = list(facts.keys())[:5]
    key_str = ", ".join(keys) if keys else "—"
    return f"[{session_id}] {n_facts} facts | top: {key_str}"


def _write_brief(session_id: str) -> None:
    try:
        _home_dir().mkdir(parents=True, exist_ok=True)
        brief = _make_brief(session_id)
        _brief_path(session_id).write_text(brief + "\n", encoding="utf-8")
        # append to global log (most-recent-last), cap to last 200 lines
        log = _global_log_path()
        lines = []
        if log.exists():
            lines = log.read_text(encoding="utf-8").splitlines()
        lines.append(brief)
        log.write_text("\n".join(lines[-200:]) + "\n", encoding="utf-8")
    except Exception:
        pass


def _read_last_brief() -> Optional[str]:
    try:
        log = _global_log_path()
        if log.exists():
            lines = [l for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
            if lines:
                return lines[-1]
    except Exception:
        pass
    return None


def _on_session_end(**kwargs) -> None:
    try:
        session_id = kwargs.get("session_id") or "default"
        fs = _SESSIONS.get(session_id or "default")
        if fs is not None:
            _persist(session_id, fs)
        _write_brief(session_id)
    except Exception:
        pass


def _on_session_start(**kwargs) -> None:
    # Observer hook: nothing to return. Record the active session id so the
    # /mem command can target it, and mark it "not yet hinted" so the first
    # pre_llm_call injects the hint once.
    session_id = kwargs.get("session_id") or "default"
    _CURRENT_SESSION_ID[0] = session_id
    with _HINTED_LOCK:
        _HINTED_SESSIONS.discard(session_id)


def _on_pre_llm_call(**kwargs) -> Optional[Dict[str, str]]:
    """Inject a one-time AutoMem hint into the first user message of a session.

    Returned context is appended to the user message (NOT the system prompt),
    so prompt caching is preserved. We only inject on the first turn per
    session, then stop.
    """
    session_id = kwargs.get("session_id") or "default"
    _CURRENT_SESSION_ID[0] = session_id
    with _HINTED_LOCK:
        if session_id in _HINTED_SESSIONS:
            return None
        _HINTED_SESSIONS.add(session_id)
    last = _read_last_brief()
    hint = (
        "[AutoMem active] This agent has long-horizon memory tools "
        "(automem_store / automem_recall / automem_context / automem_compact). "
        "Offload durable findings to memory instead of re-pasting history."
    )
    if last:
        hint += f"\n[Last session brief] {last}"
    return {"context": hint}


# ── /mem slash command ──────────────────────────────────────────────────────
def _mem_command_handler(raw_args: str) -> str:
    """Handler for the /mem slash command.

    Usage:
      /mem                 show a compact dashboard of the current session memory
      /mem brief           show the one-line brief from the last session
      /mem recall <ns> <key>   recall a specific key (ns defaults to 'facts')
      /mem search <query>  search memory
      /mem compact         run the Outer-Loop compact
      /mem reset           clear the session's memory
    """
    session_id = _current_session_id() or "default"
    parts = (raw_args or "").strip().split(None, 2)
    sub = (parts[0].lower() if parts else "")
    fs = _get_fs(session_id)

    if sub == "brief":
        last = _read_last_brief()
        return f"Last session brief:\n  {last or '(none)'}"
    if sub == "recall":
        ns = parts[1] if len(parts) > 1 else "facts"
        key = parts[2] if len(parts) > 2 else None
        if key is None:
            return "usage: /mem recall <namespace> <key>"
        val = fs.read(ns, key)
        return f"{ns}/{key} = {json.dumps(val, ensure_ascii=False)}"
    if sub == "search":
        q = parts[1] if len(parts) > 1 else ""
        hits = fs.search(q)
        if not hits:
            return f"no hits for '{q}'"
        lines = [f"  {h['ns']}/{h['key']}: {json.dumps(h['value'], ensure_ascii=False)[:80]}" for h in hits[:15]]
        return f"search '{q}' -> {len(hits)} hits:\n" + "\n".join(lines)
    if sub == "compact":
        d = json.loads(_compact({}, session_id=session_id))
        return (f"compact: redundant={d.get('redundant_keys')} "
                f"applied={d.get('applied_restructure')} "
                f"size {d.get('mem_chars_before')}->{d.get('mem_chars_after')} chars")
    if sub == "reset":
        d = json.loads(_reset({}, session_id=session_id))
        return f"memory reset. mem_chars={d.get('mem_chars')}"
    # default dashboard
    facts = fs.read("facts") or {}
    notes = fs.read("notes") or {}
    plan = fs.read("plan") or {}
    lines = [
        f"🧠 AutoMem — session '{session_id}'",
        f"  size: {fs.char_size()} chars | facts: {len(facts)} | notes: {len(notes)} | plan: {len(plan)}",
        f"  namespaces: {fs.namespaces()}",
    ]
    if facts:
        top = list(facts.items())[:8]
        lines.append("  facts:")
        for k, v in top:
            lines.append(f"    - {k}: {json.dumps(v, ensure_ascii=False)[:90]}")
    lines.append("  commands: /mem brief | /mem recall <ns> <key> | /mem search <q> | /mem compact | /mem reset")
    return "\n".join(lines)


# Session id for the /mem command (CLI REPL sets it on the agent; fall back to default)
_CURRENT_SESSION_ID: List[str] = [""]


def _current_session_id() -> str:
    return _CURRENT_SESSION_ID[0] or "default"


def register(ctx) -> None:
    """Register AutoMem tools, hooks, and the /mem slash command."""
    ctx.register_tool(name="automem_store", toolset=TOOLSET, schema=_STORE_SCHEMA,
                      handler=_store, check_fn=_check_available, emoji="🧠")
    ctx.register_tool(name="automem_recall", toolset=TOOLSET, schema=_RECALL_SCHEMA,
                      handler=_recall, check_fn=_check_available, emoji="🔎")
    ctx.register_tool(name="automem_context", toolset=TOOLSET, schema=_CONTEXT_SCHEMA,
                      handler=_context, check_fn=_check_available, emoji="📦")
    ctx.register_tool(name="automem_compact", toolset=TOOLSET, schema=_COMPACT_SCHEMA,
                      handler=_compact, check_fn=_check_available, emoji="♻️")
    ctx.register_tool(name="automem_reset", toolset=TOOLSET, schema=_RESET_SCHEMA,
                      handler=_reset, check_fn=_check_available, emoji="🧹")
    ctx.register_hook("on_session_end", _on_session_end)
    ctx.register_hook("on_session_start", _on_session_start)
    ctx.register_hook("pre_llm_call", _on_pre_llm_call)
    ctx.register_command(
        "mem",
        handler=_mem_command_handler,
        description="AutoMem memory dashboard: /mem [brief|recall|search|compact|reset]",
        args_hint="[brief|recall <ns> <key>|search <q>|compact|reset]",
    )
