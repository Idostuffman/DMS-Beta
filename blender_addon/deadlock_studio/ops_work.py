# SPDX-License-Identifier: GPL-3.0-or-later
"""Hero, stage, send, check, and fix operators for the Deadlock panel."""

import json
import os

import bpy

from . import box, cast, checks, fixes, maps, stage
from .state import Asks, NOT_HERE, Now, Puts, done, of_studio, open_file, places, redraw, say


class DEADLOCK_OT_load_hero(Asks, bpy.types.Operator):
    bl_idname = "deadlock.load_hero"
    bl_label = "Load this hero"
    bl_description = "The studio makes a Blender file with the hero's body, guns and pictures, and it opens here"

    def execute(self, context):
        return {"CANCELLED"} if self.closed() else self.load(context.window_manager.deadlock_hero)


class DEADLOCK_OT_add_hero(Asks, bpy.types.Operator):
    bl_idname = "deadlock.add_hero"
    bl_label = "Add this hero"
    bl_description = "The hero comes into the scene that is open, on the 3D cursor. It is not sent to the studio"

    def execute(self, context):
        return {"CANCELLED"} if self.closed() else self.load(context.window_manager.deadlock_hero, context.scene)


class DEADLOCK_OT_stage(Asks, bpy.types.Operator):
    bl_idname = "deadlock.stage"
    bl_label = "Turn this scene into a stage"
    bl_description = "The open scene gets the sun, sky, fog and colours of this map. Your own objects and materials stay as they are"

    def execute(self, context):
        if self.closed():
            return {"CANCELLED"}
        keep = self.for_scene(context.scene)
        if not keep:
            return {"CANCELLED"}
        key = context.window_manager.deadlock_place or places()[0][0]
        name = next((i[1] for i in places() if i[0] == key), "")
        return self.send("stage", "The studio reads the light of the {}. This takes a few seconds the first time.".format(name), keep={**keep, "place": key}, place=key)


class DEADLOCK_OT_stage_put(Puts, bpy.types.Operator):
    bl_idname = "deadlock.stage_put"
    bl_label = "Deadlock Stage"
    path: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def work(self, context):
        more = stage.apply(context.scene, self.path)
        return " ".join(["This scene has the light of the {} now.".format(stage.name(context.scene)), *more])


class DEADLOCK_OT_hero_put(Puts, bpy.types.Operator):
    bl_idname = "deadlock.hero_put"
    bl_label = "Add a Hero"
    path: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def work(self, context):
        c = cast.add(context, self.path, cast.free_spot(context.scene))
        return "{} is in your scene and picked. Press G to move the hero, or R to turn it.".format(c.name)


class DEADLOCK_OT_hero_pick(bpy.types.Operator):
    bl_idname = "deadlock.hero_pick"
    bl_label = "Pick this hero"
    bl_description = "Selects the hero, so that you can move it"
    bl_options = {"REGISTER", "UNDO"}
    name: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        c = bpy.data.collections.get(self.name)
        rig = c and cast.rig_in(c)
        if not rig or rig.name not in context.view_layer.objects:
            say("This hero has no skeleton any more, or it is hidden.", True)
            return {"CANCELLED"}
        cast._object_mode()
        for o in context.selected_objects:
            o.select_set(False)
        rig.hide_set(False)
        rig.select_set(True)
        context.view_layer.objects.active = rig
        return {"FINISHED"}


class DEADLOCK_OT_hero_out(bpy.types.Operator):
    bl_idname = "deadlock.hero_out"
    bl_label = "Take this hero out"
    bl_description = "The hero goes out of the scene. What you added to it stays"
    bl_options = {"REGISTER", "UNDO"}
    name: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        c = bpy.data.collections.get(self.name)
        if not c:
            done("This hero is not there any more.", True)
            return {"CANCELLED"}
        try:
            cast.remove(c)
        except fixes.Cannot as exc:
            done(str(exc), True)
            return {"CANCELLED"}
        Now.found = None
        done("{} is out of the scene.".format(self.name))
        return {"FINISHED"}


class DEADLOCK_OT_load_again(Asks, bpy.types.Operator):
    bl_idname = "deadlock.load_again"
    bl_label = "Load the hero again"
    bl_description = "A new file with this hero, as it is in the game. The file that is open now stays as it is"

    def execute(self, context):
        if self.closed():
            return {"CANCELLED"}
        arm = checks.rig()
        try:
            key = json.loads(arm["dms"])["hero"] if arm else ""
        except (ValueError, KeyError):
            key = ""
        return self.load(key or context.window_manager.deadlock_hero)


class DEADLOCK_OT_load_part(Asks, bpy.types.Operator):
    bl_idname = "deadlock.load_part"
    bl_label = "Load this part"
    bl_description = "Only this part opens here, with the rest of the hero grey and locked"
    part: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    hero: bpy.props.StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        if self.closed():
            return {"CANCELLED"}
        return self.send("part", "The studio makes this part ready.", hero=self.hero, part=self.part)


class DEADLOCK_OT_open_ready(bpy.types.Operator):
    bl_idname = "deadlock.open_ready"
    bl_label = "Open it now"
    bl_description = "Opens the file the studio made. What you didn't save in the open file is lost"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event) if bpy.data.is_dirty else self.execute(context)

    def execute(self, context):
        if not os.path.isfile(Now.ready):
            say("The file is not there any more. Load it again.", True)
            return {"CANCELLED"}
        open_file(Now.ready)
        return {"FINISHED"}


class DEADLOCK_OT_send(Asks, bpy.types.Operator):
    bl_idname = "deadlock.send"
    bl_label = "Send to Studio"
    bl_description = "Your model goes to Deadlock Modding Studio, which shows it on the hero"

    def execute(self, context):
        if maps.MARK in context.scene:
            say(NOT_HERE, True)
            return {"CANCELLED"}
        found, pts = checks.look()
        if stop := next((f for f in found if f["stop"]), None):
            Now.found, Now.points = found, pts
            say(stop["text"], True)
            return {"CANCELLED"}
        if of_studio():
            try:
                bpy.ops.wm.save_mainfile()
            except RuntimeError as exc:
                say(str(exc).strip(), True)
                return {"CANCELLED"}
            s = box.status()
            name = os.path.basename(bpy.data.filepath)
            if s is None:
                say("Saved. The studio takes it when you start it.")
            elif name not in s.get("files", [name]):
                say("Saved. This hero belongs to another mod: open that mod in the studio, then it is taken.")
            else:
                say("Saved. The studio shows what changed in a moment.")
            return {"FINISHED"}
        if self.closed():
            return {"CANCELLED"}
        rid = box.new_id()
        path = os.path.join(box.folder(), rid, "model.blend")
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with cast.away():
                bpy.ops.wm.save_as_mainfile(filepath=path + ".part", copy=True, compress=True, check_existing=False)
            os.replace(path + ".part", path)
        except (RuntimeError, OSError) as exc:
            say("Blender could not save a copy for the studio. {}".format(str(exc).strip()), True)
            return {"CANCELLED"}
        name = os.path.splitext(os.path.basename(bpy.data.filepath))[0] or "Model"
        return self.send("send", "Sent. Your own file stays as it is.", rid, name=name)


class DEADLOCK_OT_send_anim(Asks, bpy.types.Operator):
    bl_idname = "deadlock.send_anim"
    bl_label = "Send animation"
    bl_description = "Sends the animation in this file to the Animations page in Deadlock Modding Studio"

    def execute(self, context):
        if maps.MARK in context.scene:
            say(NOT_HERE, True)
            return {"CANCELLED"}
        arm = checks.animated_rig()
        if not arm and not bpy.data.actions:
            say("There is no animated skeleton in this file.", True)
            return {"CANCELLED"}
        if of_studio():
            try:
                bpy.ops.wm.save_mainfile()
            except RuntimeError as exc:
                say(str(exc).strip(), True)
                return {"CANCELLED"}
            s = box.status()
            name = os.path.basename(bpy.data.filepath)
            if s is None:
                say("Saved. The studio takes it when you start it.")
            elif name not in s.get("files", [name]):
                say("Saved. This hero belongs to another mod: open that mod in the studio, then it is taken.")
            else:
                say("Saved. The studio shows what changed in a moment.")
            return {"FINISHED"}
        if self.closed():
            return {"CANCELLED"}
        rid = box.new_id()
        path = os.path.join(box.folder(), rid, "model.blend")
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with cast.away():
                bpy.ops.wm.save_as_mainfile(filepath=path + ".part", copy=True, compress=True, check_existing=False)
            os.replace(path + ".part", path)
        except (RuntimeError, OSError) as exc:
            say("Blender could not save a copy for the studio. {}".format(str(exc).strip()), True)
            return {"CANCELLED"}
        act = arm.animation_data.action.name if arm and arm.animation_data and arm.animation_data.action else ""
        name = act or os.path.splitext(os.path.basename(bpy.data.filepath))[0] or "Animation"
        return self.send("send_anim", "Animation sent to the studio.", rid, name=name)


class DEADLOCK_OT_check(bpy.types.Operator):
    bl_idname = "deadlock.check"
    bl_label = "Look for problems"
    bl_description = "Too many points, lost bones, lost pictures, scale, UVs, and bone weights"

    def execute(self, context):
        Now.found, Now.points = checks.look()
        redraw()
        return {"FINISHED"}


class Fixes:
    """A button that puts something right. One step to undo."""

    bl_options = {"REGISTER", "UNDO"}

    def work(self):
        raise NotImplementedError

    def execute(self, context):
        try:
            text = self.work()
        except fixes.Cannot as exc:
            say(str(exc), True)
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        Now.found, Now.points = checks.look()
        say(text)
        return {"FINISHED"}


class DEADLOCK_OT_fix_lighter(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.fix_lighter"
    bl_label = "Make it lighter"
    bl_description = "Takes points away where they are seen least, until 190,000 are left"

    def work(self):
        return fixes.lighter()


class DEADLOCK_OT_fix_weights(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.fix_weights"
    bl_label = "Copy bone weights"
    bl_description = "The points follow the same bones as the closest place on the hero"
    everything: bpy.props.BoolProperty(name="All points of what I picked", default=False, options={"SKIP_SAVE"},
                                       description="Also the points that have weights already. Without it, only those that follow no bone")

    def work(self):
        return fixes.weights(self.everything)


class DEADLOCK_OT_fix_eight(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.fix_eight"
    bl_label = "Keep the strongest"
    bl_description = "Each point keeps the 8 bones that pull at it the most"

    def work(self):
        return fixes.eight()


class DEADLOCK_OT_fix_normalize(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.fix_normalize"
    bl_label = "Normalize weights"
    bl_description = "Scales bone weights so every point adds up to 1.0"

    def work(self):
        return fixes.normalize_weights()


class DEADLOCK_OT_fix_scale(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.fix_scale"
    bl_label = "Apply scale & normals"
    bl_description = "Applies negative scale and recalculates face normals outward"

    def work(self):
        return fixes.fix_scale()


class DEADLOCK_OT_fix_uv(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.fix_uv"
    bl_label = "Make UV map"
    bl_description = "Adds a Smart UV Project map to meshes that have no UVs"

    def work(self):
        return fixes.fix_uv()


class DEADLOCK_OT_pack_pictures(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.pack_pictures"
    bl_label = "Pack pictures"
    bl_description = "Packs all external images used on the model into the Blender file"

    def work(self):
        return fixes.pack_pictures()


class DEADLOCK_OT_make_material(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.make_material"
    bl_label = "Deadlock material"
    bl_description = "Adds a Principled BSDF material with Color, Normal, Roughness, Metalness, AO and Emission slots"

    def work(self):
        return fixes.make_material()


class DEADLOCK_OT_fix_pictures(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.fix_pictures"
    bl_label = "Find pictures"
    bl_description = "Looks for them next to your file and in the folders there, and puts them into the file"

    def work(self):
        return fixes.pictures()


class DEADLOCK_OT_fix_folder(Fixes, bpy.types.Operator):
    bl_idname = "deadlock.fix_folder"
    bl_label = "Pick the folder"
    bl_description = "Show where the pictures are"
    directory: bpy.props.StringProperty(subtype="DIR_PATH", options={"SKIP_SAVE"})
    filter_folder: bpy.props.BoolProperty(default=True, options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def work(self):
        return fixes.pictures(self.directory)
