"""Size, speed and amount of an effect, beside its colours (see `effects`)."""

from __future__ import annotations

import re
from typing import Any

DEFAULTS = {"size": 1.0, "speed": 1.0, "amount": 1.0}
LIMITS = (0.25, 4.0)
_VAL = re.compile(r"^(\s*)(\w+) = (.+?)\s*$")
_CP = '"PF_TYPE_CONTROL_POINT_COMPONENT"'
_DRAWN = ("C_OP_RenderSprites", "C_OP_RenderRopes", "C_OP_RenderTrails")
_STEADY = ("C_INIT_CreateSequentialPath", "C_INIT_CreateSequentialPathV2", "C_OP_MaintainSequentialPath", "C_OP_MaintainEmitter", "C_OP_RenderRopes", "C_OP_RenderCables")


class _Node:
    def __init__(self, key: str, up: "_Node | None", line: int) -> None:
        self.key, self.up, self.line = key, up, line
        self.vals: dict[str, tuple[int, str]] = {}
        self.kids: list[_Node] = []

    @property
    def kind(self) -> str:
        return self.vals["_class"][1].strip('"') if "_class" in self.vals else ""

    def kid(self, key: str) -> "_Node | None":
        return next((k for k in self.kids if k.key == key), None)

    def text(self, name: str, default: str = "") -> str:
        return self.vals[name][1] if name in self.vals else default


def _tree(lines: list[str]) -> _Node:
    now = root = _Node("", None, 0)
    key = ""
    for i, line in enumerate(lines):
        s = line.strip()
        if s in ("{", "["):
            now.kids.append(_Node(key, now, i))
            now, key = now.kids[-1], ""
        elif s in ("}", "},", "]", "],"):
            now = now.up or now
        elif m := _VAL.match(line):
            now.vals[m[2]] = (i, m[3])
        elif s.endswith("="):
            key = s[:-1].strip()
    return next((k for k in root.kids if k.kind == "CParticleSystemDefinition"), root)


class _Edit:
    def __init__(self, text: str) -> None:
        self.lines = text.split("\n")
        self.sys = _tree(self.lines)
        self.more: list[tuple[int, str]] = []
        self.parts = [k for box in self.sys.kids for k in box.kids if k.kind]

    def of(self, *kinds: str) -> list[_Node]:
        return [p for p in self.parts if p.kind in kinds]

    def set(self, n: _Node, name: str, value: Any) -> None:
        if name in n.vals:
            i = n.vals[name][0]
            self.lines[i] = f"{self.lines[i][:self.lines[i].index('=') + 1]} {value}"
        else:
            tab = self.lines[n.line][:len(self.lines[n.line]) - len(self.lines[n.line].lstrip())] + "\t"
            self.more.append((n.line, f"{tab}{name} = {value}"))

    def plain(self, n: _Node, name: str, by: float, default: float | None = None, whole: bool = False) -> None:
        """A number, or a list of them, that stands there itself."""
        v = n.text(name) or (str(default) if default is not None else "")
        if re.fullmatch(r"-?[\d.]+(e-?\d+)?", v):
            self.set(n, name, round(float(v) * by) if whole else f"{float(v) * by:.5f}")
        elif v.startswith("["):
            self.set(n, name, f"[ {', '.join(f'{float(x) * by:.5f}' for x in v.strip('[] ').rstrip(',').split(','))} ]")

    def number(self, n: _Node, name: str, by: float, default: float | None = None, least: float | None = None) -> bool:
        """A number that may also be random or follow something. False: the game feeds it in."""
        b = n.kid(name)
        if b is None:
            if name in n.vals:
                self.plain(n, name, by)
            elif default is not None:
                v = default * by if least is None else max(least, default * by)
                self.more.append((n.line, "\n".join(self._tab(n) + x for x in (f"{name} = ", "{", '\tm_nType = "PF_TYPE_LITERAL"', f"\tm_flLiteralValue = {v:.5f}", "}"))))
            return True
        return self._input(b, by, least)

    def _tab(self, n: _Node) -> str:
        return re.match(r"\s*", self.lines[n.line])[0] + "\t"

    def _input(self, b: _Node, by: float, least: float | None = None) -> bool:
        kind = b.text("m_nType")
        low = lambda v: max(min(least, v), v * by) if least is not None else v * by  # noqa: E731
        if kind == _CP or "NAMED_VALUE" in kind:
            return False
        names = {'"PF_TYPE_LITERAL"': ("m_flLiteralValue",), '"PF_TYPE_RANDOM_UNIFORM"': ("m_flRandomMin", "m_flRandomMax"), '"PF_TYPE_RANDOM_BIASED"': ("m_flRandomMin", "m_flRandomMax")}.get(kind)
        if names:
            for k in names:
                if k in b.vals:
                    self.set(b, k, f"{low(float(b.vals[k][1])):.5f}")
            return True
        way = b.text("m_nMapType", '"PF_MAP_TYPE_DIRECT"')
        if "REMAP" in way:
            self.plain(b, "m_flOutput0", by)
            self.plain(b, "m_flOutput1", by, 1.0)
        elif "MULT" in way:
            self.plain(b, "m_flMultFactor", by, 1.0)
        elif "DIRECT" in way:
            self.set(b, "m_nMapType", '"PF_MAP_TYPE_MULT"')
            self.set(b, "m_flMultFactor", f"{by:.5f}")
        return True

    def vector(self, n: _Node, name: str, by: float) -> None:
        b = n.kid(name)
        if b is None:
            self.plain(n, name, by)
        elif b.text("m_nType") == '"PVEC_TYPE_LITERAL"':
            self.plain(b, "m_vLiteralValue", by)
        elif b.text("m_nType") == '"PVEC_TYPE_FLOAT_COMPONENTS"':
            for k in "XYZ":
                if c := b.kid(f"m_FloatComponent{k}"):
                    self._input(c, by)

    def done(self) -> str:
        for at, text in sorted(self.more, key=lambda m: -m[0]):
            self.lines[at + 1:at + 1] = text.split("\n")
        return "\n".join(self.lines)


def _fields(d: _Edit, field: str) -> list[_Node]:
    """What gives new particles this property. 3 is the size and isn't written."""
    return [p for p in d.of("C_INIT_InitFloat") if p.text("m_nOutputField", "3") == field]


def _fed(p: _Node, name: str = "m_InputValue") -> bool:
    b = p.kid(name)
    return b is not None and (b.text("m_nType") == _CP or "NAMED_VALUE" in b.text("m_nType"))


_SPEEDS = {"C_INIT_CreateWithinSphereTransform": (("m_fSpeedMin", "m_fSpeedMax"), ("m_LocalCoordinateSystemSpeedMin", "m_LocalCoordinateSystemSpeedMax")),
           "C_INIT_RingWave": (("m_flInitialSpeedMin", "m_flInitialSpeedMax"), ()), "C_INIT_VelocityRandom": (("m_fSpeedMin", "m_fSpeedMax"), ("m_LocalCoordinateSystemSpeedMin", "m_LocalCoordinateSystemSpeedMax")),
           "C_INIT_InitialVelocityNoise": ((), ("m_vecOutputMin", "m_vecOutputMax"))}


def _fixed_time(d: _Edit) -> bool:
    return any(_fed(p) for p in _fields(d, "1"))


def _fixed_size(d: _Edit) -> bool:
    """It shows a range: the game says how big it is."""
    scaled = [p for p in d.of("C_OP_SetFloat") if p.text("m_nOutputField", "3") == "3"]
    ring = any(_fed(p, n) for p in d.of("C_INIT_RingWave", "C_INIT_CreateWithinSphereTransform") for n in ("m_flInitialRadius", "m_fRadiusMax"))
    return ring or any(_fed(p) for p in [*_fields(d, "3"), *scaled])


def can(text: str) -> set[str]:
    """Which of the three do something in this effect."""
    d = _Edit(text)
    out = set()
    if d.of(*_DRAWN, "C_OP_RenderModels") and not _fixed_size(d):
        out.add("size")
    if not _fixed_time(d) and (_fields(d, "1") or "m_flConstantLifespan" in d.sys.vals or d.of(*_SPEEDS, "C_OP_ContinuousEmitter")):
        out.add("speed")
    if d.of("C_OP_InstantaneousEmitter", "C_OP_ContinuousEmitter") and not d.of(*_STEADY) and "m_hSnapshot" not in d.sys.vals and changed(text, {"amount": 2.0}) != text:
        out.add("amount")
    return out


def neutral(motion: dict[str, Any] | None) -> bool:
    return all(abs(float((motion or {}).get(k, 1.0)) - 1) < 1e-3 for k in DEFAULTS)


def changed(text: str, motion: dict[str, Any] | None) -> str:
    """The effect with other sizes, speeds and amounts. 1 leaves everything as it is."""
    if neutral(motion):
        return text
    size, speed, amount = (min(LIMITS[1], max(LIMITS[0], float(motion.get(k, 1.0)))) for k in DEFAULTS)
    d = _Edit(text)
    s = d.sys
    if _fixed_size(d):
        size = 1.0
    if _fixed_time(d):
        speed = 1.0
    if d.of(*_STEADY) or "m_hSnapshot" in s.vals:
        amount = 1.0
    if size != 1:
        for p in d.of(*_DRAWN):
            d.number(p, "m_flRadiusScale", size, 1.0)
        for p in d.of("C_OP_RenderTrails"):
            d.plain(p, "m_flMaxLength", size)
        for p in d.of("C_OP_RenderModels"):
            if p.kid("m_vecComponentScale") or "m_vecComponentScale" in p.vals:
                d.vector(p, "m_vecComponentScale", size)
            else:
                tab = d._tab(p)
                d.more.append((p.line, "\n".join(tab + x for x in ("m_vecComponentScale = ", "{", '\tm_nType = "PVEC_TYPE_LITERAL"', f"\tm_vLiteralValue = [ {size:.5f}, {size:.5f}, {size:.5f} ]", "}"))))
        for p in d.of("C_INIT_CreateWithinSphereTransform"):
            d.number(p, "m_fRadiusMin", size)
            d.number(p, "m_fRadiusMax", size)
        for p in d.of("C_INIT_RingWave"):
            d.number(p, "m_flInitialRadius", size)
            d.number(p, "m_flThickness", size)
        for p in d.of("C_INIT_PositionOffset"):
            d.vector(p, "m_OffsetMin", size)
            d.vector(p, "m_OffsetMax", size)
    if size * speed != 1 or speed != 1:
        for kind, (numbers, vectors) in _SPEEDS.items():
            for p in d.of(kind):
                for n in numbers:
                    d.number(p, n, size * speed)
                for n in vectors:
                    d.vector(p, n, size * speed)
        for p in d.of("C_OP_BasicMovement"):
            d.vector(p, "m_Gravity", size * speed * speed)
    if speed != 1:
        for p in _fields(d, "1"):
            if "SCALE" not in p.text("m_nSetMethod"):
                d.number(p, "m_InputValue", 1 / speed)
        d.plain(s, "m_flConstantLifespan", 1 / speed)
        for p in _fields(d, "5"):
            if "SCALE" not in p.text("m_nSetMethod"):
                d.number(p, "m_InputValue", speed)
        for p in d.of("C_OP_InstantaneousEmitter", "C_OP_ContinuousEmitter"):
            d.number(p, "m_flStartTime", 1 / speed)
            d.number(p, "m_flEmissionDuration", 1 / speed)
        for p in d.of("C_OP_StopAfterCPDuration"):
            d.number(p, "m_flDuration", 1 / speed)
        for p in d.of("C_OP_EndCapTimedDecay"):
            d.plain(p, "m_flDecayTime", 1 / speed)
        for p in d.of(*_DRAWN):
            d.number(p, "m_flTextureVScrollRate", speed)
            if "m_nAnimationType" not in p.vals:
                d.plain(p, "m_flAnimationRate", speed)
        if kids := s.kid("m_Children"):
            for k in kids.kids:
                d.plain(k, "m_flDelay", 1 / speed)
    if speed * amount != 1:
        for p in d.of("C_OP_ContinuousEmitter"):
            d.number(p, "m_flEmitRate", speed * amount, 100.0)
    if amount != 1:
        for p in d.of("C_OP_InstantaneousEmitter"):
            b = p.kid("m_nParticlesToEmit")
            one = b is not None and b.text("m_nType") == '"PF_TYPE_LITERAL"' and float(b.text("m_flLiteralValue", "0")) <= 1
            if not one:
                d.number(p, "m_nParticlesToEmit", amount, 100.0, least=1.0)
        for p in d.of("C_INIT_RingWave"):
            d.number(p, "m_flParticlesPerOrbit", amount)
        if amount > 1:
            was = float(s.text("m_nMaxParticles", "1000"))
            d.set(s, "m_nMaxParticles", round(max(was, min(5000, was * amount))))
    return d.done()
