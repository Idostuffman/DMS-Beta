"""Put any GLB/FBX/OBJ model on a Deadlock model's skeleton, or hide parts of the original."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import facade
import model_base
import model_build
import model_fit
import model_light
import model_read

facade.join(__name__, (model_base, model_read, model_light, model_fit, model_build))
