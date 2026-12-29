"""Model flex controller & expression evaluator ported from Source 2 Viewer (ValveResourceFormat)."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class FlexController:
    name: str
    min_val: float = 0.0
    max_val: float = 1.0
    default_val: float = 0.0


@dataclass
class FlexRule:
    morph_name: str
    ops: list[tuple[str, Any]] = field(default_factory=list)


def eval_ops(ops: list[tuple[str, Any]], controller_values: dict[str, float]) -> float:
    """Port of VRF `FlexRule` stack machine evaluator."""
    stack: list[float] = []
    for op, arg in ops:
        if op == "CONST":
            stack.append(float(arg))
        elif op in ("FETCH1", "FETCH2"):
            stack.append(float(controller_values.get(str(arg), 0.0)))
        elif op == "ADD":
            b, a = stack.pop(), stack.pop()
            stack.append(a + b)
        elif op == "SUB":
            b, a = stack.pop(), stack.pop()
            stack.append(a - b)
        elif op == "MUL":
            b, a = stack.pop(), stack.pop()
            stack.append(a * b)
        elif op == "DIV":
            b, a = stack.pop(), stack.pop()
            stack.append(a / b if abs(b) > 1e-9 else 0.0)
        elif op == "NEG":
            stack.append(-stack.pop())
        elif op == "EXP":
            stack.append(math.exp(max(-20.0, min(20.0, stack.pop()))))
        elif op == "MAX":
            b, a = stack.pop(), stack.pop()
            stack.append(max(a, b))
        elif op == "MIN":
            b, a = stack.pop(), stack.pop()
            stack.append(min(a, b))
        elif op == "COMBO":
            n = int(arg)
            vals = [stack.pop() for _ in range(max(1, n))]
            p = 1.0
            for v in vals:
                p *= v
            stack.append(p)
        elif op == "DOMINATE":
            n = int(arg)
            vals = [stack.pop() for _ in range(max(1, n))]
            dom = stack.pop()
            p = 1.0
            for v in vals:
                p *= v
            stack.append(p * (1.0 - dom))
        elif op == "CLAMP":
            hi, lo, x = stack.pop(), stack.pop(), stack.pop()
            stack.append(max(lo, min(hi, x)))
        elif op == "REMAPPVAL":
            raw_min, raw_max, val_min, val_max = (float(x) for x in arg)
            x = stack.pop()
            t = (x - raw_min) / (raw_max - raw_min) if abs(raw_max - raw_min) > 1e-9 else 0.0
            t = max(0.0, min(1.0, t))
            stack.append(val_min + t * (val_max - val_min))
        elif op == "NWAY":
            f_val, _ = stack.pop(), None
            x = stack.pop()
            stack.append(max(0.0, min(1.0, x * f_val)))
    return float(stack[-1]) if stack else 0.0


class FlexStateManager:
    """Evaluates flex controllers into morph target weights (0..1)."""

    def __init__(self, controllers: list[FlexController], rules: list[FlexRule] | None = None) -> None:
        self.controllers = {c.name: c for c in controllers}
        self.rules = rules or []
        self.values: dict[str, float] = {c.name: c.default_val for c in controllers}

    def set_controller(self, name: str, value: float) -> None:
        if c := self.controllers.get(name):
            self.values[name] = max(c.min_val, min(c.max_val, float(value)))
        else:
            self.values[name] = float(value)

    def evaluate(self) -> dict[str, float]:
        if not self.rules:
            return dict(self.values)
        return {r.morph_name: max(0.0, min(1.0, eval_ops(r.ops, self.values))) for r in self.rules}


def parse_flex_controllers(vmdl_text: str) -> list[FlexController]:
    """Parse flex controller entries from decompiled `.vmdl` text if present."""
    out: list[FlexController] = []
    for m in re.finditer(r'\{([^{}]*_class\s*=\s*"FlexController"[^{}]*)\}', vmdl_text):
        blk = m[1]
        nm = re.search(r'\bname\s*=\s*"([^"]+)"', blk)
        if not nm:
            continue
        lo = re.search(r"\bmin\s*=\s*([-+]?\d*\.?\d+)", blk)
        hi = re.search(r"\bmax\s*=\s*([-+]?\d*\.?\d+)", blk)
        out.append(FlexController(nm[1], float(lo[1]) if lo else 0.0, float(hi[1]) if hi else 1.0))
    return out
