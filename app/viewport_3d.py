"""SFM-style primary viewport: pickable rig, rotate / IK-drag manipulators, pinned feet, work and scene cameras."""

from __future__ import annotations

import math

import numpy as np
from OpenGL import GL
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget

from app import posing
from app.channels import bone_label
from app.icons import get_icon
from app.scene_graph import (
    LIGHTING_PRESETS,
    EvaluatedObject,
    SceneDocument,
    mat4_to_trs,
)
from app.theme import C
from app.universal_glb import LoadedAsset
from tools import anim_core, rig_engine


def _perspective(fovy_deg: float, aspect: float, znear: float, zfar: float) -> np.ndarray:
    f = 1.0 / math.tan(math.radians(fovy_deg) * 0.5)
    m = np.zeros((4, 4), dtype=np.float64)
    m[0, 0] = f / max(aspect, 1e-5)
    m[1, 1] = f
    m[2, 2] = (zfar + znear) / (znear - zfar)
    m[2, 3] = (2.0 * zfar * znear) / (znear - zfar)
    m[3, 2] = -1.0
    return m


def _look_at(eye: np.ndarray, target: np.ndarray, up: np.ndarray) -> np.ndarray:
    f = target - eye
    f /= max(float(np.linalg.norm(f)), 1e-8)
    s = np.cross(f, up)
    sn = float(np.linalg.norm(s))
    s = (s / sn) if sn >= 1e-6 else np.array([1.0, 0.0, 0.0])
    u = np.cross(s, f)
    m = np.eye(4, dtype=np.float64)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[0, 3] = -float(np.dot(s, eye))
    m[1, 3] = -float(np.dot(u, eye))
    m[2, 3] = float(np.dot(f, eye))
    return m


def _point_to_seg_dist2d(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    px, py = p
    ax, ay = a
    bx, by = b
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    l2 = vx * vx + vy * vy
    if l2 < 1e-6:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, (wx * vx + wy * vy) / l2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _make_octahedron_verts() -> np.ndarray:
    r = 0.12
    mid = 0.22
    p0 = np.array([0.0, 0.0, 0.0], dtype=np.float32)
    p1 = np.array([0.0, 0.0, 1.0], dtype=np.float32)
    ring = [
        np.array([r, 0.0, mid], dtype=np.float32),
        np.array([0.0, r, mid], dtype=np.float32),
        np.array([-r, 0.0, mid], dtype=np.float32),
        np.array([0.0, -r, mid], dtype=np.float32),
    ]
    tris = []
    for i in range(4):
        j = (i + 1) % 4
        tris.extend([p0, ring[j], ring[i], p1, ring[i], ring[j]])
    return np.asarray(tris, dtype=np.float32)


class _ViewportOverlay(QWidget):
    """Minimal translucent status badge, live 3D axis triad, & subtle key hints."""

    def __init__(self, parent: "Viewport3D") -> None:
        super().__init__(parent)
        self.vp = parent
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    @staticmethod
    def _shadow_text(p: QPainter, x: float, y: float, text: str, color: QColor) -> None:
        p.setPen(QColor(0, 0, 0, 190))
        p.drawText(QPointF(x + 1, y + 1), text)
        p.setPen(color)
        p.drawText(QPointF(x, y), text)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()

        vp = self.vp
        eo = vp.eval_objects.get(vp.selected_uid or "")
        parts = [eo.obj.name if eo else "Nothing selected"]
        if vp.edit_mode == "pose" and vp.selected_bones:
            parts.append(bone_label(vp.selected_bone) if len(vp.selected_bones) == 1 else f"{len(vp.selected_bones)} controls")
        if vp.use_scene_camera:
            parts.append("Scene Camera")
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        self._shadow_text(p, 12, 22, "  ·  ".join(parts), QColor(C["text"]))
        p.setFont(QFont("Segoe UI", 9))
        if vp.hud_unkeyed:
            self._shadow_text(p, 12, 40, "Pose not keyed yet: press I to keep it", QColor(C["accent"]))
        if vp.hover_bone and vp.hover_bone not in vp.selected_bones and vp._mouse_mode is None:
            pos = vp._last_pos
            self._shadow_text(p, pos.x() + 14, pos.y() - 6, bone_label(vp.hover_bone), QColor("#ffffff"))
        if vp.hud_autokey:
            self._shadow_text(p, w - 84, 22, "● Auto Key", QColor("#ff8a80"))


        cx, cy = float(w - 44), float(h - 44)
        rad = 24.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 22, 26, 140))
        p.drawEllipse(QPointF(cx, cy), rad + 9, rad + 9)

        rmat = self.vp._view_mat[:3, :3]
        axes = [
            ("X", np.array([1.0, 0.0, 0.0]), QColor("#e05252")),
            ("Y", np.array([0.0, 1.0, 0.0]), QColor("#56c264")),
            ("Z", np.array([0.0, 0.0, 1.0]), QColor("#528ce0")),
        ]
        projected = []
        for lbl, vec, col in axes:
            v_cam = rmat @ vec
            sx = cx + float(v_cam[0]) * rad
            sy = cy - float(v_cam[1]) * rad
            projected.append((float(v_cam[2]), lbl, sx, sy, col))
        projected.sort(key=lambda t: t[0])

        self.vp._triad_hits.clear()
        p.setFont(QFont("Segoe UI", 7.5, QFont.Weight.Bold))
        for _z, lbl, sx, sy, col in projected:
            p.setPen(QPen(col, 1.8))
            p.drawLine(QPointF(cx, cy), QPointF(sx, sy))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(sx, sy), 7.5, 7.5)
            p.setPen(QColor("#111317"))
            p.drawText(QRectF(sx - 7.5, sy - 7.5, 15, 15), Qt.AlignmentFlag.AlignCenter, lbl)
            self.vp._triad_hits[lbl] = (sx, sy)

        p.setFont(QFont("Segoe UI", 8))
        self._shadow_text(p, 12, h - 10, "Alt+drag or middle drag: orbit  ·  Right drag: pan  ·  Wheel: zoom  ·  W move  E rotate  ·  Ctrl+click: add to selection", QColor(190, 195, 200, 170))
        p.end()


class Viewport3D(QOpenGLWidget):
    object_selected = Signal(str)
    bone_selected = Signal(str, bool)
    edit_started = Signal(str)
    object_transformed = Signal(str, list, list, list)
    pose_edited = Signal(str, dict)
    edit_finished = Signal()
    scene_camera_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scene: SceneDocument | None = None
        self.loaded_assets: dict[str, LoadedAsset] = {}
        self.eval_objects: dict[str, EvaluatedObject] = {}
        self._instance_buffers: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
        self._dirty_uids: set[str] = set()


        self.target = np.array([0.0, 0.0, 58.0], dtype=np.float64)
        self.yaw_deg = 22.0
        self.pitch_deg = 10.0
        self.farthest = 550.0
        self.distance = 182.0
        self.fov_deg = 38.0
        self.use_scene_camera: bool = False


        self.edit_mode: str = "pose"
        self.gizmo_mode: str = "rotate"
        self.coord_space: str = "local"
        self.shading_mode: str = "material"
        self.show_overlays: bool = True
        self.show_bones: bool = True
        self.xray_bones: bool = True
        self.show_fingers: bool = False
        self.show_onion_skin: bool = False
        self.show_scene_helpers: bool = False
        self.selected_uid: str | None = None
        self.selected_bones: list[str] = []
        self.hover_bone: str | None = None
        self.pins: set[str] = set()
        self.playing: bool = False
        self.onion_poses: dict[str, tuple[np.ndarray | None, np.ndarray | None]] = {}

        self.hud_frame: int = 0
        self.hud_total_frames: int = 72
        self.hud_fps: int = 30
        self.hud_autokey: bool = False
        self.hud_unkeyed: bool = False

        self._view_mat = np.eye(4, dtype=np.float64)
        self._proj_mat = np.eye(4, dtype=np.float64)
        self._oct_v = _make_octahedron_verts()
        self._bone_child_maps: dict[str, dict[int, int]] = {}
        self._triad_hits: dict[str, tuple[float, float]] = {}
        self._pbr_prog: int | None = None
        self._pbr_loc: dict[str, int] = {}


        self._mouse_mode: str | None = None
        self._last_pos = QPoint()
        self._drag_start_pos = QPoint()
        self._hover_axis: int | None = None
        self._drag_axis: int | None = None
        self._drag_world_axis = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        self._drag_start_pose: tuple[list[float], dict[str, list[float]]] = ([0.0, 0.0, 0.0], {})
        self._drag_start_point = np.zeros(3)
        self._pending_drag: str | None = None
        self._drag_start_obj_world = np.eye(4, dtype=np.float64)
        self._drag_start_anchor_inv = np.eye(4, dtype=np.float64)
        self._drag_start_scale = [1.0, 1.0, 1.0]
        self._drag_prev_angle = 0.0
        self._drag_accum_angle = 0.0

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.overlay = _ViewportOverlay(self)
        self.overlay.setGeometry(self.rect())

    @property
    def selected_bone(self) -> str:
        return self.selected_bones[-1] if self.selected_bones else ""

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.overlay.setGeometry(self.rect())

    def set_scene_state(
        self,
        scene: SceneDocument,
        loaded_assets: dict[str, LoadedAsset],
        eval_objects: dict[str, EvaluatedObject],
        selected_uid: str | None,
        selected_bones: list[str],
    ) -> None:
        self.scene = scene
        self.loaded_assets = loaded_assets
        self.eval_objects = eval_objects
        self.selected_uid = selected_uid
        self.selected_bones = list(selected_bones)
        self._dirty_uids = set(eval_objects.keys())
        self.update()
        self.overlay.update()

    def set_scene_camera(self, on: bool) -> None:
        if on != self.use_scene_camera:
            self.use_scene_camera = on
            self.scene_camera_changed.emit(on)
        self.update()
        self.overlay.update()

    def set_view_preset(self, preset: str) -> None:
        self.set_scene_camera(False)
        if preset == "front":
            self.yaw_deg, self.pitch_deg = 0.0, 6.0
        elif preset == "right":
            self.yaw_deg, self.pitch_deg = -90.0, 6.0
        elif preset == "left":
            self.yaw_deg, self.pitch_deg = 90.0, 6.0
        elif preset == "back":
            self.yaw_deg, self.pitch_deg = 180.0, 6.0
        elif preset == "top":
            self.yaw_deg, self.pitch_deg = 0.0, 85.0
        elif preset == "persp":
            self.yaw_deg, self.pitch_deg = 22.0, 10.0
        elif preset == "frame":
            eo = self.eval_objects.get(self.selected_uid or "")
            asset = self.loaded_assets.get(eo.obj.asset_vpk_path) if eo else None
            if eo and asset:
                p = eo.world_mat[:3, 3]
                h = max(24.0, float(asset.bbox_max[2] - max(0.0, float(asset.bbox_min[2]))))
                self.target = np.array([p[0], p[1], p[2] + h * 0.50], dtype=np.float64)
                self.distance = max(125.0, min(260.0, h * 1.58))
            else:
                self.target = np.array([0.0, 0.0, 58.0], dtype=np.float64)
                self.distance = 182.0
            self.yaw_deg, self.pitch_deg = 22.0, 10.0
        self.update()
        self.overlay.update()

    def _eye_pos(self) -> np.ndarray:
        if self.use_scene_camera and self.scene and self.scene.active_camera_uid in self.eval_objects:
            ce = self.eval_objects[self.scene.active_camera_uid]
            return ce.world_mat[:3, 3].astype(np.float64)
        yaw = math.radians(self.yaw_deg)
        pitch = math.radians(self.pitch_deg)
        return self.target + np.array([
            self.distance * math.cos(pitch) * math.cos(yaw),
            self.distance * math.cos(pitch) * math.sin(yaw),
            self.distance * math.sin(pitch),
        ], dtype=np.float64)

    def _compute_camera_matrices(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        w, h = max(1, self.width()), max(1, self.height())
        if self.use_scene_camera and self.scene and self.scene.active_camera_uid in self.eval_objects:
            ce = self.eval_objects[self.scene.active_camera_uid]
            eye = ce.world_mat[:3, 3].astype(np.float64)
            fwd = ce.world_mat[:3, 0].astype(np.float64); fwd /= max(float(np.linalg.norm(fwd)), 1e-8)
            up = ce.world_mat[:3, 2].astype(np.float64); up /= max(float(np.linalg.norm(up)), 1e-8)
            return eye, _look_at(eye, eye + fwd * 100.0, up), _perspective(ce.obj.camera_fov, w / float(h), 1.0, 2500.0)
        eye = self._eye_pos()
        return eye, _look_at(eye, self.target, np.array([0.0, 0.0, 1.0])), _perspective(self.fov_deg, w / float(h), self.farthest / 550, self.farthest / 550 * 2500)

    def project_point(self, p3: np.ndarray | list[float]) -> tuple[float, float, float] | None:
        v = np.array([float(p3[0]), float(p3[1]), float(p3[2]), 1.0], dtype=np.float64)
        clip = self._proj_mat @ (self._view_mat @ v)
        if clip[3] <= 1e-5:
            return None
        ndc = clip[:3] / clip[3]
        return (ndc[0] * 0.5 + 0.5) * self.width(), (1.0 - (ndc[1] * 0.5 + 0.5)) * self.height(), float(ndc[2])


    def initializeGL(self) -> None:  # noqa: N802
        GL.glClearColor(0.11, 0.12, 0.14, 1.0)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_NORMALIZE)
        GL.glEnable(GL.GL_LINE_SMOOTH)
        GL.glShadeModel(GL.GL_SMOOTH)
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_LIGHT0)
        GL.glEnable(GL.GL_LIGHT1)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)

    def resizeGL(self, w: int, h: int) -> None:  # noqa: N802
        dpr = self.devicePixelRatioF()
        GL.glViewport(0, 0, max(1, int(w * dpr)), max(1, int(h * dpr)))

    def paintGL(self) -> None:  # noqa: N802
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        self._draw_background_gradient()

        _, self._view_mat, self._proj_mat = self._compute_camera_matrices()
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixf(self._proj_mat.T.astype(np.float32))
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadMatrixf(self._view_mat.T.astype(np.float32))
        self._setup_lighting()

        self._draw_floor_and_grid()
        self._draw_scene_objects()

        if self.show_overlays:
            if self.show_onion_skin and self.edit_mode == "pose" and self.selected_uid in self.onion_poses:
                prev_p, next_p = self.onion_poses[self.selected_uid]
                eo = self.eval_objects.get(self.selected_uid)
                asset = self.loaded_assets.get(eo.obj.asset_vpk_path) if eo else None
                if asset and prev_p is not None:
                    self._draw_onion_lines(asset, prev_p, (0.25, 0.78, 0.95, 0.42))
                if asset and next_p is not None:
                    self._draw_onion_lines(asset, next_p, (0.30, 0.92, 0.55, 0.42))

            if self._bones_shown():
                self._draw_active_character_bones()

            self._draw_light_and_camera_gizmos()
            if self.gizmo_mode != "select" and not self.playing:
                self._draw_active_gizmo()

    def _draw_background_gradient(self) -> None:
        env = self.scene.environment if self.scene else None
        top = env.bg_top if env else [0.14, 0.16, 0.20]
        bot = env.bg_bottom if env else [0.08, 0.09, 0.11]
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glMatrixMode(GL.GL_PROJECTION); GL.glLoadIdentity()
        GL.glMatrixMode(GL.GL_MODELVIEW); GL.glLoadIdentity()
        GL.glBegin(GL.GL_QUADS)
        GL.glColor3f(*bot); GL.glVertex2f(-1.0, -1.0); GL.glVertex2f(1.0, -1.0)
        GL.glColor3f(*top); GL.glVertex2f(1.0, 1.0); GL.glVertex2f(-1.0, 1.0)
        GL.glEnd()
        GL.glEnable(GL.GL_DEPTH_TEST)

    def _setup_lighting(self) -> None:
        env = self.scene.environment if self.scene else None
        lp = LIGHTING_PRESETS.get(env.lighting_preset if env else "3-Point Studio", LIGHTING_PRESETS["3-Point Studio"])
        amb = env.ambient_intensity if env else lp["ambient"]
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, [amb, amb, amb + 0.02, 1.0])

        scene_lights = [eo for eo in self.eval_objects.values() if eo.visible and eo.obj.obj_type == "light"]
        for li in range(4):
            gl_l = getattr(GL, f"GL_LIGHT{li}")
            if li < len(scene_lights):
                le = scene_lights[li]
                pos = le.world_mat[:3, 3]
                inten = max(0.0, le.obj.light_intensity)
                col = [c * inten for c in le.obj.light_color]
                GL.glEnable(gl_l)
                GL.glLightfv(gl_l, GL.GL_POSITION, [float(pos[0]), float(pos[1]), float(pos[2]), 1.0])
                GL.glLightfv(gl_l, GL.GL_DIFFUSE, [col[0], col[1], col[2], 1.0])
                GL.glLightfv(gl_l, GL.GL_SPECULAR, [col[0] * 0.35, col[1] * 0.35, col[2] * 0.35, 1.0])
            elif li == 0:
                GL.glEnable(gl_l)
                GL.glLightfv(gl_l, GL.GL_POSITION, [140.0, -90.0, 210.0, 1.0])
                GL.glLightfv(gl_l, GL.GL_DIFFUSE, [*lp["key"], 1.0])
            elif li == 1:
                GL.glEnable(gl_l)
                GL.glLightfv(gl_l, GL.GL_POSITION, [-150.0, 110.0, 120.0, 1.0])
                GL.glLightfv(gl_l, GL.GL_DIFFUSE, [*lp["rim"], 1.0])
            else:
                GL.glDisable(gl_l)

    def _draw_floor_and_grid(self) -> None:
        env = self.scene.environment if self.scene else None
        if env and env.show_floor:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glColor3f(*env.floor_color)
            GL.glBegin(GL.GL_QUADS)
            e = 220.0
            GL.glVertex3f(-e, -e, -0.05); GL.glVertex3f(e, -e, -0.05)
            GL.glVertex3f(e, e, -0.05); GL.glVertex3f(-e, e, -0.05)
            GL.glEnd()

        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDisable(GL.GL_LIGHTING)

        if self.show_overlays and (not env or env.show_grid):
            GL.glLineWidth(1.0)
            GL.glBegin(GL.GL_LINES)
            extent = 180
            step = 15
            for v in range(-extent, extent + 1, step):
                if v == 0:
                    continue
                alpha = max(0.03, 0.24 * (1.0 - abs(v) / float(extent + 20)))
                major = (v % 45 == 0)
                c = 0.36 if major else 0.27
                GL.glColor4f(c, c + 0.02, c + 0.04, alpha)
                GL.glVertex3f(float(v), float(-extent), 0.0); GL.glVertex3f(float(v), float(extent), 0.0)
                GL.glVertex3f(float(-extent), float(v), 0.0); GL.glVertex3f(float(extent), float(v), 0.0)
            GL.glColor4f(0.62, 0.26, 0.26, 0.45); GL.glVertex3f(-float(extent), 0.0, 0.02); GL.glVertex3f(float(extent), 0.0, 0.02)
            GL.glColor4f(0.26, 0.58, 0.30, 0.45); GL.glVertex3f(0.0, -float(extent), 0.02); GL.glVertex3f(0.0, float(extent), 0.02)
            GL.glEnd()


        for eo in self.eval_objects.values():
            if not eo.visible or eo.obj.obj_type != "character":
                continue
            px, py = float(eo.world_mat[0, 3]), float(eo.world_mat[1, 3])
            GL.glBegin(GL.GL_TRIANGLE_FAN)
            GL.glColor4f(0.02, 0.02, 0.03, 0.38)
            GL.glVertex3f(px, py, 0.04)
            GL.glColor4f(0.02, 0.02, 0.03, 0.0)
            for s in range(25):
                a = (2.0 * math.pi * s) / 24.0
                GL.glVertex3f(px + 24.0 * math.cos(a), py + 24.0 * math.sin(a), 0.04)
            GL.glEnd()
        GL.glDisable(GL.GL_BLEND)

    @staticmethod
    def _set_blend(p: Any) -> None:
        kind = p.blend if p else "opaque"
        see_through = kind in ("blend", "add")
        (GL.glEnable if see_through else GL.glDisable)(GL.GL_BLEND)
        GL.glDepthMask(not see_through)
        if see_through:
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE if kind == "add" else GL.GL_ONE_MINUS_SRC_ALPHA)
        if kind == "mask":
            GL.glEnable(GL.GL_ALPHA_TEST)
            GL.glAlphaFunc(GL.GL_GEQUAL, max(0.01, p.cutoff))
        else:
            GL.glDisable(GL.GL_ALPHA_TEST)

    @staticmethod
    def _draw_glow(p: Any) -> None:
        """Add the part's own light on top of what was just drawn."""
        GL.glPushAttrib(GL.GL_ENABLE_BIT | GL.GL_DEPTH_BUFFER_BIT | GL.GL_COLOR_BUFFER_BIT | GL.GL_CURRENT_BIT)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE)
        GL.glDepthMask(False)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glColor4f(*p.glow, p.opacity)
        GL.glDrawElements(GL.GL_TRIANGLES, len(p.indices), GL.GL_UNSIGNED_INT, p.indices)
        GL.glPopAttrib()

    def _compile_pbr_shader(self) -> int:
        if self._pbr_prog is not None:
            return self._pbr_prog
        vsrc = """
        #version 120
        varying vec3 v_pos;
        varying vec3 v_nrm;
        varying vec2 v_uv;
        varying vec4 v_col;
        void main() {
            v_pos = (gl_ModelViewMatrix * gl_Vertex).xyz;
            v_nrm = normalize(gl_NormalMatrix * gl_Normal);
            v_uv = gl_MultiTexCoord0.xy;
            v_col = gl_Color;
            gl_Position = gl_ModelViewProjectionMatrix * gl_Vertex;
        }
        """
        fsrc = """
        #version 120
        varying vec3 v_pos;
        varying vec3 v_nrm;
        varying vec2 v_uv;
        varying vec4 v_col;
        uniform sampler2D u_base;
        uniform sampler2D u_normal;
        uniform sampler2D u_rough;
        uniform sampler2D u_metal;
        uniform sampler2D u_ao;
        uniform sampler2D u_glow;
        uniform int u_has_base, u_has_vcolor, u_has_normal, u_has_rough, u_has_metal, u_has_ao, u_has_glow;
        uniform int u_glass_mode;
        uniform int u_light_on[3];
        uniform vec4 u_base_color;
        uniform float u_rough_val, u_metal_val, u_opacity, u_alpha_cut, u_glow_strength;
        uniform float u_alpha_pow, u_si_scale, u_si_fresnel;
        uniform vec3 u_glow_flat, u_csb, u_si_tint;
        void main() {
            vec4 base = (u_has_base > 0 ? texture2D(u_base, v_uv) : vec4(1.0)) * u_base_color * (u_has_vcolor > 0 ? v_col : vec4(1.0));
            if (u_alpha_cut > 0.0 && base.a < u_alpha_cut) discard;
            if (u_glass_mode == 3) {
                float boost = u_si_scale > 0.0 ? u_si_scale : 1.0;
                gl_FragColor = vec4(clamp(base.rgb * boost, 0.0, 1.0), base.a * u_opacity);
                return;
            }
            vec3 N = normalize(v_nrm);
            if (!gl_FrontFacing) N = -N;
            if (u_has_normal > 0) {
                vec3 dp1 = dFdx(v_pos);
                vec3 dp2 = dFdy(v_pos);
                vec2 duv1 = dFdx(v_uv);
                vec2 duv2 = dFdy(v_uv);
                float det = duv1.x * duv2.y - duv2.x * duv1.y;
                if (abs(det) > 1e-8) {
                    vec3 T = normalize((dp1 * duv2.y - dp2 * duv1.y) / det);
                    vec3 B = normalize((-dp1 * duv2.x + dp2 * duv1.x) / det);
                    vec3 nts = texture2D(u_normal, v_uv).rgb * 2.0 - 1.0;
                    if (nts.z < 0.0) nts.z = sqrt(max(0.0, 1.0 - dot(nts.xy, nts.xy)));
                    N = normalize(T * nts.x + B * nts.y + N * max(nts.z, 0.01));
                }
            }
            float rough = clamp(u_has_rough > 0 ? texture2D(u_rough, v_uv).r : u_rough_val, 0.06, 1.0);
            float metal = clamp(u_has_metal > 0 ? texture2D(u_metal, v_uv).r : u_metal_val, 0.0, 1.0);
            float ao = u_has_ao > 0 ? texture2D(u_ao, v_uv).r : 1.0;
            vec3 V = normalize(-v_pos);
            float NdotV = max(dot(N, V), 0.001);
            vec3 F0 = mix(vec3(0.04), base.rgb, metal);
            vec3 F = F0 + (1.0 - F0) * pow(1.0 - NdotV, 5.0);
            vec3 diff_col = base.rgb * (1.0 - metal);
            float a = rough * rough;
            float a2 = a * a;
            float k = (rough + 1.0) * (rough + 1.0) * 0.125;
            float G1V = NdotV / (NdotV * (1.0 - k) + k);
            vec3 lit = gl_LightModel.ambient.rgb * base.rgb * mix(1.0, 0.55, metal) * ao;
            vec3 spec_sum = vec3(0.0);
            float wrap_max = 0.0;
            for (int i = 0; i < 3; i++) {
                if (u_light_on[i] == 0) continue;
                vec4 lp = gl_LightSource[i].position;
                vec3 L = lp.w == 0.0 ? normalize(lp.xyz) : normalize(lp.xyz - v_pos);
                float NdotL = max(dot(N, L), 0.0);
                float wrap_diff = clamp((dot(N, L) + 0.18) / 1.18, 0.0, 1.0);
                wrap_max = max(wrap_max, wrap_diff);
                vec3 H = normalize(L + V);
                float NdotH = max(dot(N, H), 0.0);
                float denom = NdotH * NdotH * (a2 - 1.0) + 1.0;
                float D = a2 / (3.14159265 * denom * denom + 1e-5);
                float G1L = max(NdotL, 0.001) / (max(NdotL, 0.001) * (1.0 - k) + k);
                vec3 spec = (D * G1V * G1L / (4.0 * NdotV * max(NdotL, 0.001) + 1e-4)) * F;
                vec3 lc = gl_LightSource[i].diffuse.rgb;
                spec_sum += lc * spec * NdotL;
                lit += lc * (diff_col * wrap_diff / 3.14159265 * 2.2 + spec * NdotL) * ao;
            }
            if (u_glass_mode == 1) {
                float luma = dot(base.rgb, vec3(0.299, 0.587, 0.114));
                vec3 goo = clamp(mix(vec3(luma), base.rgb, 1.85), 0.0, 1.0);
                goo = pow(goo, vec3(1.45));
                float fres = pow(1.0 - NdotV, 2.2);
                float si_fres = pow(1.0 - NdotV, max(u_si_fresnel, 3.0));
                vec3 rim_col = mix(goo * 1.4, u_si_tint, 0.25);
                vec3 lit_goo = goo * (0.48 + 0.52 * wrap_max) + rim_col * fres * 0.65
                             + rim_col * si_fres * (0.25 + u_si_scale * 0.45) + spec_sum * 0.85;
                float goo_a = clamp(mix(u_opacity * 0.88, 0.94, pow(1.0 - NdotV, 1.7)), 0.18, 0.95);
                gl_FragColor = vec4(clamp(lit_goo, 0.0, 1.0), goo_a);
                return;
            }
            if (u_glass_mode == 2) {
                float fres = pow(1.0 - NdotV, clamp(u_alpha_pow, 1.0, 4.0));
                vec3 tint = (dot(u_si_tint, u_si_tint) > 0.001) ? u_si_tint : vec3(0.92, 0.96, 1.0);
                vec3 glass_col = mix(base.rgb, tint, 0.72) * (0.25 + 0.95 * fres) + spec_sum * 1.1;
                float glass_a = clamp(base.a * (0.03 + 0.78 * fres) + max(spec_sum.r, max(spec_sum.g, spec_sum.b)) * 0.85, 0.0, 0.90);
                gl_FragColor = vec4(clamp(glass_col, 0.0, 1.0), glass_a);
                return;
            }
            vec3 R = reflect(-V, N);
            float rim = pow(1.0 - NdotV, 3.5) * (0.28 + 0.35 * max(N.y, 0.0));
            lit += ((1.0 - rough) * metal * F * (0.25 + 0.35 * max(R.y, 0.0)) + base.rgb * rim * 0.35) * ao;
            vec3 emissive = u_glow_flat + (u_has_glow > 0 ? texture2D(u_glow, v_uv).rgb * u_glow_strength : vec3(0.0));
            gl_FragColor = vec4(clamp(lit + emissive, 0.0, 1.0), base.a * u_opacity);
        }
        """
        try:
            vs = GL.glCreateShader(GL.GL_VERTEX_SHADER)
            GL.glShaderSource(vs, vsrc)
            GL.glCompileShader(vs)
            if not GL.glGetShaderiv(vs, GL.GL_COMPILE_STATUS):
                GL.glDeleteShader(vs)
                self._pbr_prog = 0
                return 0
            fs = GL.glCreateShader(GL.GL_FRAGMENT_SHADER)
            GL.glShaderSource(fs, fsrc)
            GL.glCompileShader(fs)
            if not GL.glGetShaderiv(fs, GL.GL_COMPILE_STATUS):
                GL.glDeleteShader(vs)
                GL.glDeleteShader(fs)
                self._pbr_prog = 0
                return 0
            prog = GL.glCreateProgram()
            GL.glAttachShader(prog, vs)
            GL.glAttachShader(prog, fs)
            GL.glLinkProgram(prog)
            GL.glDeleteShader(vs)
            GL.glDeleteShader(fs)
            if not GL.glGetProgramiv(prog, GL.GL_LINK_STATUS):
                GL.glDeleteProgram(prog)
                self._pbr_prog = 0
                return 0
            self._pbr_prog = int(prog)
            names = ("u_base", "u_normal", "u_rough", "u_metal", "u_ao", "u_glow",
                     "u_has_base", "u_has_vcolor", "u_has_normal", "u_has_rough", "u_has_metal", "u_has_ao", "u_has_glow",
                     "u_glass_mode", "u_alpha_pow", "u_si_scale", "u_si_fresnel", "u_csb", "u_si_tint",
                     "u_light_on[0]", "u_light_on[1]", "u_light_on[2]",
                     "u_base_color", "u_rough_val", "u_metal_val", "u_opacity", "u_alpha_cut", "u_glow_strength", "u_glow_flat")
            self._pbr_loc = {n: GL.glGetUniformLocation(self._pbr_prog, n) for n in names}
        except Exception:  # noqa: BLE001
            self._pbr_prog = 0
        return self._pbr_prog

    @staticmethod
    def _upload_extra_tex(p: Any, key: str, arr: np.ndarray) -> int:
        if key in p.gl_extra_tex:
            return p.gl_extra_tex[key]
        a = np.ascontiguousarray(arr, np.uint8)
        h, w = a.shape[:2]
        fmt = GL.GL_RGB if a.ndim == 3 and a.shape[2] >= 3 else GL.GL_LUMINANCE
        if a.ndim == 3 and a.shape[2] > 3:
            a = np.ascontiguousarray(a[..., :3], np.uint8)
        tid = int(GL.glGenTextures(1))
        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, fmt, w, h, 0, fmt, GL.GL_UNSIGNED_BYTE, a)
        p.gl_extra_tex[key] = tid
        return tid

    def _draw_scene_objects(self) -> None:
        GL.glEnable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_BLEND)
        is_wire = (self.shading_mode == "wireframe")
        is_solid = (self.shading_mode == "solid")
        GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_LINE if is_wire else GL.GL_FILL)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)

        for uid, eo in self.eval_objects.items():
            if not eo.visible or eo.obj.obj_type in ("light", "camera"):
                continue
            asset = self.loaded_assets.get(eo.obj.asset_vpk_path)
            if asset is None:
                continue
            bufs = self._instance_buffers.get(uid)
            if bufs is None or len(bufs) != len(asset.primitives):
                bufs = asset.create_instance_buffers()
                self._instance_buffers[uid] = bufs
                self._dirty_uids.add(uid)
            if uid in self._dirty_uids:
                asset.skin_into(eo.rig_local_w_mat, bufs, {p.submesh_key: eo.obj.submesh_visibility.get(p.submesh_key, p.shown) for p in asset.primitives})
                self._dirty_uids.discard(uid)

            GL.glPushMatrix()
            GL.glMultMatrixf(eo.world_mat.T.astype(np.float32))
            textured = self.shading_mode == "material"
            order = [i for i, p in enumerate(asset.primitives) if eo.obj.submesh_visibility.get(p.submesh_key, p.shown)]
            if textured:
                order.sort(key=lambda i: ("opaque", "mask", "blend", "add").index(asset.primitives[i].blend))
            GL.glFrontFace(GL.GL_CW if np.linalg.det(eo.world_mat[:3, :3]) < 0 else GL.GL_CCW)
            for idx in order:
                p = asset.primitives[idx]
                (GL.glDisable if p.both_sides else GL.glEnable)(GL.GL_CULL_FACE)
                self._set_blend(p if textured else None)
                if self.shading_mode == "material" and p.texture_rgba is not None and p.uvs is not None:
                    if p.gl_tex_id == 0:
                        wt, ht, rgba = p.texture_rgba
                        tid = int(GL.glGenTextures(1))
                        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
                        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
                        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, wt, ht, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba)
                        p.gl_tex_id = tid
                    GL.glEnable(GL.GL_TEXTURE_2D)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, p.gl_tex_id)
                    GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                    GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, p.uvs)
                    GL.glColor4f(*p.base_color[:3], p.opacity)
                    if p.vcolors is not None:
                        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
                        GL.glColorPointer(4, GL.GL_UNSIGNED_BYTE, 0, p.vcolors)
                else:
                    GL.glDisable(GL.GL_TEXTURE_2D)
                    GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                    if is_wire:
                        GL.glColor4f(0.45, 0.56, 0.72, 1.0)
                    elif is_solid:
                        GL.glColor4f(0.56, 0.59, 0.65, 1.0)
                    else:
                        GL.glColor4f(0.55, 0.62, 0.72, 1.0)

                v_sk, n_sk = bufs[idx]
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_sk)
                GL.glNormalPointer(GL.GL_FLOAT, 0, n_sk)
                surf = p.surface if textured and isinstance(p.surface, dict) and p.surface else None
                prog = self._compile_pbr_shader() if surf else 0
                if prog > 0:
                    loc = self._pbr_loc
                    GL.glUseProgram(prog)
                    has_base = int(p.texture_rgba is not None and p.uvs is not None)
                    GL.glUniform1i(loc["u_base"], 0)
                    GL.glUniform1i(loc["u_has_base"], has_base)
                    GL.glUniform1i(loc["u_has_vcolor"], int(p.vcolors is not None))
                    GL.glUniform4f(loc["u_base_color"], *p.base_color[:3], 1.0)
                    GL.glUniform1f(loc["u_opacity"], float(p.opacity))
                    GL.glUniform1f(loc["u_alpha_cut"], max(0.01, float(p.cutoff)) if p.blend == "mask" else 0.0)
                    for li in range(3):
                        GL.glUniform1i(loc[f"u_light_on[{li}]"], int(bool(GL.glIsEnabled(getattr(GL, f"GL_LIGHT{li}")))))
                    for unit, key, u_has, u_tex in ((1, "normal", "u_has_normal", "u_normal"),
                                                    (2, "rough", "u_has_rough", "u_rough"),
                                                    (3, "metal", "u_has_metal", "u_metal"),
                                                    (4, "ao", "u_has_ao", "u_ao")):
                        val = surf.get(key)
                        GL.glActiveTexture(getattr(GL, f"GL_TEXTURE{unit}"))
                        if isinstance(val, np.ndarray) and p.uvs is not None:
                            GL.glBindTexture(GL.GL_TEXTURE_2D, self._upload_extra_tex(p, key, val))
                            GL.glUniform1i(loc[u_tex], unit)
                            GL.glUniform1i(loc[u_has], 1)
                        else:
                            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                            GL.glUniform1i(loc[u_has], 0)
                    GL.glUniform1f(loc["u_rough_val"], float(surf["rough"]) if isinstance(surf.get("rough"), (int, float)) else 0.8)
                    GL.glUniform1f(loc["u_metal_val"], float(surf["metal"]) if isinstance(surf.get("metal"), (int, float)) else 0.0)
                    glow = surf.get("glow")
                    GL.glActiveTexture(GL.GL_TEXTURE5)
                    if isinstance(glow, tuple) and len(glow) == 2 and isinstance(glow[0], np.ndarray) and p.uvs is not None:
                        GL.glBindTexture(GL.GL_TEXTURE_2D, self._upload_extra_tex(p, "glow", glow[0]))
                        GL.glUniform1i(loc["u_glow"], 5)
                        GL.glUniform1i(loc["u_has_glow"], 1)
                        GL.glUniform1f(loc["u_glow_strength"], float(glow[1]))
                    else:
                        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                        GL.glUniform1i(loc["u_has_glow"], 0)
                        GL.glUniform1f(loc["u_glow_strength"], 0.0)
                    gf = p.glow or (0.0, 0.0, 0.0)
                    GL.glUniform3f(loc["u_glow_flat"], float(gf[0]), float(gf[1]), float(gf[2]))
                    GL.glUniform1i(loc["u_glass_mode"], int(surf.get("glass_mode", 0)))
                    GL.glUniform1f(loc["u_alpha_pow"], float(surf.get("alpha_pow", 0.0)))
                    GL.glUniform1f(loc["u_si_scale"], float(surf.get("si_scale", 0.0)))
                    GL.glUniform1f(loc["u_si_fresnel"], float(surf.get("si_fresnel", 0.0)))
                    csb = surf.get("csb", (1.0, 1.0, 1.0))
                    GL.glUniform3f(loc["u_csb"], float(csb[0]), float(csb[1]), float(csb[2]))
                    sit = surf.get("si_tint", (1.0, 1.0, 1.0))
                    GL.glUniform3f(loc["u_si_tint"], float(sit[0]), float(sit[1]), float(sit[2]))
                    GL.glActiveTexture(GL.GL_TEXTURE0)
                    if p.uvs is not None:
                        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, p.uvs)
                    try:
                        GL.glDrawElements(GL.GL_TRIANGLES, len(p.indices), GL.GL_UNSIGNED_INT, p.indices)
                    finally:
                        for unit in range(1, 6):
                            GL.glActiveTexture(getattr(GL, f"GL_TEXTURE{unit}"))
                            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                        GL.glActiveTexture(GL.GL_TEXTURE0)
                        GL.glUseProgram(0)
                else:
                    GL.glDrawElements(GL.GL_TRIANGLES, len(p.indices), GL.GL_UNSIGNED_INT, p.indices)
                    if textured and p.glow:
                        self._draw_glow(p)
                GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            self._set_blend(None)
            GL.glDisable(GL.GL_CULL_FACE)
            GL.glFrontFace(GL.GL_CCW)
            GL.glPopMatrix()

        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_FILL)

    def _draw_light_and_camera_gizmos(self) -> None:
        GL.glDisable(GL.GL_LIGHTING)
        for uid, eo in self.eval_objects.items():
            if not eo.visible:
                continue
            is_sel = (uid == self.selected_uid)
            if not self.show_scene_helpers and not is_sel:
                continue
            p = eo.world_mat[:3, 3]
            if eo.obj.obj_type == "light":
                col = (1.0, 0.75, 0.25) if is_sel else tuple(eo.obj.light_color)
                GL.glColor3f(*col)
                GL.glPointSize(12.0 if is_sel else 8.0)
                GL.glBegin(GL.GL_POINTS); GL.glVertex3f(float(p[0]), float(p[1]), float(p[2])); GL.glEnd()
                GL.glLineWidth(1.2)
                GL.glBegin(GL.GL_LINES)
                for dx, dy, dz in [(5, 0, 0), (0, 5, 0), (0, 0, 5)]:
                    GL.glVertex3f(float(p[0] - dx), float(p[1] - dy), float(p[2] - dz))
                    GL.glVertex3f(float(p[0] + dx), float(p[1] + dy), float(p[2] + dz))
                GL.glEnd()
            elif eo.obj.obj_type == "camera" and not (self.use_scene_camera and self.scene and self.scene.active_camera_uid == uid):
                GL.glPushMatrix()
                GL.glMultMatrixf(eo.world_mat.T.astype(np.float32))
                GL.glColor3f(*(1.0, 0.65, 0.20) if is_sel else (0.45, 0.68, 0.85))
                GL.glLineWidth(1.6 if is_sel else 1.0)
                GL.glBegin(GL.GL_LINES)
                pts = [(10.0, 5.0, 3.2), (10.0, -5.0, 3.2), (10.0, -5.0, -3.2), (10.0, 5.0, -3.2)]
                for a in pts:
                    GL.glVertex3f(0.0, 0.0, 0.0); GL.glVertex3f(*a)
                for i in range(4):
                    GL.glVertex3f(*pts[i]); GL.glVertex3f(*pts[(i + 1) % 4])
                GL.glEnd()
                GL.glPopMatrix()

    def _bones_shown(self) -> bool:
        return self.show_overlays and self.show_bones and self.edit_mode == "pose" and not self.playing

    def _get_bone_child_map(self, asset: LoadedAsset) -> dict[int, int]:
        if asset.vpk_path in self._bone_child_maps:
            return self._bone_child_maps[asset.vpk_path]
        anim_set = set(asset.skeleton.animatable_bones)
        children_by_p: dict[int, list[int]] = {}
        for b in asset.skeleton.bones:
            if b.parent >= 0 and b.name in anim_set:
                children_by_p.setdefault(b.parent, []).append(b.index)

        order = ("spine", "neck", "head", "arm_upper", "arm_lower", "hand", "finger_middle", "leg_lower", "ankle", "ball", "finger")
        names = [b.name for b in asset.skeleton.bones]
        rank = lambda i: next((k for k, pre in enumerate(order) if names[i].startswith(pre)), len(order))
        cmap = {p: min(lst, key=rank) for p, lst in children_by_p.items() if min(map(rank, lst)) < len(order)}
        self._bone_child_maps[asset.vpk_path] = cmap
        return cmap

    def _visible_bones_for(self, asset: LoadedAsset) -> list[str]:
        if self.show_fingers or "finger" in self.selected_bone:
            return [b for g, names in asset.skeleton.bone_groups if not g.startswith(("Face", "Equipment")) for b in names]
        return asset.skeleton.primary_bones

    def _draw_onion_lines(self, asset: LoadedAsset, pos_arr: np.ndarray, color: tuple[float, float, float, float]) -> None:
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glLineWidth(1.8)
        GL.glColor4f(*color)
        GL.glBegin(GL.GL_LINES)
        pset = set(asset.skeleton.primary_bones)
        for bn in pset:
            i = asset.skeleton.by_name.get(bn)
            if i is None:
                continue
            pa = asset.skeleton.bones[i].parent
            if pa >= 0 and asset.skeleton.bones[pa].name in pset:
                GL.glVertex3fv(pos_arr[pa]); GL.glVertex3fv(pos_arr[i])
        GL.glEnd()
        GL.glDisable(GL.GL_BLEND)

    def _draw_active_character_bones(self) -> None:
        eo = self.eval_objects.get(self.selected_uid or "")
        if not eo or eo.obj.obj_type != "character":
            return
        asset = self.loaded_assets.get(eo.obj.asset_vpk_path)
        if not asset or len(eo.rig_world_pos) == 0:
            return
        if self.xray_bones:
            GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

        vis = self._visible_bones_for(asset)
        vis_set = set(vis)
        cmap = self._get_bone_child_map(asset)
        keyed_set = set((eo.obj.tracks.get("bones") or {}).keys())
        if eo.obj.tracks.get("pelvis_pos"):
            keyed_set.add("pelvis")

        for bn in vis:
            i = asset.skeleton.by_name.get(bn)
            if i is None:
                continue
            p0 = eo.rig_world_pos[i].astype(np.float64)
            is_sel = (bn in self.selected_bones)
            is_keyed = (bn in keyed_set)
            is_finger = ("finger" in bn)
            if is_sel:
                col = (0.95, 0.70, 0.22, 0.85)
            elif bn == self.hover_bone:
                col = (0.95, 0.97, 1.0, 0.75)
            elif bn in self.pins:
                col = (0.85, 0.36, 0.33, 0.75)
            elif is_keyed:
                col = (0.85, 0.72, 0.30, 0.55)
            else:
                col = (0.60, 0.70, 0.82, 0.36)

            ci = cmap.get(i)
            if ci is not None and asset.skeleton.bones[ci].name in vis_set:
                p1 = eo.rig_world_pos[ci].astype(np.float64)
                d = p1 - p0
                length = float(np.linalg.norm(d))
                if length > 0.4:
                    z = d / length
                    ref = np.array([1.0, 0.0, 0.0]) if abs(z[0]) < 0.85 else np.array([0.0, 1.0, 0.0])
                    x = np.cross(ref, z); x /= np.linalg.norm(x)
                    y = np.cross(z, x)
                    rad = min(1.3, length * 0.14) if not is_finger else 0.35
                    rm = np.eye(4, dtype=np.float32)
                    rm[:3, 0] = x * (rad / 0.12)
                    rm[:3, 1] = y * (rad / 0.12)
                    rm[:3, 2] = z * length
                    rm[:3, 3] = p0.astype(np.float32)
                    GL.glPushMatrix()
                    GL.glMultMatrixf(rm.T)
                    GL.glColor4f(*col)
                    GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._oct_v)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(self._oct_v))
                    GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_LINE)
                    GL.glLineWidth(1.3 if is_sel else 0.8)
                    GL.glColor4f(1.0, 0.88, 0.62, 0.95) if is_sel else GL.glColor4f(0.14, 0.16, 0.20, 0.55)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(self._oct_v))
                    GL.glPolygonMode(GL.GL_FRONT_AND_BACK, GL.GL_FILL)
                    GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
                    GL.glPopMatrix()

            GL.glPointSize(7.5 if is_sel else (3.5 if is_finger else 4.8))
            GL.glColor4f(*(1.0, 0.72, 0.22, 0.95) if is_sel else (col[0], col[1], col[2], 0.75))
            GL.glBegin(GL.GL_POINTS); GL.glVertex3fv(p0.astype(np.float32)); GL.glEnd()
        GL.glDisable(GL.GL_BLEND)

    def _active_gizmo_pivot_and_axes(self) -> tuple[np.ndarray, list[np.ndarray]] | None:
        eo = self.eval_objects.get(self.selected_uid or "")
        if not eo:
            return None
        if self.edit_mode == "pose" and eo.obj.obj_type == "character":
            asset = self.loaded_assets.get(eo.obj.asset_vpk_path)
            if not asset or self.selected_bone not in asset.skeleton.by_name:
                return None
            bi = asset.skeleton.by_name[self.selected_bone]
            pivot = eo.rig_world_pos[bi].astype(np.float64)
            if self.coord_space == "local" and self.gizmo_mode == "rotate":
                m = eo.rig_world_mat[bi, :3, :3].astype(np.float64)
                axes = [m[:, i] / max(float(np.linalg.norm(m[:, i])), 1e-8) for i in range(3)]
            else:
                axes = [np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])]
            return pivot, axes

        pivot = eo.world_mat[:3, 3].astype(np.float64)
        if self.coord_space == "local":
            m = eo.world_mat[:3, :3].astype(np.float64)
            axes = [m[:, i] / max(float(np.linalg.norm(m[:, i])), 1e-8) for i in range(3)]
        else:
            axes = [np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0])]
        return pivot, axes

    def _can_move(self) -> bool:
        eo = self.eval_objects.get(self.selected_uid or "")
        asset = self.loaded_assets.get(eo.obj.asset_vpk_path) if eo else None
        return bool(self.gizmo_mode == "move" and asset and self.selected_bone and posing.is_movable(asset.skeleton, self.selected_bone))

    def _gizmo_radius(self, pivot: np.ndarray) -> float:
        d = float(np.linalg.norm(pivot - self._eye_pos()))
        return max(7.0, min(22.0, d * 0.105))

    def _draw_active_gizmo(self) -> None:
        pa = self._active_gizmo_pivot_and_axes()
        if pa is None:
            return
        pivot, axes = pa
        rad = self._gizmo_radius(pivot)
        GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        base_colors = [(0.92, 0.30, 0.30, 0.85), (0.30, 0.82, 0.36, 0.85), (0.30, 0.56, 0.94, 0.85)]

        show_arrows = (self.edit_mode == "object" and self.gizmo_mode in ("move", "scale")) or (
            self.edit_mode == "pose" and self._can_move()
        )
        if show_arrows:
            for ax_i, ax in enumerate(axes):
                active = (self._hover_axis == ax_i or self._drag_axis == ax_i)
                GL.glLineWidth(3.2 if active else 2.2)
                GL.glColor4f(*(1.0, 0.90, 0.35, 1.0) if active else base_colors[ax_i])
                tip = pivot + ax * rad * 1.15
                GL.glBegin(GL.GL_LINES); GL.glVertex3fv(pivot.astype(np.float32)); GL.glVertex3fv(tip.astype(np.float32)); GL.glEnd()
                GL.glPointSize(9.0 if active else 6.5)
                GL.glBegin(GL.GL_POINTS); GL.glVertex3fv(tip.astype(np.float32)); GL.glEnd()
            if self._mouse_mode is None or self._drag_axis == 3:
                GL.glPointSize(12.0 if self._hover_axis == 3 or self._drag_axis == 3 else 9.0)
                GL.glColor4f(*(1.0, 0.90, 0.35, 1.0) if self._hover_axis == 3 or self._drag_axis == 3 else (0.95, 0.95, 0.95, 0.9))
                GL.glBegin(GL.GL_POINTS); GL.glVertex3fv(pivot.astype(np.float32)); GL.glEnd()
        else:
            segs = 48
            for ax_i, ax in enumerate(axes):
                active = (self._hover_axis == ax_i or self._drag_axis == ax_i)
                GL.glLineWidth(3.2 if active else 1.8)
                GL.glColor4f(*(1.0, 0.90, 0.35, 1.0) if active else base_colors[ax_i])
                ref = np.array([1.0, 0.0, 0.0]) if abs(ax[0]) < 0.85 else np.array([0.0, 1.0, 0.0])
                u = np.cross(ref, ax); u /= np.linalg.norm(u)
                v = np.cross(ax, u)
                GL.glBegin(GL.GL_LINE_LOOP)
                for s in range(segs):
                    ang = (2.0 * math.pi * s) / segs
                    pt = pivot + (u * math.cos(ang) + v * math.sin(ang)) * rad
                    GL.glVertex3fv(pt.astype(np.float32))
                GL.glEnd()
        GL.glDisable(GL.GL_BLEND)


    def _pick_gizmo(self, mx: float, my: float) -> int | None:
        if not self.show_overlays or self.playing or self.gizmo_mode == "select":
            return None
        pa = self._active_gizmo_pivot_and_axes()
        if pa is None:
            return None
        pivot, axes = pa
        rad = self._gizmo_radius(pivot)
        best_ax, best_d = None, 11.0
        show_arrows = (self.edit_mode == "object" and self.gizmo_mode in ("move", "scale")) or (
            self.edit_mode == "pose" and self._can_move()
        )
        if show_arrows:
            p0 = self.project_point(pivot)
            if p0 is None:
                return None
            if self.gizmo_mode == "move" and math.hypot(mx - p0[0], my - p0[1]) < 9.0:
                return 3
            for ax_i, ax in enumerate(axes):
                p1 = self.project_point(pivot + ax * rad * 1.15)
                if p1 is None:
                    continue
                d = _point_to_seg_dist2d((mx, my), (p0[0], p0[1]), (p1[0], p1[1]))
                if d < best_d:
                    best_d, best_ax = d, ax_i
            return best_ax

        segs = 32
        for ax_i, ax in enumerate(axes):
            ref = np.array([1.0, 0.0, 0.0]) if abs(ax[0]) < 0.85 else np.array([0.0, 1.0, 0.0])
            u = np.cross(ref, ax); u /= np.linalg.norm(u)
            v = np.cross(ax, u)
            pts2d = [self.project_point(pivot + (u * math.cos(2 * math.pi * s / segs) + v * math.sin(2 * math.pi * s / segs)) * rad) for s in range(segs + 1)]
            for s in range(segs):
                a, b = pts2d[s], pts2d[s + 1]
                if a is None or b is None:
                    continue
                d = _point_to_seg_dist2d((mx, my), (a[0], a[1]), (b[0], b[1]))
                if d < best_d:
                    best_d, best_ax = d, ax_i
        return best_ax

    def _pick_bone(self, mx: float, my: float) -> str | None:
        eo = self.eval_objects.get(self.selected_uid or "")
        if not eo or eo.obj.obj_type != "character" or not self._bones_shown():
            return None
        asset = self.loaded_assets.get(eo.obj.asset_vpk_path)
        if not asset or len(eo.rig_world_pos) == 0:
            return None
        vis = self._visible_bones_for(asset)
        vis_set = set(vis)
        cmap = self._get_bone_child_map(asset)
        best_bone, best_score = None, 13.0
        for bn in vis:
            i = asset.skeleton.by_name.get(bn)
            if i is None:
                continue
            p0 = self.project_point(eo.rig_world_pos[i])
            if p0 is None:
                continue
            d = math.hypot(mx - p0[0], my - p0[1]) - 3.0
            ci = cmap.get(i)
            if ci is not None and asset.skeleton.bones[ci].name in vis_set:
                p1 = self.project_point(eo.rig_world_pos[ci])
                if p1 is not None:
                    d = min(d, _point_to_seg_dist2d((mx, my), (p0[0], p0[1]), (p1[0], p1[1])))
            if d < best_score:
                best_score, best_bone = d, bn
        return best_bone

    def _pick_object(self, mx: float, my: float) -> str | None:
        best_uid, best_score = None, 42.0
        for uid, eo in self.eval_objects.items():
            if not eo.visible:
                continue
            if eo.obj.obj_type in ("light", "camera"):
                pr = self.project_point(eo.world_mat[:3, 3])
                if pr and math.hypot(mx - pr[0], my - pr[1]) < 18.0:
                    return uid
                continue
            asset = self.loaded_assets.get(eo.obj.asset_vpk_path)
            if asset is None:
                continue
            c_loc = asset.bbox_center
            for pt in (c_loc, [c_loc[0], c_loc[1], float(asset.bbox_min[2])], [c_loc[0], c_loc[1], float(asset.bbox_max[2])]):
                wpt = (eo.world_mat[:3, :3] @ np.asarray(pt, dtype=np.float64)) + eo.world_mat[:3, 3]
                pr = self.project_point(wpt)
                if pr is not None:
                    d = math.hypot(mx - pr[0], my - pr[1])
                    if d < best_score:
                        best_score, best_uid = d, uid
        return best_uid

    def _apply_bone_gizmo_rot(self, angle_rad: float) -> None:
        """Turn the picked bone around the dragged ring; other selected bones get the same turn about their own axes."""
        eo = self.eval_objects.get(self.selected_uid or "")
        asset = self.loaded_assets.get(eo.obj.asset_vpk_path) if eo else None
        if not asset or self.selected_bone not in asset.skeleton.by_name:
            return
        skel, rig = asset.skeleton, asset.skeleton.rig
        pelvis, deltas = self._drag_start_pose
        _, wq = rig.fk(*posing.pose_arrays(skel, pelvis, deltas, eo.base))
        i = rig.idx[self.selected_bone]
        axis = np.linalg.inv(eo.world_mat[:3, :3]) @ self._drag_world_axis
        axis = anim_core.qrot(anim_core.qconj(wq[i]), axis)
        turn = anim_core.qaxis(axis, math.degrees(angle_rad))
        out = {}
        for bn in self.selected_bones:
            if bn in rig.idx:
                q = anim_core.qmul(anim_core.euler_to_q(np.array(deltas.get(bn, [0.0, 0.0, 0.0]), dtype=np.float64)), turn)
                out[f"bone:{bn}"] = anim_core.q_to_euler(q).tolist()
        self.pose_edited.emit(eo.obj.uid, out)

    def _drag_offset(self, pos: QPoint, pivot: np.ndarray, snap: bool) -> np.ndarray | None:
        """World movement of the current drag, along the dragged axis or freely in the screen plane."""
        dx, dy = pos.x() - self._drag_start_pos.x(), pos.y() - self._drag_start_pos.y()
        if self._drag_axis == 3:
            depth = -float((self._view_mat @ np.append(pivot, 1.0))[2])
            per_px = 2.0 * depth / (self._proj_mat[1, 1] * max(1, self.height()))
            return (self._view_mat[0, :3] * dx - self._view_mat[1, :3] * dy) * per_px
        p0, p1 = self.project_point(pivot), self.project_point(pivot + self._drag_world_axis)
        if not p0 or not p1:
            return None
        sdir = np.array([p1[0] - p0[0], p1[1] - p0[1]])
        n2 = float(sdir @ sdir)
        if n2 < 0.05:
            return None
        units = float(np.dot([dx, dy], sdir)) / n2
        return self._drag_world_axis * (round(units) if snap else units)

    def _drag_pose_move(self, pos: QPoint, snap: bool) -> None:
        eo = self.eval_objects.get(self.selected_uid or "")
        asset = self.loaded_assets.get(eo.obj.asset_vpk_path) if eo else None
        off = self._drag_offset(pos, self._drag_start_point, snap) if asset else None
        if off is None:
            return
        inv = np.linalg.inv(eo.world_mat)
        pelvis, deltas = self._drag_start_pose
        if self.selected_bone == "pelvis":
            rig = asset.skeleton.rig
            i = rig.idx["pelvis"]
            loc = inv[:3, :3] @ off
            if rig.parent[i] >= 0:
                _wp, wq = rig.fk(*posing.pose_arrays(asset.skeleton, pelvis, deltas, eo.base))
                loc = anim_core.qrot(anim_core.qconj(wq[rig.parent[i]]), loc)
            self.pose_edited.emit(eo.obj.uid, {"pelvis_pos": [float(a + b) for a, b in zip(pelvis, loc)]})
        else:
            point = (inv @ np.append(self._drag_start_point + off, 1.0))[:3]
            self.pose_edited.emit(eo.obj.uid, posing.drag_limb(asset.skeleton, pelvis, deltas, self.selected_bone, point, eo.base))

    def _begin_pose_drag(self, mode: str, eo: EvaluatedObject, pivot: np.ndarray, label: str) -> None:
        self._mouse_mode = mode
        self._drag_start_pose = (list(eo.pelvis_offset), {k: list(v) for k, v in eo.bone_deltas.items()})
        self._drag_start_point = pivot.copy()
        self.edit_started.emit(label)

    def _compute_anchor_mat(self, eo: EvaluatedObject) -> np.ndarray:
        anchor = np.eye(4, dtype=np.float64)
        if eo.parent_uid and eo.parent_uid in self.eval_objects:
            pe = self.eval_objects[eo.parent_uid]
            anchor = pe.world_mat
            pa = self.loaded_assets.get(pe.obj.asset_vpk_path)
            if eo.parent_bone and pa and eo.parent_bone in pa.skeleton.by_name:
                bi = pa.skeleton.by_name[eo.parent_bone]
                anchor = pe.world_mat @ pe.rig_local_w_mat[bi].astype(np.float64)
        return anchor


    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.setFocus()
        pos = event.position().toPoint()
        self._last_pos = pos
        self._drag_start_pos = pos
        mods = event.modifiers()
        btn = event.button()

        if btn == Qt.MouseButton.LeftButton:

            for lbl, (tx, ty) in self._triad_hits.items():
                if math.hypot(pos.x() - tx, pos.y() - ty) <= 10.0:
                    self.set_view_preset({"X": "front", "Y": "left", "Z": "top"}[lbl])
                    return

        if btn == Qt.MouseButton.MiddleButton and not (mods & Qt.KeyboardModifier.ShiftModifier):
            self._mouse_mode = "orbit"; return
        if btn == Qt.MouseButton.LeftButton and (mods & Qt.KeyboardModifier.AltModifier):
            self._mouse_mode = "orbit"; return
        if btn == Qt.MouseButton.RightButton and (mods & Qt.KeyboardModifier.AltModifier):
            self._mouse_mode = "zoom"; return
        if btn == Qt.MouseButton.RightButton or (btn == Qt.MouseButton.MiddleButton and (mods & Qt.KeyboardModifier.ShiftModifier)):
            self._mouse_mode = "pan"; return

        if btn == Qt.MouseButton.LeftButton:
            ax = self._pick_gizmo(float(pos.x()), float(pos.y()))
            pa = self._active_gizmo_pivot_and_axes()
            eo = self.eval_objects.get(self.selected_uid or "")
            if ax is not None and pa is not None and eo is not None:
                pivot, axes = pa
                self._drag_axis = ax
                if ax < 3:
                    self._drag_world_axis = axes[ax]
                if self.edit_mode == "pose" and eo.obj.obj_type == "character":
                    name = bone_label(self.selected_bone)
                    if self._can_move():
                        self._begin_pose_drag("pose_move", eo, pivot, f"Move {name}")
                    else:
                        if float(np.dot(self._drag_world_axis, self._eye_pos() - pivot)) < 0.0:
                            self._drag_world_axis = -self._drag_world_axis
                        pr = self.project_point(pivot)
                        self._drag_prev_angle = math.atan2(pos.y() - pr[1], pos.x() - pr[0]) if pr else 0.0
                        self._drag_accum_angle = 0.0
                        self._begin_pose_drag("pose_rot", eo, pivot, f"Rotate {name}")
                else:
                    self._drag_start_obj_world = eo.world_mat.copy()
                    self._drag_start_anchor_inv = np.linalg.inv(self._compute_anchor_mat(eo))
                    self._drag_start_scale = list(eo.scale)
                    self._mouse_mode = {"move": "obj_move", "scale": "obj_scale"}.get(self.gizmo_mode, "obj_rot")
                    if self._mouse_mode == "obj_rot":
                        if float(np.dot(self._drag_world_axis, self._eye_pos() - pivot)) < 0.0:
                            self._drag_world_axis = -self._drag_world_axis
                        pr = self.project_point(pivot)
                        self._drag_prev_angle = math.atan2(pos.y() - pr[1], pos.x() - pr[0]) if pr else 0.0
                        self._drag_accum_angle = 0.0
                    self.edit_started.emit(f"{self.gizmo_mode.title()} {eo.obj.name}")
                return

            if self.edit_mode == "pose":
                picked_bone = self._pick_bone(float(pos.x()), float(pos.y()))
                if picked_bone is not None:
                    add = bool(mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
                    self.bone_selected.emit(picked_bone, add)
                    if not add and self._can_move():
                        self._pending_drag = picked_bone
                    return

            picked_uid = self._pick_object(float(pos.x()), float(pos.y()))
            if picked_uid is not None and (picked_uid != self.selected_uid or self.edit_mode == "object"):
                self.object_selected.emit(picked_uid)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        dx, dy = pos.x() - self._last_pos.x(), pos.y() - self._last_pos.y()
        self._last_pos = pos
        snap = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)

        if self._mouse_mode == "orbit":
            self.set_scene_camera(False)
            self.yaw_deg -= dx * 0.45
            self.pitch_deg = max(-85.0, min(85.0, self.pitch_deg + dy * 0.45))
            self.update(); self.overlay.update()
            return
        if self._mouse_mode == "pan":
            self.set_scene_camera(False)
            _, view, _ = self._compute_camera_matrices()
            scale = self.distance * 0.0018
            self.target = self.target - view[0, :3] * (dx * scale) + view[1, :3] * (dy * scale)
            self.update()
            return

        if self._mouse_mode == "zoom":
            self.set_scene_camera(False)
            self.distance = max(12.0, min(self.farthest, self.distance * 1.008 ** (dy - dx)))
            self.update()
            return

        eo = self.eval_objects.get(self.selected_uid or "")
        if self._pending_drag and eo and (pos - self._drag_start_pos).manhattanLength() > 5:
            self._pending_drag = None
            pa = self._active_gizmo_pivot_and_axes()
            if pa:
                self._drag_axis = 3
                self._begin_pose_drag("pose_move", eo, pa[0], f"Move {bone_label(self.selected_bone)}")
        if self._mouse_mode == "pose_rot" and eo:
            pa = self._active_gizmo_pivot_and_axes()
            if pa:
                pr = self.project_point(pa[0])
                if pr:
                    cur_a = math.atan2(pos.y() - pr[1], pos.x() - pr[0])
                    da = cur_a - self._drag_prev_angle
                    while da > math.pi: da -= 2.0 * math.pi
                    while da < -math.pi: da += 2.0 * math.pi
                    self._drag_prev_angle = cur_a
                    self._drag_accum_angle -= da
                    ang = math.radians(round(math.degrees(self._drag_accum_angle) / 5.0) * 5.0) if snap else self._drag_accum_angle
                    self._apply_bone_gizmo_rot(ang)
            return

        if self._mouse_mode == "pose_move" and eo:
            self._drag_pose_move(pos, snap)
            return

        if self._mouse_mode in ("obj_move", "obj_rot", "obj_scale") and eo:
            pivot = self._drag_start_obj_world[:3, 3]
            if self._mouse_mode == "obj_move":
                off = self._drag_offset(pos, pivot, snap)
                if off is not None:
                    new_w = self._drag_start_obj_world.copy(); new_w[:3, 3] += off
                    self.object_transformed.emit(eo.obj.uid, *mat4_to_trs(self._drag_start_anchor_inv @ new_w))
            elif self._mouse_mode == "obj_scale":
                delta_px = (pos.x() - self._drag_start_pos.x()) - (pos.y() - self._drag_start_pos.y())
                factor = max(0.05, 1.0 + delta_px * 0.008)
                ns = list(self._drag_start_scale)
                if self._drag_axis is not None:
                    ns[self._drag_axis] = round(max(0.05, self._drag_start_scale[self._drag_axis] * factor), 3)
                p_l, r_l, _ = mat4_to_trs(self._drag_start_anchor_inv @ self._drag_start_obj_world)
                self.object_transformed.emit(eo.obj.uid, p_l, r_l, ns)
            elif self._mouse_mode == "obj_rot":
                pr = self.project_point(pivot)
                if pr:
                    cur_a = math.atan2(pos.y() - pr[1], pos.x() - pr[0])
                    da = cur_a - self._drag_prev_angle
                    while da > math.pi: da -= 2.0 * math.pi
                    while da < -math.pi: da += 2.0 * math.pi
                    self._drag_prev_angle = cur_a
                    self._drag_accum_angle -= da
                    ang = math.radians(round(math.degrees(self._drag_accum_angle) / 5.0) * 5.0) if snap else self._drag_accum_angle
                    new_w = self._drag_start_obj_world.copy()
                    new_w[:3, :3] = rig_engine.quat_to_mat3(rig_engine.axis_angle_to_quat(self._drag_world_axis, ang)) @ self._drag_start_obj_world[:3, :3]
                    self.object_transformed.emit(eo.obj.uid, *mat4_to_trs(self._drag_start_anchor_inv @ new_w))
            return

        hx = self._pick_gizmo(float(pos.x()), float(pos.y()))
        hb = self._pick_bone(float(pos.x()), float(pos.y())) if hx is None and self.edit_mode == "pose" else None
        if hx != self._hover_axis or hb != self.hover_bone:
            self._hover_axis, self.hover_bone = hx, hb
            self.update()
            self.overlay.update()

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self.hover_bone = None
        self._hover_axis = None
        self.update()
        self.overlay.update()

    def mouseReleaseEvent(self, _event) -> None:  # noqa: N802
        self._pending_drag = None
        edited = self._mouse_mode in ("pose_rot", "pose_move", "obj_move", "obj_rot", "obj_scale")
        self._mouse_mode = None
        self._drag_axis = None
        if edited:
            self.edit_finished.emit()
        self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        self.set_scene_camera(False)
        self.distance = max(12.0, min(self.farthest, self.distance * (0.90 if event.angleDelta().y() > 0 else 1.11)))
        self.update()


class ViewportContainer(QWidget):
    """Primary viewport with its camera / display bar."""

    plant_clicked = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QWidget(objectName="ViewBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(6, 2, 6, 2)
        hl.setSpacing(2)
        self.viewport = Viewport3D(self)
        vp = self.viewport

        self.btn_camera = QToolButton(text=" Work Camera", checkable=True)
        self.btn_camera.setIcon(get_icon("camera", C["text"]))
        self.btn_camera.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_camera.setToolTip("Switch between the free work camera and the scene camera")
        self.btn_camera.toggled.connect(vp.set_scene_camera)
        vp.scene_camera_changed.connect(self._on_camera)
        hl.addWidget(self.btn_camera)
        for text, preset in (("Front", "front"), ("Left", "left"), ("Right", "right"), ("Back", "back"), ("Top", "top"), ("Frame", "frame")):
            b = QToolButton(text=text)
            b.clicked.connect(lambda _=False, k=preset: vp.set_view_preset(k))
            hl.addWidget(b)
        hl.addStretch(1)

        self.pin_buttons: dict[str, QToolButton] = {}
        lbl = QLabel("Pin:", objectName="Dim")
        lbl.setToolTip("Pinned hands and feet stay planted while you move or turn the body")
        hl.addWidget(lbl)
        for text, key in (("Feet", "ankle"), ("Hands", "hand")):
            b = QToolButton(text=text, checkable=True)
            b.setToolTip(f"Keep the {text.lower()} planted while the pelvis or spine moves")
            b.toggled.connect(lambda on, k=key: self._pin(k, on))
            hl.addWidget(b)
            self.pin_buttons[key] = b
        self.pin_buttons["ankle"].setChecked(True)
        self.btn_plant = QToolButton(text="Plant Feet", checkable=True)
        self.btn_plant.setToolTip("Feet that stand in the same place at two keys stand still on the way between them too, here and in the game.\nA foot that takes a step is left alone.")
        self.btn_plant.clicked.connect(self.plant_clicked)
        hl.addWidget(self.btn_plant)
        hl.addSpacing(8)

        self._overlay_btns: dict[str, QToolButton] = {}
        for key, icon, tip, attr in (
            ("bones", "bone", "Show the rig", "show_bones"),
            ("fingers", "hand", "Show finger bones", "show_fingers"),
            ("xray", "xray", "Draw the rig through the mesh", "xray_bones"),
            ("onion", "onion", "Ghost the previous and next key", "show_onion_skin"),
            ("helpers", "light", "Show lights and cameras", "show_scene_helpers"),
            ("overlays", "eye_on", "Show all overlays", "show_overlays"),
        ):
            b = QToolButton(checkable=True)
            b.setIcon(get_icon(icon, C["text"]))
            b.setToolTip(tip)
            b.setChecked(getattr(vp, attr))
            b.toggled.connect(lambda v, a=attr: self._flag(a, v))
            hl.addWidget(b)
            self._overlay_btns[key] = b
        hl.addSpacing(8)
        self._shade_btns: dict[str, QToolButton] = {}
        for mode, icon, tip in (("wireframe", "shade_wire", "Wireframe"), ("solid", "shade_solid", "Clay"), ("material", "shade_material", "Textured")):
            b = QToolButton(checkable=True)
            b.setIcon(get_icon(icon, C["text"]))
            b.setToolTip(tip)
            b.setChecked(mode == "material")
            b.clicked.connect(lambda _=False, m=mode: self.set_shading_mode(m))
            hl.addWidget(b)
            self._shade_btns[mode] = b
        root.addWidget(header)
        root.addWidget(vp, 1)

    def _flag(self, attr: str, value: bool) -> None:
        setattr(self.viewport, attr, value)
        self.viewport.update()
        self.viewport.overlay.update()

    def _pin(self, key: str, on: bool) -> None:
        ends = {f"{key}_L", f"{key}_R"}
        self.viewport.pins = self.viewport.pins | ends if on else self.viewport.pins - ends
        self.viewport.update()

    def _on_camera(self, on: bool) -> None:
        self.btn_camera.blockSignals(True)
        self.btn_camera.setChecked(on)
        self.btn_camera.blockSignals(False)
        self.btn_camera.setText(" Scene Camera" if on else " Work Camera")

    def set_shading_mode(self, mode: str) -> None:
        self.viewport.shading_mode = mode
        for m, b in self._shade_btns.items():
            b.setChecked(m == mode)
        self.viewport.update()
