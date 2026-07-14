"""AutoMem Orchestrator: ties MemoryFS + Specialist + Core Actor into the
long-horizon loop, and provides a passive baseline for comparison.

Core Actor (the "frozen base model") receives the compacted MemoryFS state
PLUS the current raw observation -- AutoMem feeds the frozen model the
curated long-term state and the present percept, never the raw 10k-step
history. This decoupling prevents context flooding / hallucination drift
described in the video.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from .environment import GridWorld
from .memory_fs import MemoryFS
from .memory_specialist import MemorySpecialist


class CoreActor:
    """Task solver. Receives compact memory + current observation, returns an action.

    Pluggable: pass an LLM callable for real reasoning; default is a
    memory-informed heuristic that walks toward the goal using the map.
    """
    def __init__(self, goal: tuple, llm: Optional[Callable[[str], str]] = None):
        self.goal = goal
        self.llm = llm

    def decide(self, compact_context: str, obs: Any, env: GridWorld) -> str:
        percept = f"pos={obs.pos} tile={obs.tile} items={obs.items}"
        if self.llm is not None:
            act = self.llm(
                f"MEMORY STATE:\n{compact_context}\n"
                f"CURRENT PERCEPT: {percept}\n"
                f"GOAL: reach {self.goal}\nNEXT ACTION (up/down/left/right):"
            )
            return act.strip().lower().split()[0] if act else "right"
        # memory-informed heuristic (uses curated map, ignores noisy history)
        return env.informed_move(getattr(env, "fs", None), self.goal)


class AutoMemAgent:
    def __init__(self, fs: MemoryFS, specialist: MemorySpecialist,
                 actor: CoreActor, goal=None):
        self.fs = fs
        self.specialist = specialist
        self.actor = actor
        self.goal = goal or None

    def run(self, env: GridWorld, max_steps: int = 200) -> Dict[str, Any]:
        obs = env.reset()
        # bridge: let the CoreActor read memory via the env (informed move needs fs)
        env.fs = self.fs
        actor_goal = self.goal or env.goal
        self.actor.goal = actor_goal
        trajectory = []
        for step in range(max_steps):
            # LOG PHASE
            log_ops = self.specialist.log_phase(step, obs.__dict__)
            # PLAN PHASE -> compact context
            plan = self.specialist.plan_phase("reach the goal")
            compact = plan.get("context") or plan.get("reply") or ""
            # CORE ACTOR decides (memory + current percept, no raw history)
            action = self.actor.decide(compact, obs, env)
            obs, reward, done = env.step(action)
            trajectory.append({"step": step, "action": action, "reward": reward,
                               "mem_chars": self.fs.char_size(), "ops": log_ops})
            if done:
                break
        return {
            "reached": obs.tile == "goal",
            "steps": len(trajectory),
            "final_mem_chars": self.fs.char_size(),
            "total_ops": self.fs.op_count(),
            "trajectory": trajectory,
        }


# ── Passive baseline (no memory) for the comparison the paper makes ──────
class PassiveAgent:
    """Appends every observation to a growing log (passive RAG style)."""
    def __init__(self, goal=None):
        self.goal = goal
        self.log: List[str] = []

    def run(self, env: GridWorld, max_steps: int = 200) -> Dict[str, Any]:
        obs = env.reset()
        actor_goal = self.goal or env.goal
        for step in range(max_steps):
            self.log.append(str(obs.__dict__))   # context floods here
            # naive: random walk (no memory to inform it)
            action = env.rng.choice(["up", "down", "left", "right"])
            obs, reward, done = env.step(action)
            if done:
                return {"reached": True, "steps": step + 1,
                        "final_context_chars": len("\n".join(self.log)),
                        "trajectory": []}
        return {"reached": False, "steps": max_steps,
                "final_context_chars": len("\n".join(self.log)),
                "trajectory": []}
