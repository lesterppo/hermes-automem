# AutoMem — agent-native, token-efficient memory-management framework

A runnable Python implementation of the ideas in Stanford **AutoMem**
("Automatic Memory Management as a Cognitive Skill", the subject of the
YouTube video *"32B 逼近 Claude Opus｜斯坦福 AutoMem：不堆参数"*).

AutoMem's core idea: instead of passively stuffing raw history into the
context window (RAG / long context), **give the agent an explicit file-system
action space** (`read` / `write` / `search` / `append`) so it actively
curates a *compact* scratchpad. A 32B model trained this way beats its 72B
sibling and approaches frontier models on long-horizon tasks — without
changing the base model's weights.

This repo is an **AI-agent-native, token-efficient** realization: every step
splits into a *Log Phase* (reflect & write) and a *Plan Phase* (retrieve &
act); the frozen Core Actor sees only the compacted MemoryFS state plus the
current percept, never the raw trajectory.

## Layout

```
automem/
  memory_fs.py          MemoryFS — namespaced KV store (read/write/search/append via upsert)
  action_space.py       MemoryAction + per-line DSL parser (WRITE/READ/SEARCH/APPEND) + apply()
  memory_specialist.py  Log/Plan two-phase cognitive skill (LLM-pluggable, else deterministic)
  environment.py        GridWorld 10×10 long-horizon stress test + memory-informed navigation
  agent.py              AutoMemAgent orchestrator, CoreActor (frozen model), PassiveAgent baseline
  optimizer.py          OuterLoopOptimizer — dual-loop (schema refactor + LoRA FT-data extraction)
  llm_bridge.py         OpenAI-compatible LLM hook (make_openai_llm) + make_stub_llm
demo.py                 AutoMem-vs-Passive benchmark + outer-loop + LLM-pluggable demo
```

## Run

```bash
cd ~/.hermes/scripts/automem
python3 demo.py
```

Expected (thesis from the paper, reproduced):

```
seed | AutoMem reach  steps  mem_chars | Passive reach  steps  ctx_chars
   0 |           True     18         314 |         False     250      21727
   1 |           True     18         326 |         False     250      21543
   2 |           True     18         289 |         False     250      21536
```

AutoMem reaches the goal 3/3 in ~18 steps with a **bounded ~300-char**
memory; the passive baseline stalls at 0/3 with an **unbounded ~21K-char**
context. The outer-loop then detects the one redundant upsert
(`inv/gold` written twice) and applies a runtime schema refactor, and
exports 18 clean memory-operation rows as LoRA fine-tuning data.

## Use as a library

```python
from automem import MemoryFS, MemorySpecialist, parse_actions, apply

fs = MemoryFS(["map", "inv"])
spec = MemorySpecialist(fs)
spec.log_phase(1, {"pos": [4, 9], "tile": "wall", "items": {}})
for a in parse_actions("WRITE map (4,9)=wall\nSEARCH map wall"):
    apply(a, fs)
print(fs.serialize())          # {"map":{"4,9":"wall"},"inv":{}}
print(fs.char_size())          # compact cost metric (chars ≈ tokens)
```

## Wiring a real LLM

```python
from automem import MemoryFS, MemorySpecialist, make_openai_llm

llm = make_openai_llm(base_url="http://localhost:11434/v1", model="qwen2.5:32b")
spec = MemorySpecialist(MemoryFS(["map", "inv"]), llm=llm)
# spec.log_phase() now calls the model, which emits DSL lines that get
# parsed and applied to MemoryFS.
```

`make_openai_llm` targets any OpenAI-compatible endpoint (Ollama, vLLM,
OpenRouter, a local Qwen-2.5-32B, etc.). The Core Actor in `agent.py` is
similarly `llm`-pluggable.

## How this maps to the real AutoMem paper

| Paper concept                         | This implementation                         |
|---------------------------------------|---------------------------------------------|
| Memory as explicit file system        | `MemoryFS` namespaced KV + upsert           |
| Log / Plan phase split                | `MemorySpecialist.log_phase` / `plan_phase`|
| Frozen base + Memory Specialist        | `CoreActor` (sees only compact state+percept) |
| Outer Loop 1 (structural optimization)| `optimizer.structural_review` + `MemoryFS.restructure` |
| Outer Loop 2 (LoRA capability training)| `optimizer.extract_ft_data` → JSONL         |

### Honest gaps vs the full paper
- The Meta-LLM in Loop 1 is heuristic here; pass a real `meta_llm` callable
  (e.g. Claude 3.5 Sonnet, as the study used) to `OuterLoopOptimizer`.
- LoRA *training* itself is out of scope — we export the FT *data*; you
  train a specialist LoRA with your own stack.
- The frozen base model is a heuristic navigator in the demo; swap in a real
  LLM via `CoreActor(goal, llm=...)`.
- The environment is a gridworld stand-in for the 10k-step roguelike; the
  memory mechanics are identical and environment-agnostic.
