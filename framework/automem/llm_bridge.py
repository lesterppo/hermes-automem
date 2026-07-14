"""LLM bridge: plug a real model into the AutoMem Memory Specialist.

The Memory Specialist expects a callable ``f(prompt) -> text``. This module
wraps any OpenAI-compatible chat endpoint (OpenAI, vLLM, Ollama, OpenRouter,
a local Qwen-2.5-32B, etc.) so the model can emit memory DSL lines
(WRITE/READ/SEARCH/APPEND) during the Log/Plan phases.

Zero hard dependency: only import openai if you actually use this bridge.
"""
from __future__ import annotations

from typing import Callable, Optional


def make_openai_llm(
    base_url: str = "http://localhost:11434/v1",  # Ollama default
    api_key: str = "not-needed",
    model: str = "qwen2.5:32b",
    system_prompt: str = (
        "You are the Memory Specialist of an AutoMem agent. Given an "
        "observation and the current compact memory, emit 0-3 memory ops as "
        "DSL lines: WRITE <ns> (<key>)=<value>, SEARCH <ns> '<query>', "
        "READ <ns> <key>. Use upsert semantics; overwrite keys. Be terse."
    ),
    temperature: float = 0.2,
) -> Callable[[str], str]:
    """Return a ``f(prompt) -> text`` callable backed by an OpenAI client."""
    from openai import OpenAI  # imported lazily

    client = OpenAI(base_url=base_url, api_key=api_key)

    def _call(prompt: str) -> str:
        resp = client.chat.completions.create(
            model=model,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
        )
        return resp.choices[0].message.content or ""

    return _call


# Convenience: a deterministic stub LLM that demonstrates the DSL path when
# no model server is available (so the tool is testable with zero API keys).
def make_stub_llm() -> Callable[[str], str]:
    def _call(prompt: str) -> str:
        # Echo a benign upsert so the parse/apply path is exercised.
        return "WRITE notes (last_obs)=seen"
    return _call
