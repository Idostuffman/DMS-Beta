"""Game side of the taunts: modifiers, the Cosmetic-key ability, wheel entries and the wheel script."""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from typing import Any, Callable

from tools import taunt_heroes

HERO = "abrams"
WHEEL_LABEL = "Taunts"
WHEEL_PARENT_ID = 230
MAX_TAUNTS = 12
LOOP_LIMIT = 120.0
STOP_LABEL = "Stop Taunt"

ICON = "file://{images}/icons/icon_star.svg"


def state_name(tid: str) -> str:
    """What the hero's animation graph waits for."""
    return f"{HERO}_taunt_{tid}"


def modifier_name(tid: str, hero: str = "") -> str:
    """`hero`: only for a hero whose camera stands somewhere else than for the others."""
    return f"modifier_{hero or HERO}_taunt_{tid}"


def own_camera(t: dict[str, Any], hero: str) -> bool:
    return taunt_heroes.camera(t, hero) != taunt_heroes.camera(t)


taunt_seconds = taunt_heroes.seconds


AUTO_SLOT = -1
RESERVED_SLOT = 5


def wheel_slot(manifest: dict[str, Any]) -> int:
    """Ping-wheel slot (1-8) that opens the taunts; -1 = first empty slot, or 8 if all are used;"""
    try:
        slot = min(8, max(AUTO_SLOT, int(manifest.get("wheel_slot", AUTO_SLOT))))
        return AUTO_SLOT if slot == RESERVED_SLOT else slot
    except (TypeError, ValueError):
        return AUTO_SLOT


def _kv(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def wheel_labels(taunts: list[dict[str, Any]]) -> list[str]:
    """Text of every taunt on the wheel. The script finds taunts by it, so labels have to be unique."""
    out: list[str] = []
    for t in taunts:
        base = re.sub(r"\s+", " ", re.sub(r"[<>{}&]", "", str(t.get("title") or t["id"]))).strip().lstrip("#") or t["id"]
        label, n = base, 2
        while label.lower() in {x.lower() for x in (*out, WHEEL_LABEL, STOP_LABEL)}:
            label, n = f"{base} {n}", n + 1
        out.append(label)
    return out


def _modifier_body(t: dict[str, Any], duration: float | None, sound_kv: str, camera_kv: str) -> str:
    dur = f"m_flDuration = {duration:.2f}\n" if duration is not None else ""
    return (
        '_class = "modifier_base"\nm_bIsHidden = true\n'
        'm_nAttributes = "MODIFIER_ATTRIBUTE_IGNORE_INVULNERABLE | MODIFIER_ATTRIBUTE_CANNOT_BE_PURGED"\n'
        f"{dur}m_AG2HeroState =\n{{\nm_strParamName = \"{state_name(t['id'])}\"\n}}\n{sound_kv}{camera_kv}\n"
    )


def modifiers_kv(manifest: dict[str, Any], who: dict[str, list[str]], sound_kv: Callable[[dict], str], camera_kv: Callable[[dict, str], str]) -> str:
    """`who`: {taunt id: ids of its heroes}."""
    out = []
    for t in manifest["taunts"]:
        dur = LOOP_LIMIT if t.get("looping") else taunt_seconds(t)
        for hero in ["", *(h for h in who.get(t["id"], []) if own_camera(t, h))]:
            out.append(f"{modifier_name(t['id'], hero)} =\n{{\n{_modifier_body(t, dur, sound_kv(t), camera_kv(t, hero))}}}")
    return "\n" + "\n".join(out) + "\n"


def abilities_kv(keys: dict[str, tuple[dict[str, Any], float]], sound_kv: Callable[[dict], str], camera_kv: Callable[[dict, str], str]) -> tuple[str, dict[str, str]]:
    """`keys`: {hero id: (the taunt on their Cosmetic key, how long it is)}. Returns the abilities, one for each different taunt, and"""
    names: dict[tuple[str, float, float], str] = {}
    out, bound = [], {}
    for hero, (t, seconds) in keys.items():
        kind = (t["id"], taunt_heroes.camera(t, hero), round(seconds, 2))
        if kind not in names:
            names[kind] = f"dms_taunt_key_{t['id']}" + (f"_for_{hero}" if any(k[0] == t["id"] for k in names) else "")
            out.append(_ability(names[kind], t, seconds, sound_kv(t), camera_kv(t, hero)))
        bound[hero] = names[kind]
    return "".join(out), bound


def _ability(name: str, t: dict[str, Any], seconds: float, sound: str, camera: str) -> str:
    return (
        f'\n{name} =\n{{\n_class = "upgrade_self_buff_modifier"\n_multibase =\n[\n"cosmetic_base",\n]\n'
        'm_bStartTrained = true\nm_bDisabled = false\nm_eAbilityType = "EAbilityType_Cosmetic"\n'
        'm_eAbilityActivation = "CITADEL_ABILITY_ACTIVATION_INSTANT_CAST"\n'
        'm_eAbilityTargetingLocation = "CITADEL_ABILITY_TARGETING_LOCATION_SELF"\n'
        'm_AbilityBehaviorsBits = "CITADEL_ABILITY_BEHAVIOR_NON_COMBAT"\n'
        f'm_strAbilityImage = panorama:"{ICON}"\n'
        'm_mapAbilityProperties =\n{\nAbilityCooldown =\n{\nm_strValue = "1"\n}\n'
        f'AbilityDuration =\n{{\nm_strValue = "{seconds:.2f}"\n}}\n}}\n'
        f'm_BuffModifier = subclass:\n{{\n_my_subclass_name = "{name}_buff"\n{_modifier_body(t, None, sound, camera)}}}\n}}\n'
    )


def bind_cosmetic_slot(heroes_body: str, hero_class: str, ability: str) -> str:
    """Give `hero_class` the taunt ability in its own Cosmetic slot."""
    m = re.search(rf"(?m)^\t{re.escape(hero_class)}\s*=\s*$", heroes_body)
    if not m:
        raise RuntimeError(f"{hero_class} is missing from the game's heroes.vdata - Deadlock may have renamed it.")
    nxt = re.search(r"(?m)^\t\S.*=\s*$", heroes_body[m.end():])
    end = m.end() + nxt.start() if nxt else len(heroes_body)
    i = heroes_body.find("m_mapBoundAbilities", m.end(), end)
    if i < 0:
        raise RuntimeError(f"{hero_class} has no ability list in the game's heroes.vdata.")
    a = heroes_body.index("{", i) + 1
    b = heroes_body.index("}", a)
    block = re.sub(r"\n\s*ESlot_Cosmetic_1\s*=.*", "", heroes_body[a:b]).rstrip()
    return heroes_body[:a] + block + f'\n\t\t\tESlot_Cosmetic_1 = "{ability}"\n\t\t' + heroes_body[b:]


def wheel_messages_kv(manifest: dict[str, Any], existing_body: str) -> str:
    taunts = manifest["taunts"]
    if len(taunts) > MAX_TAUNTS:
        raise ValueError(f"The wheel holds up to {MAX_TAUNTS} taunts, and this mod has {len(taunts)}. Remove some first.")
    used = {int(x) for x in re.findall(r"m_unPingWheelOptionID = (\d+)", existing_body)}
    want = set(range(WHEEL_PARENT_ID, WHEEL_PARENT_ID + len(taunts) + 2))
    if used & want:
        raise RuntimeError(f"Deadlock now uses the wheel ids {sorted(used & want)}; change WHEEL_PARENT_ID in tools/taunt_game.py.")
    names = [f"DMS Taunt {t['id']}" for t in taunts] + ["DMS Taunt Stop"]
    labels = wheel_labels(taunts) + [STOP_LABEL]

    def entry(name: str, label: str, oid: int, extra: str) -> str:
        return (f'"{name}" =\n{{\nm_strCommsWheelLabelToken = "{_kv(label)}"\nm_strMessageToken = "{_kv(label)}"\n'
                f'm_strIcon = "{ICON}"\nm_ePingMarkerInfo = "k_EPingMarkerInfo_HideMarkerAndSound"\n'
                f"m_unPingWheelOptionID = {oid}\n{extra}}}\n")

    subs = "".join(f'"{n}",\n' for n in names)
    out = entry("DMS Taunts", WHEEL_LABEL, WHEEL_PARENT_ID,
                f"m_bIsSubnavMessage = false\nm_bSubnavsReadLeftToRight = true\nm_vecSubnavMessageNames =\n[\n{subs}]\n"
                "m_bCommsWheelBindable = true\nm_bKeybindable = false\n")
    for i, (n, label) in enumerate(zip(names, labels)):
        out += entry(n, label, WHEEL_PARENT_ID + 1 + i,
                     "m_bIsSubnavMessage = true\nm_bCommsWheelBindable = false\nm_bKeybindable = false\n")
    return "\n" + out


_JS = r"""(() => {
const root = $.GetContextPanel();
const T = __TAUNTS__;
const H = __HEROES__, DEBUG = __DEBUG__;
const SLOT = __SLOT__, PARENT = __PARENT__, STOP = T.length, RESERVED = __RESERVED__;
const log = m => $.Msg('[DeadlockTaunts] ' + m);
const run = c => { log('> ' + c); $.DispatchEvent('CitadelConCommand', c); };
const norm = s => String(s || '').replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
const names = T.map(t => norm(t.n)).concat([norm('__STOP__')]);
let open = false, hover = -1, active = null, placed = false, waited = 0, closing = 0, dumped = false, me = -1, looked = 0, noted = 0;

const kids = id => { const c = root.FindChildTraverse(id); return c ? c.Children() : []; };
const textOf = p => { const l = p.FindChildTraverse('PingDescription'); const s = l ? norm(l.text) : ''; return s.indexOf('{') >= 0 ? '' : s; };
const has = (p, c) => !!p && p.BHasClass(c);

function read(cls) {
  const seg = kids('RadialContentContainer'), bg = kids('RadialBackgroundsContainer');
  const texts = seg.map(textOf), known = texts.some(s => s !== '');
  const on = (i, c) => has(seg[i], c) || has(bg[i], c);
  const hits = seg.map((_, i) => i).filter(i => on(i, cls));
  const at = hits.filter(i => on(i, 'radialDepth1'))[0];
  const i = at !== undefined ? at : hits[0];
  let idx = -1;
  if (i !== undefined) {
    if (known) idx = names.indexOf(texts[i]);
    else {
      const branch = seg.map((_, k) => k).filter(k => on(k, 'radialDepth1') && on(k, 'bIsOnHoveredBranch'));
      const top = seg.map((_, k) => k).filter(k => on(k, 'radialDepth0'));
      const parentAt = top.findIndex(k => on(k, 'bIsOnHoveredBranch'));
      if (branch.length === names.length && (SLOT === 0 || parentAt === (SLOT < 0 ? 7 : SLOT - 1))) idx = branch.indexOf(i);
    }
  }
  return { idx: idx, any: i !== undefined, texts: texts, known: known, count: seg.length };
}

const PLACES = ['CitadelHudHeroShop', 'hud_signature', 'health_and_abilities_container'];
const nameOf = p => (p.paneltype || 'Panel') + (p.id ? '#' + p.id : '');
const heroOn = p => H.findIndex(h => has(p, h));
function top() { let p = root; for (let n = 0; n < 40 && p.GetParent && p.GetParent(); n++) p = p.GetParent(); return p; }
function findHero() {
  let level = [top()], found = -1;
  for (let depth = 0; depth < 7 && level.length && found < 0; depth++) {
    const next = [];
    for (const p of level) {
      if (PLACES.indexOf(p.id) >= 0 || PLACES.indexOf(p.paneltype) >= 0) {
        for (const q of [p].concat(p.Children())) if (found < 0) found = heroOn(q);
      }
      for (const q of p.Children()) next.push(q);
    }
    level = next;
  }
  return found;
}
function report() {
  let lines = 0, seen = 0;
  const walk = (p, path) => {
    seen++;
    for (const h of H) if (has(p, h) && lines++ < 80) log('hero class ' + h + ' on ' + path);
    for (const q of p.Children()) walk(q, path + ' > ' + nameOf(q));
  };
  const t = top();
  walk(t, nameOf(t));
  log('looked at ' + seen + ' panels, ' + lines + ' have a hero class; playing: ' + (me < 0 ? 'not found' : H[me]));
}
function note(i) {
  const l = root.FindChildTraverse('DmsTauntNote');
  if (!l) return;
  const no = i >= 0 && i < STOP && me >= 0 && T[i].h.indexOf(me) < 0;
  l.text = no ? T[i].w : '';
  l.visible = no;
}
const send = (a, tail) => a.to.forEach(k => run('modifier_create ' + (a.t.x[k] || a.t.m) + ' ' + H[k] + tail));

function stop() {
  if (active && Date.now() < active.end) send(active, ' { duration 0.05 }');
  active = null;
}
function play(i) {
  if (i === STOP) { stop(); return; }
  const t = T[i];
  if (active && active.t === t && Date.now() < active.end) { stop(); return; }
  if (me < 0) me = findHero();
  if (me >= 0 && t.h.indexOf(me) < 0) { log(H[me] + ': ' + t.w); note(i); noted = Date.now() + 2500; return; }
  stop();
  active = { t: t, to: me >= 0 ? [me] : t.h, end: Date.now() + t.d * 1000 };
  if (me < 0) log('the hero you play was not found, so every hero of this taunt gets it');
  send(active, '');
}
function place(r) {
  if (placed || SLOT === 0 || r.count === 0) return;
  if (!r.known && ++waited < 30) return;
  placed = true;
  if (r.known && r.texts.indexOf(norm('__LABEL__')) >= 0) return;
  let at = SLOT - 1;
  if (SLOT < 0) { at = r.known ? r.texts.slice(0, 8).findIndex((s, i) => s === '' && i !== RESERVED) : -1; if (at < 0) at = 7; }
  run('ping_wheel_phrase_' + at + ' ' + PARENT);
}
function poll() {
  let next = 0.05;
  try {
    const now = has(root, 'radial_open');
    if (now) {
      const r = read('SegmentHover');
      if (!open) { me = -1; looked = 0; }
      if (me < 0 && looked++ < 3) { me = findHero(); if (DEBUG && looked === 1) report(); }
      hover = r.idx; closing = 0; open = true; next = 0; noted = 0;
      note(hover);
      place(r);
      if (!dumped && r.any) { dumped = true; log('wheel segments: ' + JSON.stringify(r.texts)); }
    } else if (!open) {
      if (noted && Date.now() > noted) { noted = 0; note(-1); }
      if (!placed) { const r = read('SegmentHover'); if (r.known) place(r); }
    } else {
      const s = read('SegmentSelected');
      let pick = -1, done = false;
      if (s.any) { pick = s.idx; done = true; }
      else if (has(root, 'NoSegmentSelected')) done = true;
      else if (++closing > 6) { pick = hover; done = true; }
      if (done) { open = false; hover = -1; closing = 0; note(-1); if (pick >= 0) play(pick); }
      next = 0;
    }
  } catch (e) { open = false; closing = 0; log('error: ' + e); }
  $.Schedule(next, poll);
}
log('ready, ' + T.length + ' taunts');
poll();
})()"""


def _only_for(names: list[str]) -> str:
    return f"This taunt is only for {taunt_heroes.and_words(names)}." if 0 < len(names) < 5 else "This taunt is not for the hero you play."


def wheel_js(manifest: dict[str, Any], heroes: list[dict[str, Any]], who: dict[str, list[str]], debug: bool = False) -> str:
    """`heroes`: everybody who can be played. `debug`: the script also writes which panels of the game tell the hero (console.log)."""
    ids = [h["id"] for h in heroes]
    names = {h["id"]: h["name"] for h in heroes}
    data = []
    for t, label in zip(manifest["taunts"], wheel_labels(manifest["taunts"])):
        his = [h for h in ids if h in who.get(t["id"], [])]
        data.append({"n": label, "m": modifier_name(t["id"]), "d": LOOP_LIMIT if t.get("looping") else round(taunt_seconds(t), 2), "h": [ids.index(h) for h in his],
                     "x": {ids.index(h): modifier_name(t["id"], h) for h in his if own_camera(t, h)}, "w": _only_for([names[h] for h in his])})
    js = _JS
    for k, v in {"__TAUNTS__": json.dumps(data, ensure_ascii=True), "__HEROES__": json.dumps(ids), "__DEBUG__": "true" if debug else "false",
                 "__SLOT__": str(wheel_slot(manifest)), "__RESERVED__": str(RESERVED_SLOT - 1),
                 "__PARENT__": str(WHEEL_PARENT_ID), "__STOP__": STOP_LABEL, "__LABEL__": WHEEL_LABEL}.items():
        js = js.replace(k, v)
    js = " ".join(line.strip() for line in js.splitlines())
    if shutil.which("node"):
        res = subprocess.run(["node", "--check", "-"], input=js, text=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if res.returncode:
            raise RuntimeError(f"The generated wheel script is not valid JavaScript:\n{res.stderr}")
    return js


_NOTE = ("horizontal-align: center; vertical-align: center; margin-top: 620px; max-width: 720px; text-align: center; color: #ffefd7; "
         "font-size: 24px; background-color: #000000cc; padding: 8px 18px; border-radius: 6px;")


def wheel_layout_xml(manifest: dict[str, Any], heroes: list[dict[str, Any]], who: dict[str, list[str]], debug: bool = False) -> str:
    """Valve's own comms-wheel layout plus our script and a line for its message; the taunts themselves are drawn by the game."""
    onload = html.escape(wheel_js(manifest, heroes, who, debug), quote=True).replace("&#x27;", "&apos;")
    return f"""<root>
	<styles>
		<include src="s2r://panorama/styles/citadel_base_styles.vcss" />
		<include src="s2r://panorama/styles/citadel_ui_radial.vcss" />
		<include src="s2r://panorama/styles/citadel_ui_radial_commswheel.vcss" />
	</styles>
	<snippets>
		<snippet name="RadialBackground">
			<Panel class="RadialBackground" />
		</snippet>
		<snippet name="RadialContent">
			<Panel class="RadialSegment">
				<Image id="PingIcon" texturewidth="96px" textureheight="96px" scaling="stretch-to-fit-preserve-aspect" />
				<Panel id="PingDescriptionAnchor">
					<Label id="PingDescription" text="{{s:ping_description}}" html="true" />
				</Panel>
			</Panel>
		</snippet>
	</snippets>
	<Panel class="CitadelRadialBase CitadelRadialCommsWheel" onload="{onload}">
		<Panel id="RadialPanel">
			<Panel id="RadialBackgroundsContainer" class="RadialBackgroundsContainer" />
			<Panel id="RadialContentContainer" class="RadialContentContainer" />
		</Panel>
		<Panel id="HoverLabel" class="HoverLabel">
			<Label id="HoverLabelText" text="{{s:hover_label}}" html="true" />
		</Panel>
		<Label id="DmsTauntNote" hittest="false" visible="false" text="" style="{_NOTE}" />
	</Panel>
</root>
"""


def console_cfg(manifest: dict[str, Any], heroes: list[dict[str, Any]], who: dict[str, list[str]]) -> str:
    """Optional: `exec abrams_taunts` gives one console command per taunt, for binding single keys. The file keeps its old name."""
    lines = ["// Deadlock taunts, made by Deadlock Modding Studio. Optional: the wheel and the Cosmetic key work without it.",
             "// In the console (F7): exec abrams_taunts   then e.g.  bind F9 taunt_laugh",
             "// taunt_laugh is for Abrams, taunt_laugh_haze for Haze, and so on.", ""]
    used: set[str] = set()
    for t in manifest["taunts"]:
        for h in (h for h in heroes if h["id"] in who.get(t["id"], [])):
            word = re.sub(r"[^a-z0-9]+", "_", h["name"].lower()).strip("_")
            alias = f"taunt_{t['id']}" + ("" if h["id"] == taunt_heroes.ABRAMS else f"_{word}")
            while alias in used:
                alias += "_2"
            used.add(alias)
            m = modifier_name(t["id"], h["id"] if own_camera(t, h["id"]) else "")
            lines.append(f'alias {alias} "modifier_create {m} {h["id"]}"')
            lines.append(f'alias {alias}_stop "modifier_create {m} {h["id"]} {{ duration 0.05 }}"')
    return "\n".join([*lines, "", 'echo "[DeadlockTaunts] taunt commands ready"', ""])


def how_to_play(manifest: dict[str, Any], heroes: list[dict[str, Any]]) -> str:
    """`heroes`: everybody who can be played."""
    his = [h["name"] for h in heroes if not h.get("of") and taunt_heroes.of_hero(manifest, h["id"])]
    others = [h["name"] for h in heroes if not h.get("of") and h["name"] not in his]
    who = ("Play as any hero" + (f" except {taunt_heroes.and_words(others)}" if others else "") if his and len(others) < 4 else
           f"Play as one of these heroes: {taunt_heroes.and_words(his)}," if len(his) > 1 else f"Play as {(his or ['Abrams'])[0]}")
    return f"{who} in Sandbox (Hero Testing), or in any game your own PC hosts.\n" + _HOW


_HOW = (
    '- Wheel: hold Ping (middle mouse unless you changed it), move the mouse to "Taunts", then to a taunt, and let go. Pick it again, or "Stop Taunt", to end it.\n'
    "- One key: the Cosmetic key (Settings > Keybinds) plays the taunt you chose for the hero. It works in the Hideout too.\n"
    "Nothing has to be bought. On Valve's online servers taunts stay off, because those servers run Valve's own files."
)
