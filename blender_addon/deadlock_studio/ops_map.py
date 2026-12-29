# SPDX-License-Identifier: GPL-3.0-or-later
"""Map-related operators and helpers for the Deadlock panel."""

import json
import os

import bpy

from . import box, cast, choose, fixes, maps, parts
from .state import Asks, Now, OLDER, Puts, done, redraw, say, whole_maps


def _map_here(cls, context):
    return maps.MARK in context.scene


def _other_choice(_self, _context):
    Now.heavy = None


def choice_now(wm):
    """How a map is to come in, as it is set in the panel. Which parts of it is still open."""
    return {"areas": "all", "boxes": [], "kinds": [k for k in parts.CALLED if k in wm.deadlock_kinds], "pictures": wm.deadlock_pictures, "detail": wm.deadlock_detail}


def _region_insets(area, region, prefs):
    """(left, right, top, bottom) pixel insets from overlapping sidebars/headers in `area`."""
    if not area or not region or not getattr(prefs.system, "use_region_overlap", False):
        return (0, 0, 0, 0)
    left = right = top = bottom = 0
    for r in area.regions:
        if r.type == "TOOLS" and r.width > 1:
            left = max(left, r.width if r.x <= region.x + 4 else 0)
        elif r.type == "UI" and r.width > 1:
            right = max(right, r.width if r.x >= region.x + region.width - r.width - 4 else 0)
        elif r.type in ("HEADER", "TOOL_HEADER") and r.height > 1:
            if r.y >= region.y + region.height - r.height - 4:
                top += r.height
            elif r.y <= region.y + 4:
                bottom += r.height
    if left + right > region.width - 200:
        left = right = 0
    if top + bottom > region.height - 120:
        top = bottom = 0
    return (int(left), int(right), int(top), int(bottom))


def go_on(place, how, area=None):
    """It is known what can be chosen of this map: to the view from above, or the whole map is asked for."""
    sheet = choose.Sheet.of(box.whole_map(place, "areas.json"))
    if not sheet:
        say("What the studio made is not there. Try again.", True)
        return
    if how == "parts":
        views = []
        for w in (w for wm in bpy.data.window_managers for w in wm.windows):
            for a in w.screen.areas:
                if a.type == "VIEW_3D" and (region := next((r for r in a.regions if r.type == "WINDOW"), None)):
                    views.append((w, a, region))
        if not views:
            say("Open a 3D view in Blender first.", True)
            return
        picked = next(((w, a, r) for w, a, r in views if area is not None and a == area and r.width >= 480 and r.height >= 360), None)
        if picked is None:
            picked = max(views, key=lambda item: item[2].width * item[2].height)
        w, a, region = picked
        with bpy.context.temp_override(window=w, area=a, region=region):
            bpy.ops.deadlock.map_choose("INVOKE_DEFAULT", place=place)
        say("Choose in the 3D view, then press \"Open\" there.")
        return
    want(place, sheet, choice_now(bpy.context.window_manager))


def want(place, sheet, c):
    """Asks the studio for this choice, unless it may be too much: then the user is asked first."""
    said, warn = sheet.words(c)
    if warn:
        Now.heavy = {"choice": {"place": place, **c}, "said": said, "warn": warn}
        say("Please look at the memory first.", True)
        return
    ask_map({"place": place, **c}, said)


def ask_map(c, said="", lamps=False):
    Now.heavy = None
    name = next((i[1] for i in whole_maps() if i[0] == c["place"]), "map")
    text = "The studio finds out what each lamp lights. For the map of real matches this takes about half an hour, once. You can go on working in Blender." if lamps else "The studio gets the {} ready. {} The first time this takes some minutes.".format(name, said)
    return Asks().send("map", text, keep={"file": Now.file, "place": c["place"]}, choice=c, **({"lamps": True} if lamps else {}))


class DEADLOCK_OT_map(Asks, bpy.types.Operator):
    bl_idname = "deadlock.map"
    bl_label = "Open this map"
    bl_description = "The map opens in a scene of its own, with its light, its lamps and every thing by itself. Your own scenes stay as they are. If it is open already, only what you set here changes"

    def execute(self, context):
        if self.closed():
            return {"CANCELLED"}
        wm = context.window_manager
        if not Now.studio.get("maps"):
            say(OLDER if Now.studio.get("heroes") else "The studio is still starting. Try again in a moment.", True)
            return {"CANCELLED"}
        if bpy.app.version < (4, 3, 0):
            say("Your Blender is too old to show a map. It needs Blender 4.3 or newer.", True)
            return {"CANCELLED"}
        if not wm.deadlock_kinds:
            say("Switch on at least one kind of things, for example \"Buildings and streets\".", True)
            return {"CANCELLED"}
        key = wm.deadlock_map or whole_maps()[0][0]
        if Now.sheets.get(key) == Now.studio.get("since") and box.whole_map(key, "areas.json"):
            go_on(key, wm.deadlock_how, context.area)
            return {"FINISHED"}
        name = next((i[1] for i in whole_maps() if i[0] == key), "")
        return self.send("areas", "The studio looks at what is in the {}. The first time this takes up to two minutes.".format(name), keep={"file": Now.file, "place": key, "how": wm.deadlock_how}, place=key)


class DEADLOCK_OT_map_choose(bpy.types.Operator):
    bl_idname = "deadlock.map_choose"
    bl_label = "Choose Parts of a Map"
    bl_description = "Shows the map from above. Click the areas you want, or draw a box"
    bl_options = {"INTERNAL"}
    place: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    _active = None

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D"

    def invoke(self, context, _event):
        if DEADLOCK_OT_map_choose._active is not None:
            try:
                DEADLOCK_OT_map_choose._active.cancel(context)
            except Exception:  # noqa: BLE001
                pass
        sheet = choose.Sheet.of(box.whole_map(self.place, "areas.json"))
        self.region = next((r for r in context.area.regions if r.type == "WINDOW"), None)
        if not sheet or not self.region:
            return {"CANCELLED"}
        c, scene = choice_now(context.window_manager), maps.scene_of(self.place)
        have = maps.count(scene)["choice"] if scene else None
        c["areas"], c["boxes"] = (have["areas"], have["boxes"]) if have else ([], [])
        self.sheet, self.window = sheet, context.window
        self._insets = _region_insets(context.area, self.region, context.preferences)
        self.chooser = choose.Chooser(sheet, self.region.width, self.region.height, c, context.preferences.system.ui_scale, insets=self._insets)
        self.handle = bpy.types.SpaceView3D.draw_handler_add(self.show, (context.area.as_pointer(),), "WINDOW", "POST_PIXEL")
        DEADLOCK_OT_map_choose._active = self
        context.window_manager.modal_handler_add(self)
        context.area.tag_redraw()
        return {"RUNNING_MODAL"}

    def show(self, area):
        if bpy.context.area and bpy.context.area.as_pointer() == area:
            self.chooser.draw()

    def cancel(self, _context):
        if DEADLOCK_OT_map_choose._active is self:
            DEADLOCK_OT_map_choose._active = None
        if self.handle:
            bpy.types.SpaceView3D.draw_handler_remove(self.handle, "WINDOW")
            self.handle = None
        redraw()

    def modal(self, context, event):
        r, v = self.region, self.chooser.view
        if DEADLOCK_OT_map_choose._active is not self:
            self.cancel(context)
            return {"CANCELLED"}
        if not context.area or context.area.type != "VIEW_3D" or r.width < 2:
            self.cancel(context)
            return {"CANCELLED"}
        insets = _region_insets(context.area, r, context.preferences)
        if (r.width, r.height, insets) != (v.width, v.height, self._insets):
            self._insets = insets
            self.chooser.resize(r.width, r.height, insets)
        x, y = event.mouse_x - r.x, event.mouse_y - r.y
        left, right, top, bottom = self._insets
        inside_map = left <= x < r.width - right and bottom <= y < r.height - top
        got = "pass"
        if inside_map or self.chooser.press or self.chooser.hold or event.type == "ESC":
            got = self.chooser.event(event.type, event.value, x, y)
        context.area.tag_redraw()
        if got in ("pass", "go on"):
            return {"PASS_THROUGH" if got == "pass" else "RUNNING_MODAL"}
        self.cancel(context)
        if got == "cancel":
            say("Nothing was changed.")
            return {"CANCELLED"}
        areas, boxes = self.chooser.chosen.said()
        want(self.place, self.sheet, {**choice_now(context.window_manager), "areas": areas, "boxes": boxes})
        return {"FINISHED"}


class DEADLOCK_OT_map_go(Asks, bpy.types.Operator):
    bl_idname = "deadlock.map_go"
    bl_label = "Open it anyway"
    bl_description = "Blender may get slow or close itself when the memory runs out. Save your work first"

    def execute(self, context):
        if self.closed() or not Now.heavy:
            return {"CANCELLED"}
        return ask_map(Now.heavy["choice"], Now.heavy["said"])


class DEADLOCK_OT_map_not(bpy.types.Operator):
    bl_idname = "deadlock.map_not"
    bl_label = "Leave it"
    bl_description = "Nothing is opened. Choose fewer parts, smaller pictures or simpler shapes"

    def execute(self, context):
        Now.heavy = None
        say("Nothing was opened. Choose fewer parts, smaller pictures or simpler shapes.")
        return {"FINISHED"}


class DEADLOCK_OT_map_lamps(Asks, bpy.types.Operator):
    bl_idname = "deadlock.map_lamps"
    bl_label = "Show what each lamp lights"
    bl_description = "After that, a change of a single lamp is seen on the walls. The studio works it out once"

    poll = classmethod(_map_here)

    def execute(self, context):
        c = maps.count(context.scene)["choice"]
        if self.closed() or not c:
            return {"CANCELLED"}
        return ask_map(c, lamps=True)


class DEADLOCK_OT_map_fixed(bpy.types.Operator):
    bl_idname = "deadlock.map_fixed"
    bl_label = "Walls and floors can be clicked"
    bl_description = "Switched off, a click goes through walls, floors and signs, so that you don't move them by accident"
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(_map_here)

    def execute(self, context):
        maps.fixed(context.scene, not maps.fixed(context.scene))
        return {"FINISHED"}


class DEADLOCK_OT_things_own(bpy.types.Operator):
    bl_idname = "deadlock.things_own"
    bl_label = "All things back in their place"
    bl_description = "Everything that came with the map stands where the game has it, also what you deleted. Your own things and copies stay"
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(_map_here)

    def some(self, context):
        return None

    def execute(self, context):
        cast._object_mode()
        some = self.some(context)
        if some is not None and not some:
            done("Click a thing in the view first.", True)
            return {"CANCELLED"}
        try:
            n = maps.own_things(context.scene, some)
        except fixes.Cannot as exc:
            done(str(exc), True)
            return {"CANCELLED"}
        maps.work()
        done("Everything stands in its place already." if not n else "1 thing is back in its place." if n == 1 else "{} things are back in their place.".format(n))
        return {"FINISHED"}


class DEADLOCK_OT_thing_own(bpy.types.Operator):
    bl_idname = "deadlock.thing_own"
    bl_label = "Back as in the game"
    bl_description = "The things you picked stand where the game has them again"
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(_map_here)
    execute = DEADLOCK_OT_things_own.execute

    def some(self, context):
        return [o for o in {*context.selected_objects, context.object} if o and maps.thing(o)]


class DEADLOCK_OT_thing_shape(bpy.types.Operator):
    bl_idname = "deadlock.thing_shape"
    bl_label = "Let me change its shape"
    bl_description = "The shape becomes your own, so that you can change it in Edit Mode. Only in Blender"
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(_map_here)

    def execute(self, context):
        some = [o for o in {*context.selected_objects, context.object} if o and (maps.thing(o) or {}).get("linked")]
        for o in some:
            parts.own_shape(o)
        done("Press Tab to change the shape. This stays in Blender." if some else "Click a thing in the view first.", not some)
        return {"FINISHED"} if some else {"CANCELLED"}


class DEADLOCK_OT_map_stop(bpy.types.Operator):
    bl_idname = "deadlock.map_stop"
    bl_label = "Stop"
    bl_description = "Nothing is opened then"

    def execute(self, context):
        a = Now.asked
        if a and a["do"] in ("map", "areas"):
            if not box.take_back(a["id"]) and Now.studio:
                try:
                    box.ask("stop")
                except OSError:
                    pass
            Now.asked = None
            say("Stopped. No map was opened.")
        return {"FINISHED"}


class DEADLOCK_OT_map_put(Puts, bpy.types.Operator):
    bl_idname = "deadlock.map_put"
    bl_label = "Open a Deadlock Map"
    path: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    want: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def work(self, context):
        new = not any(maps.state(s) and maps.state(s)["place"] == os.path.basename(self.path) for s in bpy.data.scenes)
        scene, many, said = maps.load(context, self.path, json.loads(self.want or "{}"))
        name = maps.state(scene)["name"]
        if new:
            return " ".join(["The {} is open in a scene of its own. Click a lamp or a thing in the view to change it.".format(name), *([said] if said else [])])
        if not many["came"] and not many["went"]:
            return "The {} is as you chose it now.".format(name)
        return " ".join(["{:,} things came into the {}, {:,} went.".format(many["came"], name, many["went"]), *(["{:,} stayed, because you changed them.".format(many["stayed"])] if many["stayed"] else [])])


class DEADLOCK_OT_map_close(bpy.types.Operator):
    bl_idname = "deadlock.map_close"
    bl_label = "Close this map"
    bl_description = "The scene with the map goes, with everything you put into it. Your other scenes stay"
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(_map_here)

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event) if maps.theirs(context.scene) or cast.heroes(context.scene) else self.execute(context)

    def execute(self, context):
        cast._object_mode()
        try:
            maps.close(context, context.scene)
        except fixes.Cannot as exc:
            done(str(exc), True)
            return {"CANCELLED"}
        done("The map is closed. What you put into Deadlock stays there.")
        return {"FINISHED"}


class DEADLOCK_OT_map_own(bpy.types.Operator):
    bl_idname = "deadlock.map_own"
    bl_label = "Light as in the game"
    bl_description = "The whole light and all lamps go back to what the map has. Lamps you deleted come back, and so does the sun. Things stay where you put them"
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(_map_here)

    def execute(self, context):
        cast._object_mode()
        maps.own(context.scene)
        maps.work()
        done("The light is as in the game again.")
        return {"FINISHED"}


class DEADLOCK_OT_map_lamp_own(bpy.types.Operator):
    bl_idname = "deadlock.map_lamp_own"
    bl_label = "As in the game"
    bl_description = "The lamps you picked go back to what the map has"
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(_map_here)

    def execute(self, context):
        some = {o for o in [*context.selected_objects, context.object] if maps.chosen(o)}
        if not some:
            done("Click a lamp in the view first.", True)
            return {"CANCELLED"}
        n = maps.own_lamps(context.scene, some)
        maps.work()
        done("This lamp is as in the game again." if n == 1 else "{} lamps are as in the game again.".format(n))
        return {"FINISHED"}


class DEADLOCK_OT_map_sun(bpy.types.Operator):
    bl_idname = "deadlock.map_sun"
    bl_label = "Pick the sun"
    bl_description = "Selects the sun, so that you can turn it with R"
    bl_options = {"REGISTER", "UNDO"}

    poll = classmethod(_map_here)

    def execute(self, context):
        o = maps.sun_of(context.scene, maps.state(context.scene)["id"])
        if not o or o.name not in context.view_layer.objects:
            say("The sun was deleted, so it does not shine. Press \"Light as in the game\" to bring it back. Your lamps go back to the game's light then too.", True)
            return {"CANCELLED"}
        cast._object_mode()
        for x in context.selected_objects:
            x.select_set(False)
        o.hide_set(False)
        o.select_set(True)
        context.view_layer.objects.active = o
        return {"FINISHED"}


class SendsLight(Asks):
    """The light of the map that is shown goes to the studio, as numbers only."""

    def light(self, context, try_):
        if self.closed():
            return {"CANCELLED"}
        maps.work()
        try:
            want, said = maps.settings(context.scene)
        except fixes.Cannot as exc:
            say(str(exc), True)
            return {"CANCELLED"}
        name = maps.state(context.scene)["name"]
        return self.send("light", " ".join(["The studio puts your light into the {}. This can take a minute.".format(name), *said]), keep={"said": said}, settings=want, **({"try": True} if try_ else {}))


class DEADLOCK_OT_map_in(SendsLight, bpy.types.Operator):
    bl_idname = "deadlock.map_in"
    bl_label = "Put into Deadlock"
    bl_description = "Deadlock on this PC shows this map with your light. The game's own file is not touched"

    poll = classmethod(_map_here)

    def execute(self, context):
        return self.light(context, False)


class DEADLOCK_OT_map_try(SendsLight, bpy.types.Operator):
    bl_idname = "deadlock.map_try"
    bl_label = "Try it in Deadlock"
    bl_description = "Puts the light in and starts the Sandbox, together with the mod that is open in the studio"

    poll = classmethod(_map_here)

    def execute(self, context):
        return self.light(context, True)


class DEADLOCK_OT_map_out(Asks, bpy.types.Operator):
    bl_idname = "deadlock.map_out"
    bl_label = "Take out of Deadlock"
    bl_description = "Deadlock shows its own light again. What you set here stays"

    poll = classmethod(_map_here)

    def execute(self, context):
        if self.closed():
            return {"CANCELLED"}
        s = maps.state(context.scene)
        if s["place"] not in maps.INTO:
            return {"CANCELLED"}
        return self.send("light_out", "The studio takes your light out of the {}.".format(s["name"]), place=s["place"])
