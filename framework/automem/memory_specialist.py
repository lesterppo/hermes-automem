"""Memory Specialist: the Log/Plan two-phase cognitive skill from AutoMem.

Per the video, every step splits into:
  LOG PHASE   - reflect on the observation, emit structured memory ops
                (upsert/search) to keep the scratchpad compact.
  PLAN PHASE  - before acting, retrieve from MemoryFS and produce the
                compact context block handed to the (frozen) Core Actor.

The Specialist is LLM-pluggable. With no LLm (None), deterministic heuristic
policies demonstrate the token-compression behavior end-to-end so the tool
runs with zero API keys.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from .memory_fs import MemoryFS
from .action_space import MemoryAction, apply, parse_actions


class MemorySpecialist:
    def __init__(self, fs: MemoryFS, llm: Optional[Callable[[str], str]] = None):
        self.fs = fs
        self.llm = llm

    # ── LOG PHASE ───────────────────────────────────────────────────────────
    def log_phase(self, step: int, observation: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Reflect & Write. Returns the list of applied ops (for the audit log)."""
        applied: List[Dict[str, Any]] = []
        if self.llm is not None:
            prompt = self._log_prompt(step, observation)
            dsl = self.llm(prompt)
            for act in parse_actions(dsl):
                apply(act, self.fs)
                applied.append(act.to_dict())
            return applied

        # Deterministic heuristic policy (no LLM):
        #   - grid cells -> map namespace, keyed by coordinate, upsert (not append)
        #   - items      -> inv namespace, keyed by item name, upsert
        #   - events     -> notes namespace, append
        if "pos" in observation and "tile" in observation:
            x, y = observation["pos"]
            r = self.fs.write("map", f"{x},{y}", observation["tile"])
            applied.append({"op": "upsert", "ns": "map", "key": f"{x},{y}"})
        if "items" in observation:
            for item, qty in observation["items"].items():
                self.fs.write("inv", item, qty)
                applied.append({"op": "upsert", "ns": "inv", "key": item})
        if observation.get("event"):
            self.fs.write("notes", "last_event", observation["event"])
            applied.append({"op": "write", "ns": "notes", "key": "last_event"})
        return applied

    # ── PLAN PHASE ────────────────────────────────────────────────────────
    def plan_phase(self, goal: str) -> Dict[str, Any]:
        """Retrieve & Act. Build the compact context block for the Core Actor."""
        if self.llm is not None:
            ctx_block = self._render_context()
            prompt = (
                f"GOAL: {goal}\nCOMPACT MEMORY STATE:\n{ctx_block}\n"
                "Respond with one MEMORY action line (WRITE/SEARCH/READ) if you "
                "need more info, else reply ACT:<action> with your chosen move."
            )
            reply = self.llm(prompt)
            actions = parse_actions(reply)
            for a in actions:
                apply(a, self.fs)
            return {"reply": reply, "actions": [a.to_dict() for a in actions]}
        # Deterministic: just return the compact context block.
        return {"context_chars": self.fs.char_size(),
                "context": self._render_context()}

    # ── helpers ────────────────────────────────────────────────────────────
    def _render_context(self) -> str:
        return self.fs.serialize()

    def _log_prompt(self, step: int, obs: Dict[str, Any]) -> str:
        return (
            f"STEP {step}. OBSERVATION: {obs}\n"
            f"CURRENT MEMORY (chars={self.fs.char_size()}): {self.fs.serialize()}\n"
            "Emit 0-3 memory ops as DSL lines to keep memory compact:\n"
            "  WRITE <ns> (<key>)=<value>\n  APPEND <ns> (<key>)=<value>\n"
            "  SEARCH <ns> '<query>'\n  READ <ns> <key>"
        )
