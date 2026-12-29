# SPDX-License-Identifier: GPL-3.0-or-later
"""The Deadlock panel: load a hero from Deadlock Modding Studio, look for problems, send the model back, make the open scene a Deadlock stage, and open the maps of the game, whole or in parts, to change what stands there and how it is lit."""

bl_info = {
    "name": "Deadlock Modding Studio",
    "author": "Deadlock Modding Studio",
    "version": (1, 6, 0),
    "blender": (3, 6, 0),
    "location": "3D View, press N, tab Deadlock",
    "description": "Load heroes, light your scene like a map, open and change the maps of the game, check your model and send it to the studio",
    "category": "Import-Export",
}

import bpy

from . import box, cast, checks, choose, fixes, icons, maps, ops_map, ops_work, parts, stage, state, ui
from .ops_map import (
    DEADLOCK_OT_map, DEADLOCK_OT_map_choose, DEADLOCK_OT_map_close, DEADLOCK_OT_map_fixed, DEADLOCK_OT_map_go, DEADLOCK_OT_map_in, DEADLOCK_OT_map_lamp_own,
    DEADLOCK_OT_map_lamps, DEADLOCK_OT_map_not, DEADLOCK_OT_map_out, DEADLOCK_OT_map_own, DEADLOCK_OT_map_put, DEADLOCK_OT_map_stop, DEADLOCK_OT_map_sun,
    DEADLOCK_OT_map_try, DEADLOCK_OT_thing_own, DEADLOCK_OT_thing_shape, DEADLOCK_OT_things_own, SendsLight, ask_map, choice_now, go_on, want,
)
from .ops_work import (
    DEADLOCK_OT_add_hero, DEADLOCK_OT_check, DEADLOCK_OT_fix_eight, DEADLOCK_OT_fix_folder, DEADLOCK_OT_fix_lighter, DEADLOCK_OT_fix_normalize,
    DEADLOCK_OT_fix_pictures, DEADLOCK_OT_fix_scale, DEADLOCK_OT_fix_uv, DEADLOCK_OT_fix_weights, DEADLOCK_OT_hero_out, DEADLOCK_OT_hero_pick,
    DEADLOCK_OT_hero_put, DEADLOCK_OT_load_again, DEADLOCK_OT_load_hero, DEADLOCK_OT_load_part, DEADLOCK_OT_make_material, DEADLOCK_OT_open_ready,
    DEADLOCK_OT_pack_pictures, DEADLOCK_OT_send, DEADLOCK_OT_send_anim, DEADLOCK_OT_stage, DEADLOCK_OT_stage_put, Fixes,
)
from .state import (
    BARE, CLOSED, FIXES, FOR_PICTURES, LONGEST, NOT_HERE, OLDER, ONLY_HERE, VERSION, Asks, Now, Puts, _picked, another, changed, done, forget,
    heroes, listen, of_studio, open_file, places, put_in, redraw, saving, say, see, show_choice, show_hero, show_place, tick, uid, whole_maps, working,
)
from .ui import DEADLOCK_PT_panel, draw_heroes, draw_light, draw_map, draw_open, draw_stage, draw_thing, draw_version, lines, press, slide, write

CLASSES = (
    DEADLOCK_OT_load_hero, DEADLOCK_OT_add_hero, DEADLOCK_OT_stage, DEADLOCK_OT_stage_put, DEADLOCK_OT_hero_put,
    DEADLOCK_OT_map, DEADLOCK_OT_map_choose, DEADLOCK_OT_map_go, DEADLOCK_OT_map_not, DEADLOCK_OT_map_lamps,
    DEADLOCK_OT_map_fixed, DEADLOCK_OT_things_own, DEADLOCK_OT_thing_own, DEADLOCK_OT_thing_shape, DEADLOCK_OT_map_stop,
    DEADLOCK_OT_map_put, DEADLOCK_OT_map_close, DEADLOCK_OT_map_own, DEADLOCK_OT_map_lamp_own, DEADLOCK_OT_map_sun,
    DEADLOCK_OT_map_in, DEADLOCK_OT_map_try, DEADLOCK_OT_map_out, DEADLOCK_OT_hero_pick, DEADLOCK_OT_hero_out,
    DEADLOCK_OT_load_again, DEADLOCK_OT_load_part, DEADLOCK_OT_open_ready, DEADLOCK_OT_send, DEADLOCK_OT_send_anim,
    DEADLOCK_OT_check, DEADLOCK_OT_fix_lighter, DEADLOCK_OT_fix_weights, DEADLOCK_OT_fix_eight, DEADLOCK_OT_fix_normalize,
    DEADLOCK_OT_fix_scale, DEADLOCK_OT_fix_uv, DEADLOCK_OT_pack_pictures, DEADLOCK_OT_make_material, DEADLOCK_OT_fix_pictures,
    DEADLOCK_OT_fix_folder, DEADLOCK_PT_panel,
)
HANDLERS = ("load_post", "undo_post", "redo_post")


def register():
    icons.register()
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.WindowManager.deadlock_hero = bpy.props.EnumProperty(name="Hero", description="Which hero?", items=heroes, update=_picked)
    bpy.types.WindowManager.deadlock_place = bpy.props.EnumProperty(name="Map", description="Whose light?", items=places)
    bpy.types.WindowManager.deadlock_map = bpy.props.EnumProperty(name="Map", description="Which map?", items=whole_maps, update=ops_map._other_choice)
    bpy.types.WindowManager.deadlock_how = bpy.props.EnumProperty(name="How much", items=[("all", "Full map", "Everything there is"), ("parts", "Choose parts", "You see the map from above and click what you want")], update=ops_map._other_choice)
    bpy.types.WindowManager.deadlock_kinds = bpy.props.EnumProperty(name="What comes in", items=[(k, n, "", 1 << i) for i, (k, n) in enumerate(parts.CALLED.items())], options={"ENUM_FLAG"}, default=set(parts.CALLED) - {"skyline"}, update=ops_map._other_choice)
    bpy.types.WindowManager.deadlock_pictures = bpy.props.EnumProperty(
        name="Pictures", description="The colour pictures on things", default="small", update=ops_map._other_choice,
        items=[("full", "Large pictures", "Best for close pictures, needs the most memory"), ("small", "Small pictures", "Good for most"), ("none", "No pictures", "Only one colour on each surface")],
    )
    bpy.types.WindowManager.deadlock_detail = bpy.props.EnumProperty(name="Shapes", description="How fine the shapes are", items=[("full", "Shapes as in the game", ""), ("light", "Simpler shapes", "Needs less memory")], update=ops_map._other_choice)
    stage.register()
    stage.tell = done
    maps.register()
    maps.tell = lambda text: say(text, True)
    bpy.app.handlers.save_pre.append(saving)
    bpy.app.handlers.depsgraph_update_post.append(changed)
    bpy.app.handlers.load_post.append(another)
    for h in HANDLERS:
        getattr(bpy.app.handlers, h).append(forget)
    bpy.app.timers.register(tick, first_interval=1.0, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(tick):
        bpy.app.timers.unregister(tick)
    for h in HANDLERS:
        if forget in getattr(bpy.app.handlers, h):
            getattr(bpy.app.handlers, h).remove(forget)
    if another in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(another)
    for h, f in (("save_pre", saving), ("depsgraph_update_post", changed)):
        if f in getattr(bpy.app.handlers, h):
            getattr(bpy.app.handlers, h).remove(f)
    maps.unregister()
    stage.unregister()
    for k in ("map", "how", "kinds", "pictures", "detail"):
        delattr(bpy.types.WindowManager, "deadlock_" + k)
    del bpy.types.WindowManager.deadlock_place
    del bpy.types.WindowManager.deadlock_hero
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
    icons.unregister()
