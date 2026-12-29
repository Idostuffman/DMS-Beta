# The match shown in the HUD window

How the HUD looks (layouts, style sheets, pictures, fonts) is read from the installed game each time, by `app/hud_files.py`. Nothing has to be done after a game update.

The game's files don't say who is playing, how much health there is or which items were bought. That one written-down match is `app/hud/scene.json`: names, states and values, no pictures. It only has to be made again when Valve builds the HUD out of other panels. The game must run in a window with a 2560 x 1440 picture.

From the project folder:

1. `python tools/hud_capture/install.py`, then `python tools/hud_capture/start.py` (opens the Sandbox).
2. `python tools/hud_capture/command.py "sv_cheats 1" "map dl_midtown"`, wait for the map, then hand over the same way: `changeteam 2`, `selecthero hero_haze`, then `givelevelupgold 12`, `citadel_unlock_flex_slots`, `giveitem upgrade_...` for the items, `giveallupgrades`.
3. Friends with `citadel_create_unit hero_atlas`, enemies with `citadel_create_unit hero_kelvin enemy`. Right after that `python tools/hud_capture/freeze.py 2`: it waits for two kill messages and stops the time.
4. `python tools/hud_capture/shoot.py final 110` and, in another window, `command.py "hud_damagemeter 1"`, which starts the read-out. The pictures it takes on the way are only for comparing.
5. `python tools/hud_capture/scene.py` writes `app/hud/scene.json`. Then `python tools/hud_capture/install.py out`.

`lanes.json` holds the lines of the lanes on the map, which the game draws by itself, and the example chat is carried over from the old scene, as a private match shows none.
