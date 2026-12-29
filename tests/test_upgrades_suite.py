"""Comprehensive tests for VRF jiggle/flex/femodel/sound ports, PBR shader, ability catalog, MMD/VRM/Rigify retargeting, audio FX + pack, and TextWindow rich preview."""
from base import *
import struct, wave
import numpy as np
import audio_fx, cloth_fix, model_swap, vrf_femodel, vrf_flex, vrf_icons, vrf_jiggle, vrf_sound
from app.text_window import render_preview_html
from tools import taunt_studio_pipeline as pipe

g = modkit.Game()

# 1. VRF JiggleBoneSolver
hm = g.hero("hero_vampirebat")
am = model_swap.hero_asset(g, hm["model"])
jg = vrf_jiggle.solver_for(g, hm["model"], am)
ok("vrf_jiggle solver created for Mina", jg is not None and len(jg.entries) > 0, len(jg.entries) if jg else 0)
wm = np.asarray(am.skeleton.rest_w_mat, dtype=np.float64).copy()
jg.evaluate(wm, 0.0)
wm[:, :3, 3] += np.array([2.0, 0.0, 0.0])
jg.evaluate(wm, 1.0 / 60.0)
ok("vrf_jiggle step produces finite matrices", np.isfinite(wm).all())

# 2. VRF FlexStateManager
mgr = vrf_flex.FlexStateManager(
    [vrf_flex.FlexController("smile", 0.0, 1.0), vrf_flex.FlexController("jaw", 0.0, 1.0)],
    [
        vrf_flex.FlexRule("M_Smile", [("FETCH1", "smile"), ("CONST", 0.5), ("MUL", None)]),
        vrf_flex.FlexRule("M_Combo", [("FETCH1", "smile"), ("FETCH1", "jaw"), ("COMBO", 2)]),
    ],
)
mgr.set_controller("smile", 0.8)
mgr.set_controller("jaw", 0.5)
res = mgr.evaluate()
ok("vrf_flex evaluates MUL & COMBO", abs(res["M_Smile"] - 0.4) < 1e-5 and abs(res["M_Combo"] - 0.4) < 1e-5, res)

# 3. VRF FeModel / PhysicsShapeCapsule extractor
vmdl_txt = next(iter(g.decompile(hm["model"]).rglob("*.vmdl"))).read_text("utf-8", errors="replace")
ps = vrf_femodel.physics_shapes(vmdl_txt, [b.name for b in am.skeleton.bones])
ok("vrf_femodel extracts Mina PhysicsShapeCapsules", len(ps) >= 15, len(ps))
bs = cloth_fix.body_shapes(g, hm["model"], am)
ok("cloth_fix.body_shapes uses Mina physics capsules", len(bs) > 0)

# 4. VRF Sound header reader (synthetic v4 DATA + real Deadlock v5 sound_loops)
hdr_data = struct.pack("<IIIIIii", 44100, 0, 2, 4, 88200, 0, 88200)
boff, bcnt = 16 - 8, 1
blk_entry = b"DATA" + struct.pack("<II", 8, len(hdr_data))
syn_vsnd = struct.pack("<IHHII", 16 + 12 + len(hdr_data), 12, 4, boff, bcnt) + blk_entry + hdr_data
parsed_snd = vrf_sound.read_vsnd_header(syn_vsnd)
ok("vrf_sound parses v4 DATA header", parsed_snd is not None and parsed_snd["loops"] and abs(parsed_snd["duration"] - 2.0) < 1e-4, parsed_snd)
real_snd = next(f for f in g.files if f.endswith(".vsnd_c"))
ok("game.sound_loops runs cleanly on v5 sound", isinstance(g.sound_loops(real_snd), bool))

# 5. Ability catalog
ab_cat = vrf_icons.ability_catalog(g)
ok("ability_catalog lists 100+ abilities", len(ab_cat) >= 100, len(ab_cat))
ok("ability_catalog has hero + slot labels", any("Abrams" in x["label"] and "(1)" in x["label"] for x in ab_cat))

# 6. MMD, VRM, Rigify bone retargeting maps
deadlock_bones = {"pelvis", "head", "arm_upper_L", "arm_upper_R", "leg_upper_L", "leg_upper_R", "spine_0", "hand_L"}
mmd_src = ["センター", "頭", "左腕", "右腕", "左足", "右足", "上半身", "左手首"]
vrm_src = ["J_Bip_C_Hips", "J_Bip_C_Head", "J_Bip_L_UpperArm", "J_Bip_R_UpperArm", "J_Bip_L_UpperLeg", "J_Bip_R_UpperLeg"]
rig_src = ["DEF-spine", "DEF-spine.006", "DEF-upper_arm.L", "DEF-upper_arm.R", "DEF-thigh.L", "DEF-thigh.R"]
ok("MMD bone map resolves core", {"pelvis", "head", "arm_upper_L", "arm_upper_R", "leg_upper_L", "leg_upper_R"} <= set(pipe._resolve_bone_map(mmd_src, deadlock_bones)))
ok("VRM bone map resolves core", {"pelvis", "head", "arm_upper_L", "arm_upper_R", "leg_upper_L", "leg_upper_R"} <= set(pipe._resolve_bone_map(vrm_src, deadlock_bones)))
ok("Rigify bone map resolves core", {"pelvis", "head", "arm_upper_L", "arm_upper_R", "leg_upper_L", "leg_upper_R"} <= set(pipe._resolve_bone_map(rig_src, deadlock_bones)))

# 7. Audio FX DSP & Sound Pack Export/Import
wav_in, wav_out = T / "in.wav", T / "out.wav"
t_arr = np.linspace(0.0, 0.5, 22050, endpoint=False)
sig = (np.sin(2.0 * np.pi * 440.0 * t_arr) * 8000.0).astype(np.int16)
with wave.open(str(wav_in), "wb") as wf:
    wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(44100); wf.writeframes(sig.tobytes())
modkit.write_wav(wav_in, wav_out, False, volume=1.0, pitch=4.0, radio=True, normalize=True, fade_in=0.05, fade_out=0.05)
ok("audio_fx + write_wav produces valid processed WAV", wav_out.is_file() and wav_out.stat().st_size > 1000)

cat_snd = g.sounds()
rows_ab = [r for r in cat_snd.search("", "hero_atlas") if not r.locked and r.files][:2]
sp_dir = T / "sound_pack"
_, scnt = modkit.export_sound_pack(g, rows_ab, sp_dir)
matched_sp = modkit.import_sound_pack(sp_dir, {})
ok("sound_pack export & import round-trips", scnt == len(rows_ab) and len(matched_sp) == len(rows_ab), (scnt, len(matched_sp)))

# 8. TextWindow rich-text preview & UI screenshots
html_out = render_preview_html('Gain <span class="highlight">+25% Fire Rate</span> on {g:citadel_binding:\'Reload\'}')
ok("render_preview_html formats highlight & binding", "#f0b43c" in html_out and "[Reload]" in html_out, html_out)

w = make((1400, 860))
idle(w)
w.preview.vp.makeCurrent()
prog = w.preview.vp._compile_pbr_shader()
ok("PBR shader compiled on PreviewViewport", prog > 0, prog)
shot(w, "viewport_pbr")

w.show_page("pictures")
P = w.pages["pictures"]
P.show_group("Abilities")
idle(w)
ok("PicturesPage Abilities uses localized names", P.list.count() > 100 and any("·" in P.list.item(i).text() for i in range(min(20, P.list.count()))))
shot(w, "pictures_abilities")

w.show_page("sounds")
SP = w.pages["sounds"]
idle(w)
# Pick first unlocked sound item
for gi in range(SP.tree.topLevelItemCount()):
    grp = SP.tree.topLevelItem(gi)
    for ci in range(grp.childCount()):
        ch = grp.child(ci)
        key = ch.data(0, Qt.ItemDataRole.UserRole)
        if key and not SP._locked(SP.cat.index[key], ""):
            SP.tree.setCurrentItem(ch)
            break
    if SP.tree.currentItem():
        break
SP.import_sound(str(wav_in))
idle(w)
ok("SoundsPage shows Pitch/Radio/Norm/Fade & Pack buttons", SP.sl_pitch.isVisible() and SP.chk_radio.isVisible() and SP.b_export_pack.isVisible())
shot(w, "sounds_fx_pack")

w.open_text()
TW = w.text_win
TW.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
idle(w)
TW.ed_new.setPlainText('Reload faster with <span class="highlight">+30% Ammo</span> when pressing {g:citadel_binding:\'Reload\'}!')
idle(w)
ok("TextWindow live preview updates", "[Reload]" in TW.preview_box.toPlainText())
shot(TW, "text_window_preview")
TW.close()

# Animated textures & GIFs
from PIL import Image
from tools import anim_tex, part_edit, model_parts
from tools.kit_compile import Compiler
from app.setup_window import SetupWindow

gif_path = T / "anim_test.gif"
gif_frames = [Image.new("RGBA", (64, 64), (40 * i, 200 - 30 * i, 80 + 25 * i, 255)) for i in range(6)]
gif_frames[0].save(gif_path, save_all=True, append_images=gif_frames[1:], duration=100, loop=0)
ok("anim_tex detects animated GIF", anim_tex.is_animated(gif_path))
loaded_fr, loaded_fps = anim_tex.load_frames(gif_path)
ok("anim_tex loads all 6 frames at 10 fps", len(loaded_fr) == 6 and 9.0 <= loaded_fps <= 11.0, (len(loaded_fr), loaded_fps))
atlas, cols, rows, eff_fps = anim_tex.pack_flipbook(loaded_fr, loaded_fps)
ok("anim_tex packs 4x2 flipbook atlas", cols == 4 and rows == 2 and atlas.size == (256, 128), (cols, rows, atlas.size, eff_fps))
vvals = {}
anim_tex.apply_vmat_flipbook(vvals, cols, rows, eff_fps)
ok("anim_tex writes F_ENABLE_TEXTURE_TRANSFORMS & DynamicParams", vvals.get("F_ENABLE_TEXTURE_TRANSFORMS") == "1" and "DynamicParams" in str(vvals))

# Real CSDK compilation of animated GIF skin + animated GIF part decal
g_ab = w.game.hero("Abrams")
coat_mat = next(m for m in w.game.materials(g_ab["model"]) if "coat" in m.lower())
rel_gif = modkit.keep_import(str(gif_path))
built_gif = modkit.build_edit(w.game, {"type": "material", "path": coat_mat, "textures": {"TextureColor1": rel_gif}}, lambda _s: None)
ok("CSDK compiles animated GIF skin material",
   coat_mat in built_gif and any("abrams_coat_texturecolor1" in k for k in built_gif) and len(built_gif[coat_mat]) > 500,
   list(built_gif))

ab_asset = w.preview.look.asset
ab_pieces = model_parts.Parts(ab_asset)
coat_key = next(k for k, r in ab_pieces.regions.items() if "coat" in r.prim.material_name.lower())
coat_sel = {coat_key: np.ones(len(ab_pieces.regions[coat_key].tri), bool)}
plan_gif = part_edit.Plan(ab_pieces, [{"id": "p_gif", "name": "Coat", "sel": model_parts.pack(coat_sel), "prints": [{"file": rel_gif, "at": [0.0, 0.0, 40.0], "normal": [1.0, 0.0, 0.0], "width": 8.0}]}], set())
dress = plan_gif.dresses[0]
cc_gif = Compiler(w.game, lambda _s: None)
cc_gif.reset()
try:
    part_edit.write_material(w.game, cc_gif, dress, coat_mat, "models/heroes_wip/abrams/materials/abrams_coat_gif_test.vmat", {})
    out_decal = cc_gif.run(["models/heroes_wip/abrams/materials/abrams_coat_gif_test.vmat"])
    ok("CSDK compiles animated GIF part decal material", "models/heroes_wip/abrams/materials/abrams_coat_gif_test.vmat_c" in out_decal)
finally:
    cc_gif.clear()

# Preview TransportBar uniform button height
ok("TransportBar buttons have uniform >=24px height",
   w.preview.b_play.minimumHeight() >= 24 and w.preview.b_still.minimumHeight() >= 24 and w.preview.b_cloth_note.minimumHeight() >= 24)

# Guided SetupWindow for missing CSDK
su_dlg = SetupWindow(w, only=("csdk",))
su_dlg.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
su_dlg.lines["csdk"].show_state("")
su_dlg._busy.clear()
su_dlg._sum_up()
ok("SetupWindow(only=('csdk',)) auto-shows steps and Check again",
   not su_dlg.lines["csdk"].steps.isHidden() and "csdk-13" in su_dlg.lines["csdk"].prog.url and not su_dlg.b_again.isHidden())
su_dlg.close()

# Release workflow & credits checks
wf_txt = (R / ".github/workflows/release.yml").read_text(encoding="utf-8")
ok("GitHub Actions release workflow exists and calls build_release.py",
   "build_release.py --ci-viewer" in wf_txt and "action-gh-release" in wf_txt)
ok("build_release.py ships THIRD_PARTY_CREDITS.md",
   "THIRD_PARTY_CREDITS.md" in (R / "release/build_release.py").read_text(encoding="utf-8"))

print("done"); sys.stdout.flush(); os._exit(0)
