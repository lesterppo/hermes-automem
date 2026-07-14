"""Token-efficient structured memory file system (AutoMem MemoryFS).

Mirrors the "memory as an explicit file system" idea from Stanford AutoMem:
the agent issues structured ops (read / write / search / append) against
namespaced key-value stores instead of passively stuffing raw history into
the context window. Upsert (key replace) keeps the serialized state bounded
regardless of trajectory length, which is the whole point of AutoMem.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

# Character length is used as the token/cost proxy throughout (the paper
# reports per-step memory in characters, e.g. 138 -> 6 chars).
char_len = lambda s: len(s)


class MemoryFS:
    def __init__(self, namespaces: Optional[List[str]] = None):
        self.storage: Dict[str, Dict[str, Any]] = {}
        for ns in (namespaces or []):
            self.storage[ns] = {}
        # Audit trail of every op, used by the outer-loop optimizer.
        self.op_log: List[Dict[str, Any]] = []

    # ── primitives ────────────────────────────────────────────────────────
    def write(self, namespace: str, key: str, value: Any, *,
              op: str = "upsert") -> str:
        """Write to a namespace. op='upsert' replaces; op='append' list-extends."""
        ns = self.storage.setdefault(namespace, {})
        if op == "append":
            cur = ns.get(key)
            if not isinstance(cur, list):
                cur = [] if cur is None else [cur]
            cur.append(value)
            ns[key] = cur
        else:
            ns[key] = value
        self.op_log.append({"op": op, "ns": namespace, "key": key})
        return f"ok:{namespace}/{key}"

    def read(self, namespace: str, key: Optional[str] = None) -> Any:
        ns = self.storage.get(namespace, {})
        return ns if key is None else ns.get(key)

    def search(self, query: str, namespaces: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """Substring search over serialized values (case-insensitive)."""
        q = query.lower()
        results: List[Dict[str, Any]] = []
        for ns_name, ns in self.storage.items():
            if namespaces and ns_name not in namespaces:
                continue
            for k, v in ns.items():
                text = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                if q in text.lower():
                    results.append({"ns": ns_name, "key": k, "value": v})
        return results

    def remove(self, namespace: str, key: str) -> None:
        self.storage.get(namespace, {}).pop(key, None)

    # ── serialization / cost ──────────────────────────────────────────────
    def serialize(self) -> str:
        return json.dumps(self.storage, ensure_ascii=False, separators=(",", ":"))

    def char_size(self) -> int:
        """Total characters of the compacted state (what gets injected as context)."""
        return char_len(self.serialize())

    def op_count(self) -> int:
        return len(self.op_log)

    def reset(self) -> None:
        for ns in self.storage:
            self.storage[ns] = {}
        self.op_log = []

    def snapshot(self) -> Dict[str, Any]:
        return {
            "storage": {k: dict(v) for k, v in self.storage.items()},
            "char_size": self.char_size(),
            "op_count": self.op_count(),
        }

    # ── runtime schema refactor (Outer-Loop 1) ─────────────────────────────
    def restructure(self, new_namespaces: List[str],
                    rename_map: Optional[Dict[str, str]] = None) -> None:
        """Apply a structural refactor proposed by the outer-loop optimizer.

        - new_namespaces: the target namespace set
        - rename_map: {old_ns: new_ns} to migrate keys across namespaces
        This is the 'collapse append-only logs into KV' / 'split notes'
        operation the Meta-LLM recommends at runtime.
        """
        rename_map = rename_map or {}
        migrated: Dict[str, Dict[str, Any]] = {ns: {} for ns in new_namespaces}
        for old_ns, old_data in self.storage.items():
            target = rename_map.get(old_ns, old_ns)
            if target in migrated:
                migrated[target].update(old_data)
        self.storage = migrated
        self.op_log.append({"op": "restructure", "ns": ",".join(new_namespaces)})
