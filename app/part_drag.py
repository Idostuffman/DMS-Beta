"""The part panel's hands: dragging, turning and sizing in the 3D view, and what lies under the mouse."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

import part_edit
import surface_print
from app.part_base import FLASH, PLAIN, angles, around, merged


class DragPart:
    def _target(self) -> dict[str, Any]:
        """What the sliders and the mouse move: the user's model where there is one, or the part below it."""
        m = self.part.get("model")
        return m if m and not (m.get("add") and self.what.current() == "part" and not self._worn()) else self.part

    def _placed(self, which: tuple[str, int]) -> None:
        if not self.part:
            return
        key, i = which
        box, v = self._target(), self.place[which].value()
        now = [float(x) for x in box.get(key) or [PLAIN[key]] * 3]
        if i == 3:
            now = [round(x * v / max(float(np.prod(now)) ** (1 / 3), 1e-6), 4) for x in now]
        else:
            now[i] = v
        box[key] = now
        self._live()
        for (k, j), s in self.place.items():
            if k == "size" == key and j != i:
                s.setValue(float(np.prod(now)) ** (1 / 3) if j == 3 else now[j])

    def _mine(self, at: dict[str, Any]) -> bool:
        if not self.part:
            return False
        if at["key"].startswith("model:"):
            return at["key"][6:] == self.part["id"]
        return at["key"] in self.sel and bool(self.sel[at["key"]][at["face"]])

    def _grab(self, at: dict[str, Any]) -> str:
        if not self.look or not at["key"]:
            return ""
        if self.brush.current() and self.part:
            return "" if at["key"].startswith("model:") else "brush"
        if not self._mine(at):
            return ""
        if self.tool.current() and not self.part.get("hide"):
            return self.tool.current()
        if self.ptool.current() and self._now() and not self.part.get("hide"):
            return f"print_{self.ptool.current()}"
        return "picture" if self._print_at(at) >= 0 else ""

    def _print_at(self, at: dict[str, Any]) -> int:
        """The picture of the open part that lies under the mouse."""
        if at["key"].startswith("model:"):
            return -1
        point = self._rest_point(at)
        prints = self.part.get("prints") or []
        order = [self.prints.currentRow(), *reversed(range(len(prints)))]
        for i in order:
            if not 0 <= i < len(prints) or not prints[i].get("on", True):
                continue
            q = prints[i]
            right, up, n = surface_print.basis(q)
            d = point[0] - surface_print.spot(q)
            sx, sy, sz = (max(0.01, float(x)) for x in (q.get("size") or (1, 1, 1)))
            w = float(q.get("width") or 6) * sy
            h = float(q.get("width") or 6) * self._aspect(q["file"]) * float(q.get("tall") or 1) * sz
            if abs(d @ right) < w / 2 and abs(d @ up) < h / 2 and point[1] @ n > 0:
                return i
        return -1

    def _aspect(self, file: str) -> float:
        try:
            im = self.look.import_picture(file, 1024)
        except (RuntimeError, OSError):
            return 1.0
        return im.height / im.width

    def _rest_point(self, at: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
        """Point and normal on the original, also when the part was moved: pictures are kept there."""
        got = self._moved_by()
        if not got:
            return at["point"], at["normal"]
        m, off = got
        n = m.T @ at["normal"]
        return np.linalg.inv(m) @ (at["point"] - off), n / max(np.linalg.norm(n), 1e-9)

    def _moved_by(self) -> tuple[np.ndarray, np.ndarray] | None:
        """How the open part is moved in what is on screen; the original never is."""
        if not self.part or self.win.preview.compare.current() == "original":
            return None
        return part_edit.matrix(self.part, part_edit.middle(self.pieces.points(self.sel)))

    def _began(self, at: dict[str, Any]) -> None:
        self._finish()
        tool = self.vp.tool
        at["turned"] = self.win.preview.turned(at)
        d = self._drag = {"tool": tool, "at": at, "moved": False}
        if tool == "brush":
            d["sel"] = {k: m.copy() for k, m in self.sel.items()}
            self._brush(at)
        elif tool == "picture":
            i = self._print_at(at)
            self.prints.setCurrentRow(i)
            q = self.part["prints"][i]
            c, _n = self._spot(surface_print.spot(q), surface_print.basis(q)[2])
            seen = self._seen_at(c, at)
            d.update(i=i, off=(seen[0] - self.vp._press.x(), seen[1] - self.vp._press.y()) if seen else (0.0, 0.0))
        elif tool in ("print_move", "print_turn", "print_size"):
            i = self.prints.currentRow()
            q = self.part["prints"][i]
            eye, view, _p = self.vp._compute_camera_matrices()
            far = abs(float(view[2, :3] @ (at["world"] - eye)))
            world_inch = 2 * far * math.tan(math.radians(self.vp.fov_deg) / 2) / max(1, self.vp.height())
            got = self._moved_by()
            wmat = np.asarray(at["turned"]) @ (got[0] if got else np.eye(3))
            inv_w = np.linalg.inv(wmat)
            u, _, vt = np.linalg.svd(wmat)
            back = (u @ vt).T
            d.update(
                i=i,
                m_right=inv_w @ view[0, :3] * world_inch,
                m_up=inv_w @ view[1, :3] * world_inch,
                right=back @ view[0, :3],
                up=back @ view[1, :3],
                start={"move": list(q.get("move") or [0.0, 0.0, 0.0]),
                       "rot": list(q.get("rot") or [0.0, 0.0, 0.0]),
                       "size": list(q.get("size") or [1.0, 1.0, 1.0])},
            )
        else:
            if (self.part.get("model") or {}).get("add"):
                self.what.setCurrent("model" if at["key"].startswith("model:") else "part")
                self._show_place()
            eye, view, _p = self.vp._compute_camera_matrices()
            far = abs(float(view[2, :3] @ (at["world"] - eye)))
            shown = np.asarray(at["turned"])
            size = max(1e-6, float(np.cbrt(np.linalg.det(shown))))
            back = (shown / size).T
            box = self._target()
            d.update(right=back @ view[0, :3], up=back @ view[1, :3], start={k: list(box.get(k) or [PLAIN[k]] * 3) for k in PLAIN},
                     inch=2 * far * math.tan(math.radians(self.vp.fov_deg) / 2) / max(1, self.vp.height()) / size)

    def _seen_at(self, point: np.ndarray, at: dict[str, Any]) -> tuple[float, float, float] | None:
        """Where on the screen a point of the original near the clicked one is now."""
        here, _n = self._rest_point(at)
        got = self._moved_by()
        d = point - here
        d = got[0] @ d if got else d
        return self.vp.project_point(at["world"] + np.asarray(at["turned"]) @ d)

    def _moved(self, at: dict[str, Any] | None, dx: float, dy: float) -> None:
        d = self._drag
        if not d or not self.part:
            return
        if not d["moved"] and math.hypot(dx, dy) < 4 and d["tool"] != "brush":
            return
        d["moved"] = True
        if d["tool"] == "brush":
            if at and not at["key"].startswith("model:"):
                self._brush(at)
            return
        if d["tool"] == "picture":
            to = self.vp.look_at(self.vp._press.x() + dx + d["off"][0], self.vp._press.y() + dy + d["off"][1])
            if to and to["key"] in self.sel and self.sel[to["key"]][to["face"]]:
                self._lay(d["i"], *self._rest_point(to))
            return
        if d["tool"] in ("print_move", "print_turn", "print_size"):
            q, start = self.part["prints"][d["i"]], d["start"]
            if d["tool"] == "print_move":
                q["move"] = [round(float(x), 2) for x in np.asarray(start["move"], float) + d["m_right"] * dx - d["m_up"] * dy]
            elif d["tool"] == "print_turn":
                q["rot"] = angles(around(d["up"], 0.5 * dx) @ around(d["right"], 0.5 * dy) @ part_edit.turned(start["rot"]))
            else:
                k = math.exp((dx - dy) * 0.006)
                q["size"] = [round(min(4.0, max(0.1, x * k)), 4) for x in start["size"]]
            self._live()
            self._show_print()
            return
        box, start = self._target(), d["start"]
        if d["tool"] == "move":
            box["move"] = [round(float(x), 2) for x in np.asarray(start["move"], float) + (d["right"] * dx - d["up"] * dy) * d["inch"]]
        elif d["tool"] == "turn":
            box["turn"] = angles(around(d["up"], 0.5 * dx) @ around(d["right"], 0.5 * dy) @ part_edit.turned(start["turn"]))
        else:
            k = math.exp((dx - dy) * 0.006)
            box["size"] = [round(min(4.0, max(0.1, x * k)), 4) for x in start["size"]]
        self._live()
        self._show_place()

    def _show_place(self) -> None:
        box = self._target()
        for (key, i), s in self.place.items():
            v = box.get(key) or [PLAIN[key]] * 3
            s.setValue(float(np.prod(v)) ** (1 / 3) if i == 3 else v[i])

    def _ended(self) -> None:
        d, self._drag = self._drag, None
        if not d or not self.part:
            return
        if d["tool"] == "brush":
            sel, self.sel = self.sel, d["sel"]
            self._guard(self._reshape, {k: m for k, m in sel.items() if m.any()})
        elif d["moved"]:
            self._commit()

    def _sized(self, step: float, turn: bool) -> None:
        if not self.part or self.part.get("hide"):
            return
        i = self.prints.currentRow()
        if 0 <= i < len(self.part.get("prints") or []):
            q = self.part["prints"][i]
            if turn:
                self._print_live(turn=((q.get("turn") or 0) + 5 * step + 180) % 360 - 180)
            else:
                self._print_live(width=round(min(80.0, max(0.5, (q.get("width") or 6) * 1.06 ** step)), 2))
            self._show_print()
        elif not turn:
            box = self._target()
            box["size"] = [round(min(4.0, max(0.1, x * 1.04 ** step)), 4) for x in box.get("size") or [1, 1, 1]]
            self._live()
            self._show_place()
        else:
            return
        self._later.start()

    def _near(self, at: dict[str, Any]) -> np.ndarray:
        r = self.pieces.regions[at["key"]]
        m = ((r.center - self._rest_or(at)) ** 2).sum(axis=1) < self.brush_size.value() ** 2
        m &= r.normal @ r.normal[at["face"]] > -0.2
        m[at["face"]] = True
        return m

    def _rest_or(self, at: dict[str, Any]) -> np.ndarray:
        return self._rest_point(at)[0] if self._mine(at) else at["point"]

    def _brush(self, at: dict[str, Any]) -> None:
        self.sel = merged(self.sel, {at["key"]: self._near(at)}, self.brush.current() == "add")
        self.vp.outline = self.sel
        self.vp.marks = [(self.sel, (*FLASH[:3], 0.25))]
        self.vp.update()

    def _skin(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(centres, normals, areas) of the open part's triangles."""
        if self._surface is None:
            r = [(self.pieces.regions[k], m) for k, m in self.sel.items()]
            self._surface = tuple(np.concatenate([getattr(x, a)[m] for x, m in r]) for a in ("center", "normal", "area"))
        return self._surface

    def _spot(self, point: np.ndarray, normal: np.ndarray, reach: float = 2.5) -> tuple[np.ndarray, np.ndarray]:
        """The point, and the way the surface faces around it on the whole: one fold must not tilt the picture."""
        c, n, a = self._skin()
        near = (((c - point) ** 2).sum(axis=1) < reach ** 2) & (n @ normal > 0.2)
        out = (n[near] * a[near, None]).sum(axis=0) if near.any() else normal
        return point, out / max(np.linalg.norm(out), 1e-9)

    def _in_view(self, tries: int = 40) -> list[dict[str, Any]]:
        """Places of the open part that can be seen now, in the pose on screen and not behind an arm; first the one that was clicked."""
        vp, faces, mid, size = self.vp, [], [], []
        if self.win.preview.compare.current() == "original" or not vp.shown:
            return []
        eye, view, proj = vp._compute_camera_matrices()
        for p, (v, _n) in zip(vp.shown.primitives, vp._instance_buffers["hero"]):
            if p.key not in self.sel:
                continue
            f = np.arange(len(p.indices) // 3) if p.faces is None else np.asarray(p.faces)
            on = self.sel[p.key][f]
            t = v[p.indices.reshape(-1, 3)[on]].astype(float)
            way = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            c = t.mean(axis=1)
            facing = np.einsum("ij,ij->i", way, eye - c)
            facing = np.abs(facing) if p.both_sides else facing
            faces += [(p.key, int(i)) for i in f[on]]
            mid.append(c)
            size.append(np.maximum(facing, 0) / np.maximum(np.linalg.norm(eye - c, axis=1), 1e-6))
        if not faces:
            return []
        mid, size = np.concatenate(mid), np.concatenate(size)
        clip = np.c_[mid, np.ones(len(mid))] @ (proj @ view).T
        at = clip[:, :2] / np.maximum(clip[:, 3:], 1e-6)
        size[(clip[:, 3] < 1e-5) | (np.abs(at) > 0.98).any(axis=1)] = 0
        if not size.any():
            return []
        pick = np.random.default_rng(0).choice(len(size), min(tries, int((size > 0).sum())), replace=False, p=size / size.sum())
        first = faces.index(self.at) if self.at in faces and size[faces.index(self.at)] > 0 else -1
        out = []
        for i in ([first] if first >= 0 else []) + pick.tolist():
            h = vp.look_at((at[i, 0] + 1) / 2 * vp.width(), (1 - at[i, 1]) / 2 * vp.height())
            if h and h["key"] and self._mine(h):
                out.append({**h, "clicked": i == first})
                if i == first:
                    break
        return out

    def _middle(self) -> tuple[np.ndarray, np.ndarray]:
        """The place for a picture when none was pointed at: the middle of the side that is looked at."""
        c, n, a = self._skin()
        if seen := self._in_view():
            rest = np.array([self._rest_point(h)[0] for h in seen])
            to = rest[0] if seen[0]["clicked"] else rest[np.linalg.norm(rest[:, None] - rest[None], axis=2).sum(axis=1).argmin()]
            return self._rest_point(seen[int(((rest - to) ** 2).sum(axis=1).argmin())])
        eye = self.vp._eye_pos() - self.vp.target
        eye = eye * [1, 1, 0.2]
        eye /= max(np.linalg.norm(eye), 1e-9)
        for way in (eye, -eye, None):
            on = n @ way > 0.45 if way is not None else np.ones(len(c), bool)
            if a[on].sum() > 0.12 * a.sum():
                break
        mid = (c[on] * a[on, None]).sum(axis=0) / a[on].sum()
        i = np.nonzero(on)[0][((c[on] - mid) ** 2).sum(axis=1).argmin()]
        return c[i], n[i]
