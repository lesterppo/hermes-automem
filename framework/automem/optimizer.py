"""Outer-Loop Optimizer (AutoMem dual-loop refinement).

Two independent loops over collected trajectories:

  LOOP 1 — Structural Optimization (Meta-LLM).
      Reviews the full trajectory + op-log. Detects inefficiency patterns
      (e.g. the paper's "recording the same wall 100 times") and proposes a
      schema refactor. Here it measures redundant upserts and emits a
      concrete compaction proposal.

  LOOP 2 — Capability Training data extraction (LoRA cold-filter).
      Scans trajectories for the *cleanest* memory operations and exports
      them as supervised fine-tuning rows (the "Memory Specialist LoRA"
      training data in the paper). Heuristic quality filter stands in for
      the GPT-4o cold-filter.

Both loops are LLM-pluggable: pass a `meta_llm` callable to swap the
heuristic reviewer for a real Meta-LLM (e.g. Claude 3.5 Sonnet per the study).
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Callable, Dict, List, Optional


class OuterLoopOptimizer:
    def __init__(self, fs_ref=None, meta_llm: Optional[Callable[[str], str]] = None):
        self.meta_llm = meta_llm

    # ── LOOP 1: structural / schema optimization ──────────────────────────
    def structural_review(self, agent_run: Dict[str, Any],
                           fs=None) -> Dict[str, Any]:
        ops = agent_run.get("trajectory", [])
        ns_counter: Counter = Counter()
        for t in ops:
            for o in t.get("ops", []) or []:
                ns_counter[o.get("ns", "?")] += 1
        # Detect redundant upserts: same ns/key written many times
        key_freq: Counter = Counter()
        for t in ops:
            for o in t.get("ops", []) or []:
                key_freq[(o.get("ns"), o.get("key"))] += 1
        redundant = {f"{k[0]}/{k[1]}": c for k, c in key_freq.items() if c > 1}
        recommendation = (
            "switch append-only logs to upsert KV; collapse repeated keys"
            if redundant else "schema already compact"
        )
        proposal = {
            "namespaces_written": dict(ns_counter),
            "redundant_keys": redundant,
            "recommendation": recommendation,
        }
        # Loop 1 can actually apply a runtime refactor when given the live fs
        if fs is not None and redundant:
            # collapse: keep only the canonical namespaces, drop empties
            fs.restructure(list(fs.storage.keys()))
            proposal["applied_restructure"] = True
        if self.meta_llm is not None:
            mp = (f"Review this AutoMem trajectory summary:\n"
                  f"{json.dumps(proposal, ensure_ascii=False)}\n"
                  "Propose a concrete memory schema refactor (namespaces, key format).")
            proposal["meta_llm_review"] = self.meta_llm(mp)
        return proposal

    # ── LOOP 2: capability-training data extraction (LoRA cold-filter) ─────
    def extract_ft_data(self, agent_run: Dict[str, Any],
                        quality_key: str = "reward") -> List[Dict[str, Any]]:
        """Export high-quality memory-operation rows as fine-tuning data.

        Heuristic filter: keep steps whose reward >= 0 (non-punishing) and
        that actually emitted an op — stand-in for the cold-filter that
        selects 'cleanest, most efficient' memory operations.
        """
        rows: List[Dict[str, Any]] = []
        for t in agent_run.get("trajectory", []):
            if t.get(quality_key, 0) >= 0 and t.get("ops"):
                rows.append({
                    "step": t["step"],
                    "observation_keys": ["pos", "tile", "items"],
                    "memory_ops": t["ops"],
                    "label": "efficient_memory_write",
                })
        return rows

    def save_ft_data(self, rows: List[Dict[str, Any]], path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
