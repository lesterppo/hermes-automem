"""Long-horizon environment: a tiny gridworld that stresses memory.

Designed so a passive (no-memory) policy drifts and re-explores, while an
AutoMem agent that upserts explored cells can navigate straight to the goal.
This is the agent-native stand-in for the 10,000-step roguelike in the paper.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class EnvObs:
    pos: Tuple[int, int]
    tile: str
    items: Dict[str, int]
    event: Optional[str]
    goal_visible: bool


class GridWorld:
    TILES = ["floor", "wall", "gold", "potion", "goal"]

    def __init__(self, size: int = 8, seed: int = 0):
        self.size = size
        self.rng = random.Random(seed)
        self.goal = (size - 1, size - 1)
        # scattered items
        self.items_on_map: Dict[Tuple[int, int], Dict[str, int]] = {}
        for _ in range(max(3, size)):
            x, y = self.rng.randint(0, size - 1), self.rng.randint(0, size - 1)
            kind = self.rng.choice(["gold", "potion"])
            self.items_on_map[(x, y)] = {kind: self.rng.randint(1, 3)}
        self.pos = (0, 0)
        self.steps = 0

    def reset(self) -> EnvObs:
        self.pos = (0, 0)
        self.steps = 0
        return self._observe()

    def _observe(self) -> EnvObs:
        x, y = self.pos
        if self.pos == self.goal:
            tile = "goal"
        elif self.rng.random() < 0.15:
            tile = "wall"
        else:
            tile = "floor"
        items = dict(self.items_on_map.get(self.pos, {}))
        event = f"entered ({x},{y})" if tile != "floor" else None
        return EnvObs(pos=self.pos, tile=tile, items=items,
                      event=event, goal_visible=(self.pos == self.goal))

    def step(self, action: str) -> Tuple[EnvObs, float, bool]:
        """action in {up,down,left,right}. Returns (obs, reward, done)."""
        x, y = self.pos
        dx, dy = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}.get(action, (0, 0))
        nx, ny = x + dx, y + dy
        if 0 <= nx < self.size and 0 <= ny < self.size:
            self.pos = (nx, ny)
        self.steps += 1
        obs = self._observe()
        reward = 0.0
        done = False
        if obs.tile == "goal":
            reward = 10.0
            done = True
        elif obs.tile == "wall":
            reward = -0.5
        return obs, reward, done

    # ── agent-side navigation using MemoryFS map knowledge ────────────────
    def informed_move(self, fs, goal) -> str:
        """Pick a move toward the goal, preferring cells not yet marked 'wall'."""
        x, y = self.pos
        candidates = {
            "right": (x + 1, y), "left": (x - 1, y),
            "down": (x, y + 1), "up": (x, y - 1),
        }
        scored = []
        for move, (cx, cy) in candidates.items():
            if not (0 <= cx < self.size and 0 <= cy < self.size):
                continue
            tile = fs.read("map", f"{cx},{cy}")
            penalty = 1.0 if tile == "wall" else 0.0
            dist = abs(cx - goal[0]) + abs(cy - goal[1])
            scored.append((dist + penalty, move))
        if not scored:
            return "right"
        scored.sort()
        return scored[0][1]
