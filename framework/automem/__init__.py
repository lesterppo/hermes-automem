"""AutoMem — agent-native, token-efficient memory-management framework.

Inspired by Stanford AutoMem (Automatic Memory Management as a Cognitive
Skill). Gives an agent an explicit file-system action space (read / write /
search / append) so it actively curates a compact scratchpad instead of
passively flooding the context window with raw history.

Submodules:
  memory_fs          - structured KV MemoryFS (the "file system")
  action_space       - memory Action Space + DSL parser
  memory_specialist  - Log/Plan two-phase cognitive skill
  environment        - long-horizon gridworld stress test
  agent              - orchestrator + Core Actor + passive baseline
  optimizer          - outer-loop dual-loop refinement (schema + LoRA data)
"""
from .memory_fs import MemoryFS
from .action_space import MemoryAction, apply, parse_actions
from .memory_specialist import MemorySpecialist
from .environment import GridWorld, EnvObs
from .agent import AutoMemAgent, CoreActor, PassiveAgent
from .optimizer import OuterLoopOptimizer
from .llm_bridge import make_openai_llm, make_stub_llm

__all__ = [
    "MemoryFS", "MemoryAction", "apply", "parse_actions",
    "MemorySpecialist", "GridWorld", "EnvObs",
    "AutoMemAgent", "CoreActor", "PassiveAgent", "OuterLoopOptimizer",
    "make_openai_llm", "make_stub_llm",
]
__version__ = "0.1.0"
