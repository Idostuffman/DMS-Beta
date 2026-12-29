# SPDX-License-Identifier: GPL-3.0-or-later
"""3D View sidebar UI for the Deadlock panel."""

import os
import time

import blf
import bpy

from . import icons, maps, parts
from .state import BARE, CLOSED, FIXES, FOR_PICTURES, Now, OLDER, ONLY_HERE, VERSION


def lines(text, context, less=0):
    """The text in lines that fit, as Blender would cut it off. `less`: room that is taken by an icon or a second frame."""
    size = context.preferences.system.ui_scale
    room = max(40.0, context.region.width - (84 + less) * size)
    blf.size(0, context.preferences.ui_styles[0].widget.points * size)

    def fits(t):
        return blf.dimensions(0, t)[0] <= room

    out = [""]
    for word in text.split():
        if out[-1] and not fits(out[-1] + " " + word):
            out.append("")
        while not fits(word) and len(word) > 1:
            n = next((n for n in range(len(word) - 1, 1, -1) if fits(word[:n])), 1)
            out[-1] = word[:n]
            out.append("")
            word = word[n:]
        out[-1] = (out[-1] + " " + word).strip()
    return out


def write(lay, text, context, icon="NONE", less=0):
    col = lay.column(align=True)
    col.scale_y = 0.75
    for i, t in enumerate(lines(text, context, less + (0 if icon == "NONE" else 24))):
        kw = icons.icon_kwargs(icon) if i == 0 and icon != "NONE" else {"icon": "NONE" if icon == "NONE" else "BLANK1"}
        col.label(text=t, **kw)


def press(lay, op, text, context, short, icon="NONE"):
    """A button with its text, or with a short one below the text if that doesn't fit."""
    if len(lines(text, context, -20 if icon == "NONE" else 4)) > 1:
        write(lay, text, context)
        text = short
    return lay.operator(op, text=text, **icons.icon_kwargs(icon))


def slide(lay, data, prop, context):
    """A slider with its name in it, or below its name if that doesn't fit."""
    name = data.bl_rna.properties[prop].name
    if len(lines(name + " 000.00", context, -10)) > 1:
        write(lay, name, context)
        lay.prop(data, prop, text="")
    else:
        lay.prop(data, prop)


def draw_heroes(lay, context):
    """The heroes that were added, each with a button to take it out."""
    names = (Now.scenes.get(context.scene.name) or BARE)["heroes"]
    if names:
        write(lay, "In this scene:", context)
    for n in names:
        short = n
        if len(lines(n, context, 48)) > 1:
            write(lay, n, context)
            short = "Pick this hero"
        row = lay.row(align=True)
        row.operator("deadlock.hero_pick", text=short, **icons.icon_kwargs("ARMATURE_DATA")).name = n
        row.operator("deadlock.hero_out", text="", **icons.icon_kwargs("X")).name = n


def draw_stage(lay, context, s):
    have = Now.scenes.get(context.scene.name) or BARE
    b = lay.box()
    b.label(text="Stage", **icons.icon_kwargs("LIGHT_SUN"))
    if have["place"]:
        write(b, "This scene has the light of the {}.".format(have["name"]), context)
    if s and s.get("places") and s.get("heroes"):
        col = b.column()
        col.enabled = not Now.asked
        col.prop(context.window_manager, "deadlock_place", text="")
        if not have["place"]:
            press(col, "deadlock.stage", "Turn this scene into a stage", context, "Make a stage")
        elif context.window_manager.deadlock_place != have["place"]:
            press(col, "deadlock.stage", "Use the light of this map", context, "Use this map")
    elif not have["place"]:
        write(b, CLOSED if s is None else OLDER if s.get("heroes") else "The studio is still starting.", context)
    if have["place"]:
        p, col = context.scene.deadlock_stage, b.column(align=True)
        for k in ("sun_turn", "sun_height", "sun_strength", "sky_strength", *("lamps_strength",) * bool(have.get("lamps")), "fog_strength"):
            slide(col, p, k, context)
        if have.get("lamps"):
            col.prop(p, "lamp_shadows", text="Lamp shadows" if len(lines("Lamp shadows", context, 24)) == 1 else "Shadows")
        press(b, "deadlock.stage_own", "The map's own values", context, "Back to them")
        press(b, "deadlock.stage_remove", "Take the stage away", context, "Take it away")


def draw_map(lay, context, s):
    here = Now.maps.get(context.scene.name)
    b = lay.box()
    b.label(text="Map", **icons.icon_kwargs("WORLD"))
    if not here:
        write(b, "Open a map of the game, whole or only the parts you want. Move things, add heroes, change the light, make pictures.", context)
    else:
        write(b, "This is the {}. Every lamp in it is a light you can click, and every thing can be moved.".format(here["name"]), context)
    if s and s.get("maps") and s.get("heroes"):
        draw_open(b, context, s, here)
    else:
        write(b, CLOSED if s is None else OLDER if s.get("heroes") else "The studio is still starting.", context)
    if Now.asked and Now.asked["do"] in ("map", "areas") and not Now.asked.get("path"):
        b.operator("deadlock.map_stop", **icons.icon_kwargs("X"))
    if not here:
        return
    p, sunny, into = context.scene.deadlock_map, here["place"] in maps.SUN, here["place"] in maps.INTO
    ob = context.object
    o, c = maps.chosen(ob), b.box()
    if ob and "dms_sun" in ob:
        c.label(text="Sun")
        draw_light(c, ob, context)
        write(c, "Press R to turn it. Shadows that are built into the map don't turn with it.", context)
    elif o:
        c.label(text=o.name if len(lines(o.name, context, 12)) == 1 else "This lamp")
        draw_light(c, o, context)
        if not here["lamps"]:
            write(c, "It lights your heroes and things. The walls show the change once the studio knows what each lamp lights.", context)
            press(c, "deadlock.map_lamps", "Show what each lamp lights", context, "Find out")
        elif o.get("dms_faint"):
            write(c, "This lamp reaches almost nothing, so you will hardly see a change.", context)
        c.operator("deadlock.map_lamp_own")
        write(c, "It can't be moved, because its shadows are built into the map. Light that walls throw back stays, also when it is off.", context)
    elif maps.thing(ob):
        draw_thing(c, ob, context)
    else:
        c.label(text="One lamp or thing")
        write(c, "Click a lamp in the view to change its strength and colour, or a thing to move it.", context)
    press(b, "deadlock.map_fixed", "Walls and floors can be clicked", context, "Click walls too", "CHECKBOX_DEHLT" if maps.fixed(context.scene) else "CHECKBOX_HLT")
    n, m = here["changed"], here["moved"]
    if n:
        write(b, "1 lamp is changed." if n == 1 else "{} lamps are changed.".format(n), context)
    if m:
        write(b, "1 thing is moved or gone." if m == 1 else "{} things are moved or gone.".format(m), context)
        press(b, "deadlock.things_own", "All things back in their place", context, "All back")
    c = b.box()
    c.label(text="The whole light")
    for k in ("walls", "heroes", *(() if sunny else ("sky",))):
        col = c.column(align=True)
        slide(col, p, k + "_strength", context)
        col.prop(p, k + "_color", text="")
    if sunny:
        press(c, "deadlock.map_sun", "Pick the sun", context, "The sun", "LIGHT_SUN")
    press(c, "deadlock.map_own", "Light as in the game", context, "As in the game")
    if into:
        col = b.column()
        col.enabled = bool(s) and not Now.asked
        press(col, "deadlock.map_in", "Put into Deadlock", context, "Put it in", "EXPORT")
        if here["place"] == "sandbox":
            press(col, "deadlock.map_try", "Try it in Deadlock", context, "Try it", "PLAY")
        press(col, "deadlock.map_out", "Take out of Deadlock", context, "Take it out")
        write(b, ONLY_HERE, context)
    else:
        write(b, FOR_PICTURES, context)
    write(b, "To put a hero here, press \"Add this hero\" above. It comes to the 3D cursor: hold Shift and right-click a spot to put the cursor there.", context)
    b.operator("deadlock.map_close")


def draw_open(b, context, s, here):
    """Which map, how much of it, and how."""
    wm = context.window_manager
    key = wm.deadlock_map
    col = b.column()
    col.enabled = not Now.asked
    col.prop(wm, "deadlock_map", text="")
    same = here and key == here["place"]
    if Now.heavy:
        write(b, "{} {}".format(Now.heavy["said"], Now.heavy["warn"]), context, "ERROR")
        press(b, "deadlock.map_go", "Open it anyway", context, "Open it")
        press(b, "deadlock.map_not", "Leave it", context, "Leave it")
        return
    col.row().prop(wm, "deadlock_how", expand=True)
    write(col, "What comes in:", context)
    few = col.column(align=True)
    for k, name in parts.CALLED.items():
        few.prop_enum(wm, "deadlock_kinds", k, text=name)
    slide(col, wm, "deadlock_pictures", context)
    slide(col, wm, "deadlock_detail", context)
    if wm.deadlock_how == "parts":
        press(col, "deadlock.map", "Choose on the map", context, "Choose", "RESTRICT_SELECT_OFF")
    else:
        press(col, "deadlock.map", "Show it like this" if same else "Open this map", context, "Open", "IMPORT")


def draw_thing(c, ob, context):
    """A thing of the map that is picked."""
    t = maps.thing(ob)
    c.label(text="This thing")
    if t["copy"]:
        write(c, "This is your own copy.", context)
    elif t["into"]:
        write(c, "It can go into Deadlock like this. The shadow that is built into the floor stays." if not t["may"] else "In Blender you can do what you like with it. In Deadlock it stays as it is. {}".format(t["may"]), context)
    write(c, "G moves it, R turns it, S makes it larger or smaller. Shift D makes a copy, X takes it away.", context)
    if not t["copy"]:
        press(c, "deadlock.thing_own", "Back as in the game", context, "Back")
    if t["linked"]:
        press(c, "deadlock.thing_shape", "Let me change its shape", context, "Change shape")


def draw_light(lay, ob, context):
    col = lay.column(align=True)
    slide(col, ob.data, "deadlock_times", context)
    col.prop(ob.data, "color", text="")


def draw_version(lay, context, s):
    if s and s.get("panel") and s["panel"] != VERSION:
        write(lay, "The studio has another version of this panel. In the studio, open Settings, then \"Check My Setup\", and update it there.", context, "INFO")


class DEADLOCK_PT_panel(bpy.types.Panel):
    bl_idname = "DEADLOCK_PT_panel"
    bl_label = "Deadlock"
    bl_category = "Deadlock"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"

    def draw(self, context):
        lay, s = self.layout, Now.studio
        if Now.said or Now.asked:
            b = lay.box()
            write(b, Now.said, context, "ERROR" if Now.bad else "TIME" if Now.asked else "INFO")
            if Now.asked and s and s.get("busy"):
                write(b, "A window is open in the studio. Close it there, then it goes on.", context)
            elif Now.asked:
                elapsed = max(0, int(time.time() - Now.asked["at"]))
                doing = str((s or {}).get("doing") or "")
                if doing or elapsed >= 3:
                    write(b, "{}{}".format(doing or "Working...", " ({} s)".format(elapsed) if elapsed >= 3 else ""), context)
            if Now.ready:
                write(b, "{} waits. It takes the place of the file that is open here.".format(os.path.basename(Now.ready)), context)
                b.operator("deadlock.open_ready", **icons.icon_kwargs("FILE_FOLDER"))

        b = lay.box()
        b.label(text="Hero", **icons.icon_kwargs("ARMATURE_DATA"))
        if s is None:
            write(b, CLOSED, context)
        elif not s.get("heroes"):
            write(b, "The studio is still starting.", context)
        else:
            col = b.column()
            col.enabled = not Now.asked
            col.prop(context.window_manager, "deadlock_hero", text="")
            col.operator("deadlock.load_hero", **icons.icon_kwargs("IMPORT"))
            if s.get("places"):
                col.operator("deadlock.add_hero", **icons.icon_kwargs("ADD"))
            changed_parts = s.get("parts") or []
            if changed_parts:
                write(col, "Parts you changed in the studio:", context)
            for p in changed_parts:
                name = str(p.get("name") or "Part")
                if len(lines(name, context, 24)) > 1:
                    write(col, name, context)
                    name = "Load this part"
                o = col.operator("deadlock.load_part", text=name, **icons.icon_kwargs("MESH_DATA"))
                o.part, o.hero = str(p.get("id")), str(s.get("hero"))

        draw_heroes(b, context)
        draw_map(lay, context, s)
        if context.scene.name in Now.maps:
            draw_version(lay, context, s)
            return
        draw_stage(lay, context, s)

        b = lay.box()
        b.label(text="Send", **icons.icon_kwargs("EXPORT"))
        col = b.column()
        col.enabled = not Now.asked
        row = col.row()
        row.scale_y = 1.4
        row.operator("deadlock.send")
        press(col, "deadlock.send_anim", "Send animation to Studio", context, "Send animation", "ACTION")

        b = lay.box()
        b.label(text="Check", **icons.icon_kwargs("VIEWZOOM"))
        b.operator("deadlock.check")
        if Now.found is not None:
            if Now.points:
                write(b, "{:,} points in the game.".format(Now.points), context)
            if not Now.found:
                write(b, "Everything is fine.", context, "CHECKMARK")
            for f in Now.found:
                c = b.box()
                write(c, f["text"], context, "CANCEL" if f["stop"] else "ERROR", 14)
                for k in f["fix"]:
                    c.operator(FIXES[k][1], text=FIXES[k][0])
        press(b, "deadlock.make_material", "Add Deadlock material", context, "Material", "MATERIAL")
        press(b, "deadlock.pack_pictures", "Pack all pictures", context, "Pack pics", "PACKAGE")
        draw_version(lay, context, s)
