"""One module made of several files: whoever imports it finds everything in one place."""

from __future__ import annotations

import sys
import types


def join(name: str, parts: tuple[types.ModuleType, ...]) -> None:
    """Module `name` gets all that is in the parts. What is put into it later (the tests do) reaches every part that uses the name."""
    whole = sys.modules[name]
    for part in parts:
        vars(whole).update({k: v for k, v in vars(part).items() if not k.startswith("__")})

    class Joined(types.ModuleType):
        def __setattr__(self, key: str, value: object) -> None:
            super().__setattr__(key, value)
            for part in parts:
                if key in vars(part):
                    setattr(part, key, value)

    whole.__class__ = Joined
