"""Writes app/hud/scene.json: who is on the screen in one real match. Only names, states and values; how it looks comes from the installed game."""
import json, re, sys
from pathlib import Path
sys.path[:0] = ["tools", "tools/hud_capture", "."]
import rd

WANT = {"health_and_abilities_container", "crosshair", "minimap_persp", "TopBar", "hudActivePlayerStats", "DataFeed", "gold_and_ap_container", "ModsContainer", "AbilitiesContainer", "Chat"}
LEAVE = {"HoverPanel", "HoverPanelAccurate", "ChatContainer", "QuadrantPulses", "MinimapTargetingReticle", "unit_target_container", "lock_on_container", "button_hints_container", "ItemBarGraph", "minimap_blur", "StretBrawlContainer"}
KEYS = {"position": "position", "width": "width", "height": "height", "clip": "clip", "transform": "transform", "zIndex": "z-index", "opacity": "opacity", "washColor": "wash-color", "visibility": "visibility"}


def nodes(run=-1):
    out = {}
    for p in rd.runs()[run]["p"]:
        if "o" in p:
            out[p["i"]] = p
    return out


def scene(by):
    kids = {}
    for i, p in by.items():
        if p["v"] or p["par"] < 0:
            kids.setdefault(p["par"], []).append(i)
    layouts = []

    def has(i):
        return by[i]["id"] in WANT or any(has(k) for k in kids.get(i, []))

    def make(i, inside):
        p = by[i]
        inside = inside or p["id"] in WANT
        lay = p["o"].get("layoutfile", "").replace("\\", "/")
        if lay not in layouts:
            layouts.append(lay)
        st = {KEYS[k]: " ".join(str(v).split()) for k, v in p["s"].items() if k in KEYS}
        if "position" in st and not re.search(r"[1-9]", st["position"]):
            st.pop("position")
        for k in ("width", "height"):
            if k in st and p["o"].get("paneltype") in ("CitadelHud",):
                st.pop(k)
        n = {"t": p["o"].get("paneltype", "Panel"), "l": layouts.index(lay), "i": i}
        if p["id"]:
            n["id"] = p["id"]
        if p["c"]:
            n["c"] = " ".join(p["c"])
        if p["o"].get("text"):
            n["s"] = p["o"]["text"]
        if st:
            n["st"] = st
        below = [make(k, inside) for k in kids.get(i, []) if by[k]["id"] not in LEAVE and (inside or has(k))]
        if below:
            n["k"] = below
        return n
    root = make(min(by), False)
    return {"layouts": layouts, "root": root}


def find(n, want):
    return n if want(n) else next((f for k in n.get("k", []) if (f := find(k, want))), None)


def keep(new, old):
    """What the read-out can't tell: the lanes' lines, which the game draws by itself, and an example chat (a private match shows none)."""
    a = find(new["root"], lambda n: n.get("id") == "canvas" and "minimap" in new["layouts"][n["l"]])
    if a:
        a["lines"] = json.loads(Path("tools/hud_capture/lanes.json").read_text(encoding="utf-8"))
    a, b = (find(s["root"], lambda n: n.get("id") == "ChatMessages") for s in (new, old))
    if a and b and not a.get("k"):
        def use(n):
            lay = old["layouts"][n["l"]]
            if lay not in new["layouts"]:
                new["layouts"].append(lay)
            return {**n, "l": new["layouts"].index(lay), **({"k": [use(k) for k in n["k"]]} if n.get("k") else {})}
        a["k"] = [use(k) for k in b.get("k", [])]
    return new


if __name__ == "__main__":
    s = keep(scene(nodes()), json.loads(Path("app/hud/scene.json").read_text(encoding="utf-8")))
    Path("app/hud/scene.json").write_text(json.dumps(s, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(len(s["layouts"]), Path("app/hud/scene.json").stat().st_size)
