"""Structured memory action space (AutoMem Agent <-> MemoryFS boundary).

AutoMem gives the model an explicit Action Space for Memory: read, write,
search, append. The Memory Specialist emits these; the orchestrator applies
them to MemoryFS. When an LLM is wired in, it can return text in the simple
DSL below, which parse_actions() converts to MemoryAction objects.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class MemoryAction:
    kind: str            # read | write | search | append
    namespace: str
    key: Optional[str] = None
    value: Optional[object] = None
    query: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "namespace": self.namespace,
            "key": self.key,
            "value": self.value,
            "query": self.query,
        }


def apply(action: MemoryAction, fs) -> str:
    """Apply a single MemoryAction to a MemoryFS instance."""
    if action.kind == "write":
        op = "append" if action.value is not None and isinstance(action.value, list) else "upsert"
        return fs.write(action.namespace, action.key, action.value, op=op)
    if action.kind == "read":
        val = fs.read(action.namespace, action.key)
        return f"read {action.namespace}/{action.key}: {val}"
    if action.kind == "search":
        hits = fs.search(action.query or "", [action.namespace] if action.namespace else None)
        return f"search '{action.query}' -> {len(hits)} hits"
    if action.kind == "append":
        return fs.write(action.namespace, action.key, action.value, op="append")
    raise ValueError(f"unknown action kind: {action.kind}")


# Per-line DSL parsing (line-oriented to avoid greedy cross-line capture).
#   WRITE map (4,9)=wall
#   WRITE inv gold=3
#   APPEND inv (sword)=1
#   SEARCH map 'wall'
#   SEARCH map wall
#   READ inv gold
_ARG = r"(?:\(([^)]*)\)\s*=\s*([^\s|]+)|=\s*([^\s|]+)|'([^']*)'|([^\s|]+))?"
_LINE = re.compile(r"^\s*(WRITE|APPEND|READ|SEARCH)\s+([A-Za-z0-9_]+)\s*" + _ARG + r"\s*$")


def parse_actions(text: str) -> List[MemoryAction]:
    """Parse LLM-returned DSL text into MemoryAction objects (one per line)."""
    out: List[MemoryAction] = []
    for line in text.splitlines():
        m = _LINE.match(line)
        if not m:
            continue
        kind, ns = m.group(1).lower(), m.group(2)
        paren_key, paren_val, eq_val, quote, bare = m.group(3), m.group(4), m.group(5), m.group(6), m.group(7)
        if kind in ("write", "append"):
            key = paren_key if paren_key is not None else (bare or eq_val)
            val = paren_val if paren_val is not None else eq_val
            out.append(MemoryAction(kind="append" if kind == "append" else "write",
                                    namespace=ns, key=key, value=val))
        elif kind == "read":
            out.append(MemoryAction(kind="read", namespace=ns, key=bare))
        elif kind == "search":
            out.append(MemoryAction(kind="search", namespace=ns, query=quote or bare))
    return out
