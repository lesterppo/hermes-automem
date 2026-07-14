"""AutoMem engine for the Hermes automem plugin.

Self-contained port of the AutoMem memory-management idea (Stanford
AutoMem: give the agent an explicit file-system action space so it
actively curates a *compact* scratchpad instead of flooding the context
window with raw history). This module is embedding-friendly: no external
dependencies, profile-aware persistence, and a tiny DSL the agent can emit.

The plugin wraps this engine behind Hermes native tools so an agent can
manage long-horizon memory across a session.
"""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

# Char length is the cost proxy (the paper reports memory in characters).
_char_len = lambda s: len(s)


# ── DSL ────────────────────────────────────────────────────────────────────
# Per-line memory ops the agent (or an LLM) can emit:
#   WRITE map (4,9)=wall
#   WRITE inv gold=3
#   APPEND inv (sword)=1
#   SEARCH map 'wall'
#   READ inv gold
_ARG = r"(?:\(([^)]*)\)\s*=\s*([^\s|]+)|=\s*([^\s|]+)|'([^']*)'|([^\s|]+))?"
_LINE = re.compile(r"^\s*(WRITE|APPEND|READ|SEARCH)\s+([A-Za-z0-9_]+)\s*" + _ARG + r"\s*$")


def parse_dsl(text: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for line in text.splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        kind, ns = m.group(1).lower(), m.group(2)
        paren_key, paren_val, eq_val, quote, bare = (m.group(3), m.group(4),
                                                      m.group(5), m.group(6), m.group(7))
        if kind in ("write", "append"):
            key = paren_key if paren_key is not None else (bare or eq_val)
            val = paren_val if paren_val is not None else eq_val
            out.append({"kind": "append" if kind == "append" else "write",
                        "namespace": ns, "key": key, "value": val})
        elif kind == "read":
            out.append({"kind": "read", "namespace": ns, "key": bare})
        elif kind == "search":
            out.append({"kind": "search", "namespace": ns, "query": quote or bare})
    return out


# ── MemoryFS ────────────────────────────────────────────────────────────────
class MemoryFS:
    def __init__(self, namespaces: Optional[List[str]] = None):
        self.storage: Dict[str, Dict[str, Any]] = {}
        for ns in (namespaces or []):
            self.storage[ns] = {}
        self.op_log: List[Dict[str, Any]] = []
        self._lock = threading.Lock()

    # primitives
    def write(self, namespace: str, key: str, value: Any, *,
              op: str = "upsert") -> str:
        ns = self.storage.setdefault(namespace, {})
        if op == "append":
            cur = ns.get(key)
            if not isinstance(cur, list):
                cur = [] if cur is None else [cur]
            cur.append(value)
            ns[key] = cur
        else:
            ns[key] = value  # upsert: overwrite, keeps state bounded
        self.op_log.append({"op": op, "ns": namespace, "key": key})
        return f"ok:{namespace}/{key}"

    def read(self, namespace: str, key: Optional[str] = None) -> Any:
        ns = self.storage.get(namespace, {})
        return ns if key is None else ns.get(key)

    def search(self, query: str, namespaces: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        q = (query or "").lower()
        hits: List[Dict[str, Any]] = []
        for ns_name, ns in self.storage.items():
            if namespaces and ns_name not in namespaces:
                continue
            for k, v in ns.items():
                text = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                if q and q in text.lower():
                    hits.append({"ns": ns_name, "key": k, "value": v})
        return hits

    def remove(self, namespace: str, key: str) -> None:
        self.storage.get(namespace, {}).pop(key, None)

    # serialization / cost
    def serialize(self) -> str:
        return json.dumps(self.storage, ensure_ascii=False, separators=(",", ":"))

    def hydrate(self, raw: str) -> None:
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                self.storage = {k: (v if isinstance(v, dict) else {}) for k, v in data.items()}
        except Exception:
            pass

    def char_size(self) -> int:
        return _char_len(self.serialize())

    def op_count(self) -> int:
        return len(self.op_log)

    def reset(self) -> None:
        for ns in self.storage:
            self.storage[ns] = {}
        self.op_log = []

    def namespaces(self) -> List[str]:
        return list(self.storage.keys())

    # runtime schema refactor (Outer-Loop 1)
    def restructure(self, new_namespaces: List[str],
                    rename_map: Optional[Dict[str, str]] = None) -> None:
        rename_map = rename_map or {}
        migrated: Dict[str, Dict[str, Any]] = {ns: {} for ns in new_namespaces}
        for old_ns, old_data in self.storage.items():
            target = rename_map.get(old_ns, old_ns)
            if target in migrated:
                migrated[target].update(old_data)
        self.storage = migrated
        self.op_log.append({"op": "restructure", "ns": ",".join(new_namespaces)})

    # Apply a parsed DSL op list; return a short report.
    def apply_dsl(self, ops: List[Dict[str, Any]]) -> List[str]:
        reports: List[str] = []
        for o in ops:
            if o["kind"] == "write":
                reports.append(self.write(o["namespace"], o["key"], o["value"]))
            elif o["kind"] == "read":
                reports.append(f"read {o['namespace']}/{o.get('key')}: {self.read(o['namespace'], o.get('key'))}")
            elif o["kind"] == "search":
                hits = self.search(o.get("query", ""), [o["namespace"]] if o.get("namespace") else None)
                reports.append(f"search '{o.get('query')}' -> {len(hits)} hits")
            elif o["kind"] == "append":
                reports.append(self.write(o["namespace"], o["key"], o["value"], op="append"))
        return reports

    # Outer-Loop redundancy detection
    def find_redundant(self) -> Dict[str, int]:
        freq: Dict[str, int] = {}
        for o in self.op_log:
            if o.get("op") in ("upsert", "append"):
                freq[f"{o.get('ns')}/{o.get('key')}"] = freq.get(f"{o.get('ns')}/{o.get('key')}", 0) + 1
        return {k: c for k, c in freq.items() if c > 1}
