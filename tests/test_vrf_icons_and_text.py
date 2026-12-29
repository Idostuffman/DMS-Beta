"""VRF binary icon reader/exporter/importer & Game Text editor tests."""
from base import *
import numpy as np
from PIL import Image
import dmm, drawing, game_text, vrf_icons

g = modkit.Game()

# 1. VRF .vsvg_c direct reader
svg_rel = "panorama/images/upgrades/lock_icon.vsvg_c"
svg_txt = vrf_icons.read_vsvg(g.read(svg_rel))
ok("vrf_icons.read_vsvg reads SVG", "<svg" in svg_txt and "</svg>" in svg_txt)

# 2. VRF .vtex_c header & pixel decode vs Source2Viewer-CLI (BGRA8888 exact, DXT5 header + fallback)
item_vtex = sorted(f for f in g.files if f.startswith(("panorama/images/items/", "panorama/images/upgrades/")) and f.endswith(".vtex_c"))
bgra_rel = next((f for f in item_vtex if (h := vrf_icons.read_vtex_header(g.read(f))) and h["format_id"] == 28), "")
dxt5_rel = next((f for f in item_vtex if (h := vrf_icons.read_vtex_header(g.read(f))) and h["format_id"] == 2), "")
ok("found BGRA8888 and DXT5 item icons", bool(bgra_rel) and bool(dxt5_rel), (bgra_rel, dxt5_rel))

im_fast = vrf_icons.decode_vtex(g.read(bgra_rel))
ok("BGRA8888 decodes cleanly", im_fast is not None and im_fast.size[0] > 0)
cli_dir = T / "cli_BGRA8888"
cli_dir.mkdir(exist_ok=True)
g._cli("-i", str(g.pak), "-f", bgra_rel, "-o", str(cli_dir) + "/", "-d", "--game", str(g.dir), "-q")
cli_png = next(cli_dir.rglob("*.png"))
with Image.open(cli_png) as im_cli:
    a = np.asarray(im_fast.convert("RGBA"), dtype=np.int16)
    b = np.asarray(im_cli.convert("RGBA"), dtype=np.int16)
    diff = int(np.abs(a - b).max())
ok("BGRA8888 matches Source2Viewer-CLI pixels", diff == 0, diff)
ok("DXT5 header parsed and texture_png falls back to CLI cleanly", vrf_icons.read_vtex_header(g.read(dxt5_rel))["format"] == "DXT5" and vrf_icons.decode_vtex(g.read(dxt5_rel)) is None)

# 3. Item catalog + pack export/import
cat = vrf_icons.item_catalog(g)
ok("item_catalog lists 200+ named items", len(cat) >= 200, len(cat))
pack_dir = T / "icon_pack"
_, cnt = vrf_icons.export_pack(g, [(cat[0]["path"], cat[0]["label"]), (svg_rel, "Lock Icon")], pack_dir)
ok("export_pack writes png + svg + manifest", cnt == 2 and (pack_dir / "icon_pack.json").is_file() and any(pack_dir.glob("*.svg")) and any(pack_dir.glob("*.png")))
imp = vrf_icons.import_pack(pack_dir, {})
ok("import_pack matches exported icons", len(imp) == 2 and {x[0] for x in imp} == {cat[0]["path"], svg_rel})

# 4. Game text localization catalog + patch + build + DMM check
ok("english language listed", "english" in game_text.languages(g))
abrams = g.hero("hero_atlas")
hero_rows = game_text.catalog(g, hero=abrams, category="hero")
load_rows = game_text.catalog(g, category="loading")
menu_rows = game_text.catalog(g, category="menu")
item_rows = game_text.catalog(g, category="items")
ok("game_text categories populated", all(len(x) > 5 for x in (hero_rows, load_rows, menu_rows, item_rows)),
   (len(hero_rows), len(load_rows), len(menu_rows), len(item_rows)))

lore_row = next(r for r in hero_rows if r["token"] == "hero_atlas_lore")
e_txt = {"id": "t1", "type": "text", "path": lore_row["file"], "changes": {lore_row["token"]: 'Custom "Abrams" Lore\nLine 2'}}
built_map = modkit.build_edit(g, e_txt, lambda *_a: None)
raw_out = built_map[lore_row["file"]]
ok("built localization preserves UTF-8 BOM", raw_out.startswith(b"\xef\xbb\xbf"))
parsed_back = dict(game_text.parse_tokens(raw_out.decode("utf-8-sig")))
ok("patched token round-trips", parsed_back[lore_row["token"]] == 'Custom "Abrams" Lore\nLine 2')

proj = {**modkit.new_project("Text Mod"), "edits": [e_txt]}
vpk = modkit.build(proj, T / "text_mod.vpk", lambda *_a: None, g)
zpath = T / "text_mod.zip"
dmm.write_zip(zpath, [(vpk, "text_mod_dir.vpk")])
pts = dmm.check(zpath, g, "Text Mod", [])
ok("text mod passes dmm.check()", dmm.ready(pts), [(p.state, p.text) for p in pts])

# 5. UI tests: PicturesPage Items & shop + TextWindow
w = make((1400, 860))
idle(w)
w.show_page("pictures")
P = w.pages["pictures"]
P.show_group("Items and shop")
idle(w)
ok("PicturesPage Items and shop uses localized labels", P.list.count() > 200 and any("·" in P.list.item(i).text() for i in range(min(20, P.list.count()))))
shot(w, "pictures_items")

w.open_text()
TW = w.text_win
TW.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
idle(w)
ok("TextWindow opens with Selected Hero rows", TW.isVisible() and TW.list.count() > 5)
TW.ed_new.setPlainText("Edited hero text for test")
TW._apply()
idle(w)
ok("TextWindow saves text edit into studio", any(e["type"] == "text" for e in w.studio.edits))
shot(TW, "text_window")
TW._reset_all()
idle(w)
ok("TextWindow resets all text cleanly", not any(e["type"] == "text" for e in w.studio.edits))
TW.close()

print("done"); sys.stdout.flush(); os._exit(0)
