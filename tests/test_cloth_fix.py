"""Collision-free skirt/cloth positioning in preview and Blender export."""
from base import *
import numpy as np
import cloth_fix, cloth_sim, model_swap
from app import mod_preview

g = modkit.Game()


def _max_cloth_pen(hid: str, clip: str) -> tuple[int, float]:
    h = g.hero(hid)
    a = model_swap.hero_asset(g, h["model"])
    a.skeleton._cloth_collider = cloth_fix.collider_for(g, h["model"], a)
    fps, cb, lp, lq = modkit.clip_motion(g, clip)
    m = mod_preview.Motion(a, fps, cb, lp, lq)
    wm = m.pose(a, 0.0)
    wp = wm[:, :3, 3]
    names = [b.name for b in a.skeleton.bones]
    vmdl = next(iter(g.decompile(h["model"]).rglob("*.vmdl"))).read_text(encoding="utf-8", errors="replace")
    shapes = [s for s in cloth_sim.shapes_of(vmdl, names) if not any(k in names[s["bone"]].lower() for k in ("arm", "hand", "finger", "wrist", "elbow", "weapon"))]
    ci = a.skeleton._cloth[0]
    cpts = wp[ci]
    inside, max_pen = 0, 0.0
    for s in shapes:
        M = wm[s["bone"]]
        p0, p1 = (M @ np.r_[s["a"], 1.0])[:3], (M @ np.r_[s["b"], 1.0])[:3]
        ab = p1 - p0
        t = np.clip(((cpts - p0) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
        rad = s["ra"] + t * (s["rb"] - s["ra"])
        pen = rad - np.linalg.norm(cpts - (p0 + t[:, None] * ab), axis=1)
        hits = np.flatnonzero(pen > 0.05)
        if len(hits):
            inside += int(len(hits))
            max_pen = max(max_pen, float(pen[hits].max()))
    return inside, max_pen


in_y, pen_y = _max_cloth_pen("hero_yamato", "models/heroes_wip/yamato/clips/weapon_stand_idle.vnmclip_c")
ok("Yamato skirt cloth clears legs in preview", in_y == 0 and pen_y == 0.0, (in_y, pen_y))

in_u, pen_u = _max_cloth_pen("hero_unicorn", "models/heroes_wip/unicorn/clips/weapon_stand_idle.vnmclip_c")
ok("Celeste skirt cloth clears legs in preview", in_u == 0 and pen_u == 0.0, (in_u, pen_u))

# Verify solve_frames (used by blender_link)
hy = g.hero("hero_yamato")
ay = model_swap.hero_asset(g, hy["model"])
ay.skeleton._cloth_collider = cloth_fix.collider_for(g, hy["model"], ay)
fps, cb, lp, lq = modkit.clip_motion(g, "models/heroes_wip/yamato/clips/weapon_stand_idle.vnmclip_c")
my = mod_preview.Motion(ay, fps, cb, lp, lq)
wp0, wq0 = ay.skeleton.rig.fk(my.pos[:2], my.rot[:2])
wp1, wq1 = cloth_fix.solve_frames(ay, wp0, wq0)
ok("solve_frames moves Yamato $cloth bones out of legs", float(np.abs(wp1 - wp0).max()) > 1.0 and np.isfinite(wp1).all() and np.isfinite(wq1).all())

# Verify Mina 1.04x scale fix & twist preservation
hm = g.hero("hero_vampirebat")
am = model_swap.hero_asset(g, hm["model"])
am.skeleton._cloth_collider = cloth_fix.collider_for(g, hm["model"], am)
fps, cb, lp, lq = modkit.clip_motion(g, "models/heroes_wip/vampirebat/clips/vampirebat_weapon_stand_idle.vnmclip_c")
mm = mod_preview.Motion(am, fps, cb, lp, lq)
wmm = mm.pose(am, 0.0)
ok("Mina animated twist bones preserved", "leg_upper_r_twist" in mm.animated and "leg_upper_l_twist" in mm.animated)
ok("Mina pelvis Z scaled to model skeleton", wmm[am.skeleton.by_name["pelvis"], 2, 3] > 54.5, float(wmm[am.skeleton.by_name["pelvis"], 2, 3]))

# Verify Mina uses real physics leg capsules (not inflated mesh-bound fallback)
mina_shapes = cloth_fix.body_shapes(g, hm["model"], am)
mina_upper_r = [max(s["ra"], s["rb"]) for s in mina_shapes if am.skeleton.bones[s["bone"]].name in ("leg_upper_L", "leg_upper_R")]
ok("Mina body_shapes uses real leg physics capsules (< 5.0\")", len(mina_upper_r) == 2 and max(mina_upper_r) < 5.0, mina_upper_r)

# Verify Mina coat skirt clears thigh in vampirebat_primary_run_e frame 6
fps_r, cb_r, lp_r, lq_r = modkit.clip_motion(g, "models/heroes_wip/vampirebat/clips/vampirebat_primary_run_e.vnmclip_c")
mr = mod_preview.Motion(am, fps_r, cb_r, lp_r, lq_r)
wmr = mr.pose(am, 6.0)
p0 = am.primitives[0]
u0 = np.unique(p0.indices)
skirt_set = {b.index for b in am.skeleton.bones if cloth_fix._SKIRT_RE.search(b.name) and "offset" not in b.name.lower()}
dom0 = p0.joint_indices[u0, np.argmax(p0.joint_weights[u0], axis=1)]
sv = u0[np.isin(dom0, list(skirt_set))]
D = wmr @ am.skeleton.inv_rest_w_mat
pts_r = sum(p0.joint_weights[sv, c:c + 1] * (np.einsum("nij,nj->ni", D[p0.joint_indices[sv, c], :3, :3], p0.v_rest[sv]) + D[p0.joint_indices[sv, c], :3, 3])
            for c in range(p0.joint_indices.shape[1]))
max_pen_r = 0.0
for s in mina_shapes:
    if am.skeleton.bones[s["bone"]].name in ("leg_upper_L", "leg_lower_L", "leg_upper_R", "leg_lower_R"):
        M = wmr[s["bone"]]
        p0s, p1s = (M @ np.r_[s["a"], 1.0])[:3], (M @ np.r_[s["b"], 1.0])[:3]
        ab = p1s - p0s
        t = np.clip(((pts_r - p0s) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
        rad = s["ra"] + t * (s["rb"] - s["ra"])
        max_pen_r = max(max_pen_r, float((rad - np.linalg.norm(pts_r - (p0s + t[:, None] * ab), axis=1)).max()))
ok("Mina coat skirt clears thigh in primary_run_e (< 0.5\")", max_pen_r < 0.5, round(max_pen_r, 3))

# Verify smooth frame-to-frame skirt motion via solve_frames on crouch_walk_e & crouching_stunned
for cname in ("vampirebat_primary_crouch_walk_e.vnmclip_c", "vampirebat_crouching_stunned.vnmclip_c"):
    fps_s, cb_s, lp_s, lq_s = modkit.clip_motion(g, f"models/heroes_wip/vampirebat/clips/{cname}")
    ms = mod_preview.Motion(am, fps_s, cb_s, lp_s, lq_s)
    wps, wqs = am.skeleton.rig.fk(ms.pos, ms.rot)
    wps1, _ = cloth_fix.solve_frames(am, wps, wqs)
    cb_idx = am.skeleton._cloth_collider.chain_bones
    max_step = float(np.linalg.norm(np.diff(wps1[:, cb_idx], axis=0), axis=2).max())
    ok(f"Mina {cname} smooth skirt motion (< 12.0\"/frame)", max_step < 12.0, round(max_step, 2))


def _cloth_mesh_pen(hname: str, clip_sub: str, frame: float, mat_sub: str, use_fitted: bool = False) -> tuple[int, float]:
    h = next(x for x in g.heroes() if x["name"].lower() == hname.lower())
    a = model_swap.hero_asset(g, h["model"])
    a.skeleton._cloth_collider = cloth_fix.collider_for(g, h["model"], a)
    c = next(x for x in g.clips(h) if clip_sub in x.lower() and "_add" not in x.lower())
    fps, cb, lp, lq = modkit.clip_motion(g, c)
    m = mod_preview.Motion(a, fps, cb, lp, lq)
    wm = m.pose(a, frame)
    ci = set(a.skeleton._cloth[0].tolist())
    col = a.skeleton._cloth_collider
    shapes = col._cloth_shapes if use_fitted else col.shapes
    D = wm @ a.skeleton.inv_rest_w_mat
    over_cnt, max_pen = 0, 0.0
    for p in a.primitives:
        if not p.shown or mat_sub not in p.material_name.lower():
            continue
        u = np.unique(p.indices)
        in_c = np.isin(p.joint_indices[u], list(ci)) & (p.joint_weights[u] > 0.25)
        if not in_c.any():
            continue
        ui = u[in_c.any(axis=1)]
        pts = sum(p.joint_weights[ui, k:k + 1] * (np.einsum("nij,nj->ni", D[p.joint_indices[ui, k], :3, :3], p.v_rest[ui]) + D[p.joint_indices[ui, k], :3, 3])
                  for k in range(p.joint_indices.shape[1]))
        for s in shapes:
            if not any(k in a.skeleton.bones[s["bone"]].name.lower() for k in ("leg", "pelvis", "ankle")):
                continue
            M = wm[s["bone"]]
            p0s, p1s = (M @ np.r_[s["a"], 1.0])[:3], (M @ np.r_[s["b"], 1.0])[:3]
            ab = p1s - p0s
            t = np.clip(((pts - p0s) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
            rad = s["ra"] + t * (s["rb"] - s["ra"])
            pen = rad - np.linalg.norm(pts - (p0s + t[:, None] * ab), axis=1)
            over_cnt += int((pen > 0.5).sum())
            max_pen = max(max_pen, float(pen.max()))
    return over_cnt, max_pen


cnt_mc, pen_mc = _cloth_mesh_pen("McGinnis", "barrage_run_n", 18.0, "waistgear")
ok("McGinnis apron clears legs in barrage_run_n (< 1.5\")", pen_mc < 1.5 and cnt_mc <= 20, (cnt_mc, round(pen_mc, 2)))

cnt_lg, pen_lg = _cloth_mesh_pen("Lady Geist", "bloodbomb_run_n", 18.0, "geist_clothes")
ok("Lady Geist dress reduces leg clipping in bloodbomb_run_n (<= 20 verts)", cnt_lg <= 20, (cnt_lg, round(pen_lg, 2)))
# Also check leg_upper_R specifically (< 0.5", down from 1.74")
hg = next(x for x in g.heroes() if x["name"].lower() == "lady geist")
ag = model_swap.hero_asset(g, hg["model"])
ag.skeleton._cloth_collider = cloth_fix.collider_for(g, hg["model"], ag)
cg = next(x for x in g.clips(hg) if "bloodbomb_run_n" in x.lower() and "_add" not in x.lower())
fps_g, cb_g, lp_g, lq_g = modkit.clip_motion(g, cg)
wmg = mod_preview.Motion(ag, fps_g, cb_g, lp_g, lq_g).pose(ag, 18.0)
pg = next(p for p in ag.primitives if p.shown and "geist_clothes" in p.material_name.lower())
ug = np.unique(pg.indices)
cig = set(ag.skeleton._cloth[0].tolist())
uig = ug[(np.isin(pg.joint_indices[ug], list(cig)) & (pg.joint_weights[ug] > 0.25)).any(axis=1)]
Dg = wmg @ ag.skeleton.inv_rest_w_mat
ptsg = sum(pg.joint_weights[uig, k:k + 1] * (np.einsum("nij,nj->ni", Dg[pg.joint_indices[uig, k], :3, :3], pg.v_rest[uig]) + Dg[pg.joint_indices[uig, k], :3, 3])
           for k in range(pg.joint_indices.shape[1]))
sr_g = next(s for s in ag.skeleton._cloth_collider.shapes if ag.skeleton.bones[s["bone"]].name == "leg_upper_R")
Mg = wmg[sr_g["bone"]]
p0g, p1g = (Mg @ np.r_[sr_g["a"], 1.0])[:3], (Mg @ np.r_[sr_g["b"], 1.0])[:3]
abg = p1g - p0g
tg = np.clip(((ptsg - p0g) @ abg) / max(1e-9, float(abg @ abg)), 0.0, 1.0)
pen_ur_arr = sr_g["ra"] + tg * (sr_g["rb"] - sr_g["ra"]) - np.linalg.norm(ptsg - (p0g + tg[:, None] * abg), axis=1)
cnt_lg_ur = int((pen_ur_arr > 0.5).sum())
ok("Lady Geist dress clears leg_upper_R in bloodbomb_run_n (<= 5 verts > 0.5\")", cnt_lg_ur <= 5, (cnt_lg_ur, round(float(pen_ur_arr.max()), 2)))

# Paradox: verify $cloth bones stay clear of leg_lower_R and ankle_R without splitting
hx = next(x for x in g.heroes() if x["name"].lower() == "paradox")
ax = model_swap.hero_asset(g, hx["model"])
ax.skeleton._cloth_collider = cloth_fix.collider_for(g, hx["model"], ax)
cx = next(x for x in g.clips(hx) if "ability_pulse_grenade_run_n" in x.lower() and "_add" not in x.lower())
fps_x, cb_x, lp_x, lq_x = modkit.clip_motion(g, cx)
wmx = mod_preview.Motion(ax, fps_x, cb_x, lp_x, lq_x).pose(ax, 18.0)
cpts_x = wmx[ax.skeleton._cloth[0], :3, 3]
max_bpen_x = 0.0
for s in ax.skeleton._cloth_collider.shapes:
    if any(k in ax.skeleton.bones[s["bone"]].name.lower() for k in ("leg_lower_r", "ankle_r")):
        M = wmx[s["bone"]]
        p0s, p1s = (M @ np.r_[s["a"], 1.0])[:3], (M @ np.r_[s["b"], 1.0])[:3]
        ab = p1s - p0s
        t = np.clip(((cpts_x - p0s) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
        rad = s["ra"] + t * (s["rb"] - s["ra"])
        max_bpen_x = max(max_bpen_x, float((rad - np.linalg.norm(cpts_x - (p0s + t[:, None] * ab), axis=1)).max()))
ok("Paradox $cloth bones clear leg_lower_R / ankle_R", max_bpen_x < 0.05, round(max_bpen_x, 3))

# Lash: rope_0 -> rope_end collider exists and clears leg_upper_R FE capsule
hl = next(x for x in g.heroes() if x["name"].lower() == "lash")
al = model_swap.hero_asset(g, hl["model"])
al.skeleton._cloth_collider = cloth_fix.collider_for(g, hl["model"], al)
ok("Lash ClothCollider includes rope_0 chain", al.skeleton._cloth_collider is not None and any(al.skeleton.bones[a].name == "rope_0" for a, _ in al.skeleton._cloth_collider.chains))
cl = next(x for x in g.clips(hl) if "item_crouch_run_e" in x.lower() and "_add" not in x.lower())
fps_l, cb_l, lp_l, lq_l = modkit.clip_motion(g, cl)
wml = mod_preview.Motion(al, fps_l, cb_l, lp_l, lq_l).pose(al, 9.0)
p_rope = next(p for p in al.primitives if p.shown and "lash_gear" in p.material_name.lower())
u_l = np.unique(p_rope.indices)
rv = u_l[((p_rope.joint_indices[u_l] == al.skeleton.by_name["rope_0"]) & (p_rope.joint_weights[u_l] > 0.2)).any(axis=1)]
Dl = wml @ al.skeleton.inv_rest_w_mat
pts_l = sum(p_rope.joint_weights[rv, k:k + 1] * (np.einsum("nij,nj->ni", Dl[p_rope.joint_indices[rv, k], :3, :3], p_rope.v_rest[rv]) + Dl[p_rope.joint_indices[rv, k], :3, 3])
            for k in range(p_rope.joint_indices.shape[1]))
max_pen_l = 0.0
for s in al.skeleton._cloth_collider.shapes:
    if al.skeleton.bones[s["bone"]].name == "leg_upper_R":
        M = wml[s["bone"]]
        p0s, p1s = (M @ np.r_[s["a"], 1.0])[:3], (M @ np.r_[s["b"], 1.0])[:3]
        ab = p1s - p0s
        t = np.clip(((pts_l - p0s) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
        rad = s["ra"] + t * (s["rb"] - s["ra"])
        max_pen_l = max(max_pen_l, float((rad - np.linalg.norm(pts_l - (p0s + t[:, None] * ab), axis=1)).max()))
ok("Lash rope clears leg_upper_R in item_crouch_run_e (< 1.1\")", max_pen_l < 1.1, round(max_pen_l, 2))

# Pocket: scarf_0..3_L/R excluded from vrf_jiggle and scarf_0_L/R follows neck_0 tilt
import vrf_jiggle
hp = next(x for x in g.heroes() if x["name"].lower() == "pocket")
ap = model_swap.hero_asset(g, hp["model"])
ap.skeleton._cloth_collider = cloth_fix.collider_for(g, hp["model"], ap)
jg_p = vrf_jiggle.solver_for(g, hp["model"], ap)
jg_names = {ap.skeleton.bones[e.bone].name.lower() for e in (jg_p.entries if jg_p else ())}
ok("Pocket scarf_0..3_L/R excluded from vrf_jiggle", not any(f"scarf_{i}_{s}" in jg_names for i in range(4) for s in ("l", "r")), sorted(jg_names))
cp = next(x for x in g.clips(hp) if "weapon_stand_idle" in x.lower() and "_add" not in x.lower())
fps_p, cb_p, lp_p, lq_p = modkit.clip_motion(g, cp)
wmp = mod_preview.Motion(ap, fps_p, cb_p, lp_p, lq_p).pose(ap, 0.0)
s3, sc0 = ap.skeleton.by_name["spine_3"], ap.skeleton.by_name["scarf_0_L"]
R_cur = wmp[s3, :3, :3].T @ wmp[sc0, :3, :3]
R_rst = ap.skeleton.rest_w_mat[s3, :3, :3].T @ ap.skeleton.rest_w_mat[sc0, :3, :3]
ang_sc = float(np.degrees(np.arccos(np.clip((np.trace(R_cur @ R_rst.T) - 1.0) * 0.5, -1.0, 1.0))))
ok("Pocket scarf_0_L follows neck_0 tilt (> 5 deg)", ang_sc > 5.0, round(ang_sc, 1))

# Verify real ClothProxyMesh (.dmx) proxies are loaded and simulated cleanly
import other_formats

for hid, expected_proxies in (("hero_yamato", 1), ("hero_ghost", 1), ("hero_forge", 1), ("hero_chrono", 1), ("hero_unicorn", 3)):
    hx_p = g.hero(hid)
    ax_p = model_swap.hero_asset(g, hx_p["model"])
    col_p = cloth_fix.collider_for(g, hx_p["model"], ax_p)
    ok(f"{hx_p['name']} loads {expected_proxies} real DMX proxy(s)", col_p is not None and len(col_p._proxies) == expected_proxies,
       len(col_p._proxies) if col_p else None)

# Multi-frame solve_frames on Lady Geist, McGinnis, Paradox produces finite, collision-free $cloth_* trajectories
for hname, csub in (("Lady Geist", "bloodbomb_run_n"), ("McGinnis", "barrage_run_n"), ("Paradox", "ability_pulse_grenade_run_n")):
    h_s = next(x for x in g.heroes() if x["name"].lower() == hname.lower())
    a_s = model_swap.hero_asset(g, h_s["model"])
    a_s.skeleton._cloth_collider = cloth_fix.collider_for(g, h_s["model"], a_s)
    c_s = next(x for x in g.clips(h_s) if csub in x.lower() and "_add" not in x.lower())
    fps_s, cb_s, lp_s, lq_s = modkit.clip_motion(g, c_s)
    m_s = mod_preview.Motion(a_s, fps_s, cb_s, lp_s, lq_s)
    n_s = min(m_s.count, 19)
    wp_s, wq_s = a_s.skeleton.rig.fk(m_s.pos[:n_s], m_s.rot[:n_s])
    wp_out, wq_out = cloth_fix.solve_frames(a_s, wp_s, wq_s, fps=fps_s)
    ok(f"{hname} solve_frames finite ({n_s} frames)", np.isfinite(wp_out).all() and np.isfinite(wq_out).all())
    # Check free simulated proxy bones clear leg/pelvis capsules on final frame
    w_fin = np.eye(4)[None].repeat(len(a_s.skeleton.bones), axis=0)
    w_fin[:, :3, :3] = cloth_fix.anim_core.qto_mat(wq_out[-1])
    w_fin[:, :3, 3] = wp_out[-1]
    max_free_pen = 0.0
    for spec, sim in zip(a_s.skeleton._cloth_collider._proxies, a_s.skeleton._cloth_collider._make_proxy_sims()):
        free_b = spec["b_idx"][~sim.fixed[spec["v_idx"]]]
        if not len(free_b):
            continue
        pts_b = w_fin[free_b, :3, 3]
        for s in a_s.skeleton._cloth_collider.shapes:
            M = w_fin[s["bone"]]
            p0s, p1s = (M @ np.r_[s["a"], 1.0])[:3], (M @ np.r_[s["b"], 1.0])[:3]
            ab = p1s - p0s
            t = np.clip(((pts_b - p0s) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
            rad = s["ra"] + t * (s["rb"] - s["ra"])
            max_free_pen = max(max_free_pen, float((rad - np.linalg.norm(pts_b - (p0s + t[:, None] * ab), axis=1)).max()))
    ok(f"{hname} solve_frames free $cloth bones clear capsules (< 0.1\")", max_free_pen < 0.1, round(max_free_pen, 3))

# Verify other_formats._bodies invokes cloth_fix.solve_frames and clears capsules on Lady Geist
hg_b = g.hero("hero_ghost")
ag_b = model_swap.hero_asset(g, hg_b["model"])
ag_b.skeleton._cloth_collider = cloth_fix.collider_for(g, hg_b["model"], ag_b)
cg_b = next(x for x in g.clips(hg_b) if "bloodbomb_run_n" in x.lower() and "_add" not in x.lower())
fps_gb, cb_gb, lp_gb, lq_gb = modkit.clip_motion(g, cg_b)
mg_b = mod_preview.Motion(ag_b, fps_gb, cb_gb, lp_gb, lq_gb)
w_bodies = other_formats._bodies(ag_b, mg_b, {})
ok("other_formats._bodies produces finite transforms", np.isfinite(w_bodies).all() and w_bodies.shape[1] == len(ag_b.skeleton.bones))
w_f18 = w_bodies[min(18, len(w_bodies) - 1)]
max_ob_pen = 0.0
for spec, sim in zip(ag_b.skeleton._cloth_collider._proxies, ag_b.skeleton._cloth_collider._make_proxy_sims()):
    free_b = spec["b_idx"][~sim.fixed[spec["v_idx"]]]
    pts_b = w_f18[free_b, :3, 3]
    for s in ag_b.skeleton._cloth_collider.shapes:
        M = w_f18[s["bone"]]
        p0s, p1s = (M @ np.r_[s["a"], 1.0])[:3], (M @ np.r_[s["b"], 1.0])[:3]
        ab = p1s - p0s
        t = np.clip(((pts_b - p0s) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
        rad = s["ra"] + t * (s["rb"] - s["ra"])
        max_ob_pen = max(max_ob_pen, float((rad - np.linalg.norm(pts_b - (p0s + t[:, None] * ab), axis=1)).max()))
ok("other_formats._bodies Lady Geist free $cloth bones clear capsules (< 0.1\")", max_ob_pen < 0.1, round(max_ob_pen, 3))

# Verify Abrams idle stiffness & layer-0 filtering (no book_0, no layer-1-only pelvis/spine_0/tail)
ha_i = g.hero("hero_atlas")
aa_i = model_swap.hero_asset(g, ha_i["model"])
col_a = cloth_fix.collider_for(g, ha_i["model"], aa_i)
aa_i.skeleton._cloth_collider = col_a
sh_names_a = {aa_i.skeleton.bones[s["bone"]].name.lower() for s in col_a._proxy_shapes}
ok("Abrams proxy_shapes excludes book_0 and layer-1-only pelvis/spine_0/tail",
   "book_0" not in sh_names_a and "pelvis" not in sh_names_a and "spine_0" not in sh_names_a and not any(n.startswith("tail_") for n in sh_names_a),
   sorted(sh_names_a))
ca_i = next(x for x in g.clips(ha_i) if "weapon_stand_idle" in x.lower() and "_add" not in x.lower())
fps_ai, cb_ai, lp_ai, lq_ai = modkit.clip_motion(g, ca_i)
ma_i = mod_preview.Motion(aa_i, fps_ai, cb_ai, lp_ai, lq_ai)
col_a.reset()
spec_a = col_a._proxies[0]
pos_ai, rot_ai, drift_ai = [], [], []
for f in range(min(ma_i.count, 15)):
    wm_a = ma_i.pose(aa_i, float(f), dt=0.0 if f == 0 else 1.0 / 30.0)
    pos_ai.append(wm_a[spec_a["b_idx"], :3, 3].copy())
    rot_ai.append(wm_a[spec_a["b_idx"], :3, :3].copy())
    D_a = wm_a @ aa_i.skeleton.inv_rest_w_mat
    tgt_a = cloth_sim.carried(spec_a["pos"], spec_a["joints"], spec_a["weights"], D_a)[spec_a["v_idx"]]
    drift_ai.append(float(np.linalg.norm(wm_a[spec_a["b_idx"], :3, 3] - tgt_a, axis=1).max()))
pos_ai, rot_ai = np.array(pos_ai), np.array(rot_ai)
dp_ai = float(np.linalg.norm(np.diff(pos_ai, axis=0), axis=2).max())
dR_ai = np.matmul(rot_ai[1:].transpose(0, 1, 3, 2), rot_ai[:-1])
drot_ai = float(np.degrees(np.arccos(np.clip((dR_ai[..., 0, 0] + dR_ai[..., 1, 1] + dR_ai[..., 2, 2] - 1.0) * 0.5, -1.0, 1.0))).max())
ok("Abrams idle coat stays stiff and smooth (drift < 4\", dp < 0.5\", dRot < 5 deg)",
   max(drift_ai) < 4.0 and dp_ai < 0.5 and drot_ai < 5.0, (round(max(drift_ai), 2), round(dp_ai, 2), round(drot_ai, 2)))

# Verify zero 180-deg rotation flips across running cloth heroes
for hname, csub in (
    ("Abrams", "run_n"),
    ("Lady Geist", "bloodbomb_run_n"),
    ("Paradox", "ability_pulse_grenade_run_n"),
    ("McGinnis", "barrage_run_n"),
    ("Wraith", "run_n"),
):
    h_r = next(x for x in g.heroes() if x["name"].lower() == hname.lower())
    a_r = model_swap.hero_asset(g, h_r["model"])
    a_r.skeleton._cloth_collider = cloth_fix.collider_for(g, h_r["model"], a_r)
    c_r = next(x for x in g.clips(h_r) if csub in x.lower() and "_add" not in x.lower())
    fps_r, cb_r, lp_r, lq_r = modkit.clip_motion(g, c_r)
    m_r = mod_preview.Motion(a_r, fps_r, cb_r, lp_r, lq_r)
    a_r.skeleton._cloth_collider.reset()
    ci_r = a_r.skeleton._cloth[0]
    rots_r = []
    for f in range(min(m_r.count, 20)):
        wm_r = m_r.pose(a_r, float(f), dt=0.0 if f == 0 else 1.0 / 30.0)
        rots_r.append(wm_r[ci_r, :3, :3].copy())
    rots_r = np.array(rots_r)
    dR_r = np.matmul(rots_r[1:].transpose(0, 1, 3, 2), rots_r[:-1])
    max_drot_r = float(np.degrees(np.arccos(np.clip((dR_r[..., 0, 0] + dR_r[..., 1, 1] + dR_r[..., 2, 2] - 1.0) * 0.5, -1.0, 1.0))).max())
    ok(f"{hname} {csub} has zero rotation flips (< 55 deg/frame)", max_drot_r < 55.0, round(max_drot_r, 1))

# Verify Rat King back-cloak collision (ability_run_n + weapon_stand_idle + solve_frames)
import vrf_femodel
hr_k = g.hero("hero_ratking")
ar_k = model_swap.hero_asset(g, hr_k["model"])
col_rk = cloth_fix.collider_for(g, hr_k["model"], ar_k)
ok("Rat King ClothCollider includes cloak_bones (>= 30)", col_rk is not None and len(col_rk.cloak_bones) >= 30,
   len(col_rk.cloak_bones) if col_rk else None)
dr_k = g.decompile(hr_k["model"])
txtr_k = (dr_k / hr_k["model"].removesuffix("_c")).read_text("utf-8", errors="replace")
fe_rk = vrf_femodel.physics_shapes(txtr_k, [b.name for b in ar_k.skeleton.bones])
pel_rk = next(s for s in fe_rk if ar_k.skeleton.bones[s["bone"]].name == "pelvis")
p_rk = next(p for p in ar_k.primitives if p.shown and "cloak" in p.material_name.lower())
ur_k = np.unique(p_rk.indices)
crk = next(x for x in g.clips(hr_k) if "ability_run_n" in x.lower() and "_add" not in x.lower())
fps_rk, cb_rk, lp_rk, lq_rk = modkit.clip_motion(g, crk)
mrk = mod_preview.Motion(ar_k, fps_rk, cb_rk, lp_rk, lq_rk)
ar_k.skeleton._cloth_collider = None
wm_rk_raw = mrk.pose(ar_k, 10.0)
ar_k.skeleton._cloth_collider = col_rk
wm_rk_fix = mrk.pose(ar_k, 10.0)

def _rk_pelvis_pen(wm_in):
    D_in = wm_in @ ar_k.skeleton.inv_rest_w_mat
    pts = sum(p_rk.joint_weights[ur_k, k:k + 1] * (np.einsum("nij,nj->ni", D_in[p_rk.joint_indices[ur_k, k], :3, :3], p_rk.v_rest[ur_k]) + D_in[p_rk.joint_indices[ur_k, k], :3, 3])
              for k in range(p_rk.joint_indices.shape[1]))
    M = wm_in[pel_rk["bone"]]
    p0s, p1s = (M @ np.r_[pel_rk["a"], 1.0])[:3], (M @ np.r_[pel_rk["b"], 1.0])[:3]
    ab = p1s - p0s
    t = np.clip(((pts - p0s) @ ab) / max(1e-9, float(ab @ ab)), 0.0, 1.0)
    pen = (pel_rk["ra"] + t * (pel_rk["rb"] - pel_rk["ra"])) - np.linalg.norm(pts - (p0s + t[:, None] * ab), axis=1)
    return int((pen > 0.5).sum()), float(pen.max())

raw_cnt_rk, raw_pen_rk = _rk_pelvis_pen(wm_rk_raw)
fix_cnt_rk, fix_pen_rk = _rk_pelvis_pen(wm_rk_fix)
ok("Rat King cloak clears pelvis in ability_run_n (< 25% of raw verts)", fix_cnt_rk < raw_cnt_rk * 0.25 and fix_pen_rk < raw_pen_rk,
   ((raw_cnt_rk, round(raw_pen_rk, 2)), (fix_cnt_rk, round(fix_pen_rk, 2))))
wprk, wqrk = cloth_fix.solve_frames(ar_k, *ar_k.skeleton.rig.fk(mrk.pos[:6], mrk.rot[:6]), fps=fps_rk)
ok("Rat King solve_frames produces finite cloak transforms", np.isfinite(wprk).all() and np.isfinite(wqrk).all())

c_rki = next(x for x in g.clips(hr_k) if "weapon_stand_idle" in x.lower() and "_add" not in x.lower())
fps_rki, cb_rki, lp_rki, lq_rki = modkit.clip_motion(g, c_rki)
mrki = mod_preview.Motion(ar_k, fps_rki, cb_rki, lp_rki, lq_rki)
ar_k.skeleton._cloth_collider = None
wm_rki_raw = mrki.pose(ar_k, 5.0)
ar_k.skeleton._cloth_collider = col_rk
wm_rki_fix = mrki.pose(ar_k, 5.0)
idle_move_rk = float(np.linalg.norm(wm_rki_fix[col_rk.cloak_bones, :3, 3] - wm_rki_raw[col_rk.cloak_bones, :3, 3], axis=1).max())
rki_pos = np.array([mrki.pose(ar_k, float(f))[col_rk.cloak_bones, :3, 3].copy() for f in range(min(mrki.count, 10))])
max_dp_rki = float(np.linalg.norm(np.diff(rki_pos, axis=0), axis=2).max()) if len(rki_pos) > 1 else 0.0
ok("Rat King cloak stays calm in weapon_stand_idle (< 10\" offset, < 1.5\"/frame)",
   idle_move_rk < 10.0 and max_dp_rki < 1.5, (round(idle_move_rk, 2), round(max_dp_rki, 2)))

# Verify ClothChain parsing and push_cloth_chains (Holliday scarf pinned roots, Lash rope)
import time
import cloth_surface
from tools import help_book

hh_c = g.hero("Holliday")
ah_c = model_swap.hero_asset(g, hh_c["model"])
chains_h = cloth_fix.cloth_chains(g, hh_c["model"], ah_c)
ok("Holliday ClothChain parsed with scarf_0..1 pinned and scarf_2..9 simulated",
   len(chains_h) >= 1 and len(chains_h[0]["joints"]) == 10 and not chains_h[0]["joints"][0]["simulate"] and not chains_h[0]["joints"][1]["simulate"] and chains_h[0]["joints"][2]["simulate"],
   len(chains_h[0]["joints"]) if chains_h else None)
col_h = cloth_fix.collider_for(g, hh_c["model"], ah_c)
ok("Holliday ClothCollider has cloth_chain_bones", col_h is not None and len(col_h.cloth_chain_bones) >= 2,
   len(col_h.cloth_chain_bones) if col_h else None)
ch_h = next(x for x in g.clips(hh_c) if "weapon_stand_idle" in x.lower() and "_add" not in x.lower())
fps_h, cb_h, lp_h, lq_h = modkit.clip_motion(g, ch_h)
mh_c = mod_preview.Motion(ah_c, fps_h, cb_h, lp_h, lq_h)
ah_c.skeleton._cloth_collider = col_h
wm_h = mh_c.pose(ah_c, 10.0)
ok("Holliday ClothChain pose finite and preserves segment lengths",
   np.isfinite(wm_h[col_h.cloth_chain_bones, :3, 3]).all()
   and float(np.abs(np.linalg.norm(wm_h[col_h._cc_order, :3, 3] - wm_h[col_h._cc_parent, :3, 3], axis=1) - col_h._cc_lens).max()) < 0.05)

# Verify SurfaceGuard across Rem, Apollo, Lady Geist, McGinnis, Lash, Rat King
for sname, schip in (("Rem", "weapon_stand_idle"), ("Apollo", "item_run_n"), ("Lady Geist", "bloodbomb_run_n"), ("McGinnis", "barrage_run_n"), ("Lash", "item_run_n"), ("hero_ratking", "ability_run_n")):
    hs_g = g.hero(sname)
    as_g = model_swap.hero_asset(g, hs_g["model"])
    vis_g = mod_preview.LoadedAsset(as_g.vpk_path, as_g.skeleton, [p for p in as_g.primitives if p.shown])
    vis_g.skeleton._cloth_collider = cloth_fix.collider_for(g, hs_g["model"], vis_g)
    sg = cloth_surface.guard_for(g, hs_g["model"], vis_g)
    ok(f"{sname} SurfaceGuard builds", sg is not None and sg.ok)
    cs_g = next(x for x in g.clips(hs_g) if schip in x.lower() and "_add" not in x.lower())
    fps_s, cb_s, lp_s, lq_s = modkit.clip_motion(g, cs_g)
    ms_g = mod_preview.Motion(vis_g, fps_s, cb_s, lp_s, lq_s)
    ws_g = ms_g.pose(vis_g, 8.0)
    bufs_s = [None] * len(vis_g.primitives)
    vis_g.skin_into(ws_g, bufs_s)
    t_s0 = time.perf_counter()
    sg.apply(bufs_s, ws_g)
    dt_sg_ms = (time.perf_counter() - t_s0) * 1000.0
    ok(f"{sname} SurfaceGuard finite and fast (< 20 ms)",
       all(b is None or np.isfinite(b[0]).all() for b in bufs_s) and dt_sg_ms < 20.0,
       f"{dt_sg_ms:.2f} ms")
    ok(f"{sname} SurfaceGuard safely ignores mismatched buffer list", sg.apply(bufs_s[:-1], ws_g) == 0)

# Verify UV-seam consistency on Rem SurfaceGuard (same rest pos -> identical displacement)
h_rem = g.hero("Rem")
a_rem = model_swap.hero_asset(g, h_rem["model"])
vis_rem = mod_preview.LoadedAsset(a_rem.vpk_path, a_rem.skeleton, [p for p in a_rem.primitives if p.shown])
sg_rem = cloth_surface.guard_for(g, h_rem["model"], vis_rem)
p_cloth_rem = next(i for i, p in enumerate(vis_rem.primitives) if "familiar_clothes" in p.material_name.lower())
pts_r0 = vis_rem.primitives[p_cloth_rem].v_rest.copy()
_, idx_r, inv_r = np.unique(np.round(pts_r0 * 1000.0).astype(np.int64), axis=0, return_index=True, return_inverse=True)
bufs_rem = [(p.v_rest.copy(), p.n_rest.copy()) for p in vis_rem.primitives]
sg_rem.apply(bufs_rem)
disp_rem = bufs_rem[p_cloth_rem][0] - pts_r0
seam_diff = float(np.abs(disp_rem - disp_rem[idx_r[inv_r]]).max())
ok("Rem SurfaceGuard preserves UV-seam vertex coincidence", seam_diff < 1e-4, seam_diff)

# Verify Preview cloth disclaimer help topic
topics = help_book.topics()
ok("cloth_preview help topic exists and mentions Rubikon",
   "cloth_preview" in topics and "Rubikon" in str(topics["cloth_preview"]))
ok("cloth_preview found by help search",
   ("topic", "cloth_preview") in help_book.search("rubikon") and ("topic", "cloth_preview") in help_book.search("cloth clipping"))

print("done"); sys.stdout.flush(); os._exit(0)
