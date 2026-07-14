#!/usr/bin/env python3
"""AutoMem demo + AutoMem-vs-passive benchmark.

Runs the long-horizon gridworld with:
  (A) AutoMem agent  - compact MemoryFS, informed navigation
  (B) Passive agent   - appends raw history, naive random walk

Prints token/char cost and success comparison, then runs the outer-loop
optimizer over the AutoMem run and writes LoRA fine-tuning rows to disk.
"""
from __future__ import annotations

import sys, json
from pathlib import Path

from automem import (
    MemoryFS, MemorySpecialist, GridWorld, AutoMemAgent, CoreActor,
    PassiveAgent, OuterLoopOptimizer, make_stub_llm,
)

OUT = Path(__file__).resolve().parent / "run_output"
OUT.mkdir(exist_ok=True)


def header(t: str):
    print("\n" + "=" * 64)
    print(t)
    print("=" * 64)


def run_automem(seed: int, max_steps: int = 250):
    fs = MemoryFS(["map", "inv", "notes"])
    env = GridWorld(size=10, seed=seed)
    spec = MemorySpecialist(fs)
    actor = CoreActor(goal=env.goal)
    agent = AutoMemAgent(fs, spec, actor, goal=env.goal)
    res = agent.run(env, max_steps=max_steps)
    return fs, res


def run_passive(seed: int, max_steps: int = 250):
    env = GridWorld(size=10, seed=seed)
    agent = PassiveAgent(goal=env.goal)
    return agent.run(env, max_steps=max_steps)


def main():
    seeds = [0, 1, 2]
    header("AUTOMEM vs PASSIVE BASELINE  (gridworld, goal = far corner)")
    print(f"{'seed':>4} | {'AutoMem reach':>14} {'steps':>5} {'mem_chars':>9} | "
          f"{'Passive reach':>14} {'steps':>5} {'ctx_chars':>10}")
    print("-" * 78)

    automem_reach, passive_reach = 0, 0
    last_fs = None
    last_res = None
    for s in seeds:
        fs, ar = run_automem(s)
        pr = run_passive(s)
        automem_reach += int(ar["reached"])
        passive_reach += int(pr["reached"])
        last_fs, last_res = fs, ar
        print(f"{s:>4} | {str(ar['reached']):>14} {ar['steps']:>5} {ar['final_mem_chars']:>9} | "
              f"{str(pr['reached']):>14} {pr['steps']:>5} {pr['final_context_chars']:>10}")

    header("RESULT")
    print(f"AutoMem reached goal: {automem_reach}/{len(seeds)}")
    print(f"Passive reached goal: {passive_reach}/{len(seeds)}")
    print(f"AutoMem final memory size: {last_res['final_mem_chars']} chars "
          f"after {last_res['total_ops']} ops (bounded regardless of steps).")
    print(f"Passive context after {seeds and len(seeds)} runs grows unbounded "
          f"(last was {pr['final_context_chars']} chars).")

    header("OUTER-LOOP OPTIMIZER  (dual-loop refinement)")
    opt = OuterLoopOptimizer()
    review = opt.structural_review(last_res, fs=last_fs)
    print("Structural review:", json.dumps(review, ensure_ascii=False, indent=2))
    ft_rows = opt.extract_ft_data(last_res)
    ft_path = OUT / "automem_lora_ft.jsonl"
    opt.save_ft_data(ft_rows, str(ft_path))
    print(f"Extracted {len(ft_rows)} LoRA fine-tuning rows -> {ft_path}")

    header("LLM-PLUGGABLE PATH  (Memory Specialist emits DSL via stub LLM)")
    fs2 = MemoryFS(["map", "test"])
    spec2 = MemorySpecialist(fs2, llm=make_stub_llm())
    spec2.log_phase(1, {"pos": [2, 3], "tile": "floor", "items": {}})
    print("After stub-LLM log_phase, memory:", fs2.serialize())

    header("FINAL MEMORY STATE (compacted)")
    print(last_fs.serialize()[:1000])

    print("\nDone. Artifacts in:", OUT)


if __name__ == "__main__":
    sys.exit(main())
