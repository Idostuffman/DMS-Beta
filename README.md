# Deadlock Modding Studio

Change how **Deadlock** looks, moves and sounds, without editing files by hand. Skins, models, accessories, animations, effects, sounds, pictures, the games screen, the light and sky of the map and you can make custom taunts you can play in the game.

![This is a picture that shows famouse demon man "heavy" from the hit valve game Left for Dead 3](image.png)

## Installed or from the source folder

With the setup (or its zip) you don't need Python. Your mods, imports and the working files are then in `%LOCALAPPDATA%\DeadlockStudio`, where an update or an uninstall doesn't touch them: **Settings**, **Show My Files** opens it, and `projects`, `imports` and `cache` below mean the folders in there. **Bring In Mods from an Older Studio**, also in Settings, copies mods out of a source folder. The parts about tests and the command line are only for the source folder, where everything stays beside the program.

`python release/build_release.py` makes the setup and the zip. It needs Python 3.12.10, Inno Setup 7 and the files in `release/downloads`.

## Quick start

1. Double-click `Start Deadlock Modding Studio.bat`. The first start shows what was found on your PC, what is missing and how to get it. You need Deadlock and the Deadlock CSDK; Blender (free) is only needed for FBX and .blend files; 4.2 or newer is best, I tested it with 5.2.1 only. The setup is also under **Settings**, **Check My Setup** if you need to check anything.
2. **Start** (top left) asks what you want to make and shows the steps. Makes it very easy for beginners or if you are a pro you can just go on your own: pick a hero on the left, change it on the right. The box above the heroes switches to troopers and creatures, ability models, pickups, the Hideout and scenery. Heroes with a second body have it as an entry of its own right below them: **Silver, werewolf** and **Calico, cat form**. Each form has its own skins, model and animations. The 3D preview shows the result before it goes into the game.
   - **Skins:** recolour a part, use your own picture or animated GIF, or press **Paint** to open one in your paint program: every save there shows up here by itself. Hold Ctrl or Shift to recolour several parts at once.
   - **Models, single parts:** click a shirt, a hat or a pair of glasses right on the model. Hide it, move, turn or resize it, recolour it, paint on it, or replace it with a model of your own. Drop a picture or animated GIF onto it and it lies on the surface, around curves and folds; drag it into place, move, turn and resize it freely, Ctrl + wheel sizes it, Shift + wheel turns it. **Smaller piece** and **Bigger piece** change how much one click picks. With a model of your own in place of a part, choose at the top whether you change **Your model** or **The part itself**. The original stays as it is: every part can be switched off or undone.
   - **Models, a whole new one:** import GLB, GLTF, FBX, OBJ, STL, PLY, SMD, DMX (from Blender Source Tools or the CSDK) or BLEND. Known skeletons (Mixamo, TF2, Unreal, VRM, Rigify, 3ds Max, Deadlock) are fitted to the hero automatically. Untick parts of the original to hide them. Importing a corrected version under the same file name keeps size, position and all settings. Click a piece of your own model to change its colour, paint on it, put a picture on it, hide it, move, turn and resize it by dragging or with the sliders, or put another model in its place; a corrected version keeps that too. Arms and legs always get the hero's length, so that every animation fits.
   - **Heavy models get lighter by themselves.** More than 200,000 points would make the game slow, so the studio brings such a model down to about 190,000 when you import it. The first time this takes from some seconds to a few minutes, depending on the model. Its shape, pictures and bones stay the same, and a line beside the model says how many points it had and has. This also works for a model on a single part and for accessories. To keep every point, untick **Make heavy models lighter**. The game takes 524,288 points at most, so a model with more always has to be made lighter.
   - **Open in Blender:** the button below the list of heroes makes a Blender file with the body, the guns, the pictures and the animations you tick, or all of them. The arms and legs follow handles at the hands and feet, and the guns move with the hands. Save there with Ctrl+S: a few seconds later the studio says what changed and puts it into your mod, only the parts and animations that are different. **Fewer keys** makes slow movements easier to change and shows how far they are off. The files are in `imports/blender`; the button offers to go on with the last one.
   - **For another program:** the button below it saves the hero as FBX (Maya, 3ds Max, Cascadeur, Unreal, Unity), GLB (most newer programs, websites) or SMD (older Source tools), with the animations you tick. Drop the changed file onto the studio: wrong sizes, files lying on their side and renamed bones are put right, and when it isn't sure, you see both ways and click the right one.
   - **For Source Filmmaker:** choose SFM in the same window. The hero goes right into SFM, in the folder `deadlock_studio`; **Take my heroes out of SFM** removes only what the studio put there. Without SFM you get the folder to put in yourself (Team Fortress 2 must be installed then, for Valve's model compiler). Export an animation in SFM as DMX and drop it onto the studio to bring it back
   - **Edit in Blender** (on a part): opens only that part in Blender, with the rest of the hero in grey and locked. Save in Blender, and the studio offers to use it.
   - **The Deadlock panel inside Blender** (if you like): This is a little add on for Blender that makes modding a we bit easier. Just press **Settings**, **Check My Setup**, then **Add the Deadlock panel to Blender**. After that, press N in Blender's 3D view and click **Deadlock**:
     - **Load this hero** gets any hero from the studio, and the buttons below it get the parts you changed. The studio has to be open.
     - **Send to Studio** gives your model to the studio. A hero or part from the studio is saved, and the studio takes what changed. Any other model is sent as a copy, and the studio asks what it is for.
     - **Look for problems** finds too many points, lost bones, lost pictures, and points that follow no bone or too many. Most have a button that puts them right, and Ctrl+Z takes that back.
     - **Map** brings the Sandbox, the Hideout or the map of real matches into a scene of its own, with its light. Choose **Full map**, or **Choose parts**: the map from above opens in Blender, and you click the lanes, bases and jungle areas you want or pull a box around a spot. You see at once how many things that is and how much memory it needs, and Blender asks first when it is too much for this PC. You can also leave out kinds of things (buildings, small objects, plants, lamps) and take smaller pictures or simpler shapes. Press it again later to add or remove areas: what you moved, added or changed stays. The first time takes a few minutes, later it is quick. It needs Blender 4.3 or newer and was tested with 5.2.1.
     - In an open map **every thing is an object** you can move, turn, copy, delete or give another look, and you can add your own objects and heroes and make pictures and videos. Buildings can't be clicked by accident; one switch in the panel makes them clickable. **Back as in the game** resets one thing or all of them. Every lamp is a light: change its strength and colour, and the walls change with it. Strength 0 or deleting a lamp turns it off; hiding it with H only hides it in Blender. Sliders change the whole light, the sky or the sun. Lamps can't be moved, because their shadows are built into the map.
     - **Put into Deadlock** builds your light and the things you moved or removed into the Sandbox or the Hideout on this PC, **Try it in Deadlock** also starts the Sandbox, and **Take out of Deadlock** brings the game's own map back. Walls, floors, doors and things that belong to your account stay as they are in the game, and what you added in Blender stays in Blender; the panel says so. Players still bump into a moved thing at its old place, and its old shadow stays. The map of real matches is for Blender only: there is no way to put it into the game.
     - The snow and things that move are missing in Blender: the game itself lays the snow over the map. Your installed mods don't show in these maps. A Blender file you save with a map in it reads the shapes and pictures from the studio's folder. If they are ever missing, open the same map again in that file and they come back.
     - **Turn this scene into a stage** gives the scene that is open the sun, sky, fog and colours of the Match map, the Hideout or the Sandbox, with sliders for sun, sky and fog. Your own objects and materials stay as they are. **Take the stage away** gives the scene its old settings back.
     - **Add this hero** puts a hero into the open scene, on the 3D cursor, standing as in the game. Add as many as you like; the X beside a name takes that one out again. These heroes are only for your picture or film: they are not sent to the studio.
     - The panel never goes online. **Take the panel out** in the same place removes it again.
   - **Animations:** click any of the hero's movements to watch it. **Edit this animation** opens it in the Animation Editor with keys you can change; **Use in My Mod** (Ctrl+S) puts the result back. Or replace it with a TF2 taunt, one of your taunts, or an FBX / GLB / BVH / BLEND / SMD file. Animations changed by other mods you have are listed too: pick the version to watch, edit it, or put it into your mod. If a file holds several animations, the studio lists them and suggests the one that fits. The hero saved for Blender holds the gun in the hand: animate it and it moves the same way in the game, leave it alone and it keeps the game's grip. A hand without any posed finger keeps the grip of the original too.
   - **Effects:** give abilities, the gun and its bullets other colours, all at once, per ability or effect by effect.
   - **Sounds:** every sound of the game in one list: guns, abilities, items, voice lines (search what is said), music, menus, map. Click to listen, then drop your file on the line or press **Replace**. **Add extra** keeps the original and mixes yours in, **Mute** silences it. Pick several lines and as many files, and each line can get its own, sorted by name. Cut, change the volume and loop below. Footsteps are locked.
   - **Icons and portraits:** the hero's portraits, or any other picture of the game. The box at the top sorts them into categories: icons, ability icons, health bar, crosshair, minimap, items, menus, ranks, posters and signs, the Hideout. Recolour one, paint on it or replace it. Many icons are drawings (SVG); a normal picture is turned into one for you.
   - **Game Text:** click **Text** on the right rail to edit hero names, lore, loading screens, main menu text, ability and item descriptions, and any localization text in the game.
   - **Add another mod:** merge a finished `.vpk`. Your own changes always lie on top of it, and a skin starts from its picture.
   - **Taunts:** tick **Include my taunts in this mod**. Click one to watch it with its sound on the hero you picked, or press **Edit** to open it again. A new taunt is only for the hero it was made on. **Choose heroes** gives it to more heroes, or to all. **Use for the Cosmetic key** sets the taunt that this hero plays with one key; every hero can have another one. **Camera moves back** sets how far the game's camera goes away during that taunt. Make new ones in the **Animation Editor**.
3. Press **Try it with (your hero)** (`Ctrl+T`): the mod is built and installed, and Deadlock starts right in the Sandbox with that hero. If a test is still running, the studio offers to close it first. The Animation Editor has the same as **Try it in the game**.
4. To play with the mod normally, close Deadlock and press **Put it in my game**. Under **More**, **Share** makes a zip, **Build only** makes just the file, and **Uninstall** takes out only the mod you have open. **Preview cloth note** (bottom right of the 3D view) and **Who can see this?** in **I'm stuck** explain what other players see and how Deadlock's in-game Rubikon cloth differs from the preview. With Deadlock Mod Manager on your PC the button is called **Build for Mod Manager**: see below.

The line under **Changes in this mod** says whether Deadlock has your mod, and whether your latest changes are in it.

## More tools

- **I'm stuck** (bottom right of the main window, bottom left of the others, or F1; "?" on every page): help for what you are doing right now. Type what you see, such as "model is red". The studio looks for the usual reasons by itself, asks one question at a time, and has a button for a fix where that is safe. "Show me" points at the real buttons. In Simple, words such as VPK or DMX are explained under the mouse. It also works offline...that's about it.
- **Copy a help report** (in the help): versions, the files of your mod, the last problem and the end of the log, for somebody who helps you. Your Windows name and private folders are taken out, and you see it before it is copied. The studio sends nothing.
- **Simple or Advanced** (top): Simple is on at first and hides what most mods don't need, such as Versions, For another program and raw material values, and the finer tools of the Animation Editor. Advanced shows everything. Your mods stay the same, and what you already used stays in sight. **Show Me Around** in Settings repeats the first look around.
- **Accessories** (on the Body and clothes page): put hats, glasses and other things on any hero. If you own Team Fortress 2 or another Source game, its cosmetics are listed there: drag one onto the hero. **My collection** holds your own models, and parts you kept with "Keep as an accessory". They sit by the measures of the body that is there, also of your own model.
- **Bring in from other games** (below the heroes): things to wear, weapons, characters, animations, sounds and pictures of Team Fortress 2 and other Source games on your PC, with search. Click an animation and your hero does it, click a sound to hear it; nothing changes until you press **Use it**. **Add a folder** lists models, sounds and pictures you have downloaded. The other games are only read. When you share a mod, the text for its page names what is from where.
- **HUD** (on the right): the HUD of your own Deadlock, drawn from the game's files, so it is right after an update too. Drag its parts to another place, make them larger, fainter or hide them. Colours of the health bar and the whole interface, your own crosshair picture, and direct font importing (`.ttf`/`.otf`). Colour and gap of the game's own crosshair are in Deadlock's settings.
- **Map** (on the right) offers two windows. **Colours, sky and posters**, for your mod: brightness, contrast, warmth and glow, and another sky for matches and for the Hideout, also from your own panorama. The light counts for both maps together. Lamps, shadows and houses are built into the map file, and a mod can't change them.
  - **Light of the map** changes the built-in light of the Sandbox and the Hideout: strength and colour of the light on walls and floor and on heroes and things, strength and colour of the sky in the Sandbox, and strength, colour, direction and height of the sun in the Hideout. It is only for this PC and not part of a mod you share, and the map of real matches stays as it is. The studio makes a changed copy of the map (about 300 MB) in `citadel/addons/maps`; the game's own file is not touched. **Take out of Deadlock** removes it again. When Steam has updated the map, the studio says so at the start, and one click makes the copy again.
- **Mod Library** (top): every mod in Deadlock with a switch, what it changes, and which one wins when two change the same thing. It also takes zips and mods that come in several pieces, and tells you when a download is damaged. Deleted mods go to the recycle bin. **Repair** helps after a game update: it also finds files the game has moved.
- **Versions** (below the preview, in Advanced): several looks of one mod, such as "Blue" and "Red". **Copy look to another hero** takes over colours, accessories and pictures.
- **Effects** can also be made larger, faster or thicker.
- **Photo studio** (above the preview): backgrounds, light and poses for pictures and short films of your mod.
- **With Deadlock Mod Manager** the studio builds and that program manages. **Build for Mod Manager** makes a zip (all versions of your mod in one, if you like), checks it and shows what to do: Mods Library > Add Local Mod, with name, author, category and description ready to copy. The check looks at the zip and every mod file in it, the names, the hero in the title, files that your Deadlock doesn't have, unchanged game files and leftover sources. **Several mods at once** makes a folder that it reads under "Import from other mod managers". The studio then no longer puts mods into the addons folder or changes that program's list, and the Mod Library only shows. Two exceptions: the copy for **Test with a hero** goes in for the test and out again when you close the game, and **Light of the map** still keeps its map copy in `addons/maps`.
- Valve has published no rules for mods in Deadlock, so using them is at your own risk.
- **Share** makes a zip, or a whole package with description and pictures for a mod site. It can also pass on the whole project with all its files, so a friend, or you on another computer, can go on with it.
- **Take changes from another project** (Add another mod page): bring in what somebody else changed. Where you both changed the same thing, you choose.
- **Nothing gets lost:** your mod is saved by itself. If that fails, the window says "Not saved" and tries again. Earlier states are kept in `projects/backup` and offered when a project file is damaged.

## Taunts in the game

- Hold **Ping** (middle mouse), move to **Taunts**, pick one, that's it. It's a little mod that ships with this project!

## Good to know

- The taunt wheel holds 12 taunts and shows all of them for every hero. If a taunt is not for the hero you play, you see a short message and nothing happens.
- A mod with a taunt for all heroes takes one to two minutes to build the first time. After that only what changed is built again.
- A merged mod that has taunts of its own: with **Include my taunts in this mod** on, yours take their place.
- If you open a taunt in the Animation Editor, change to another hero and save, the studio asks whether it is for that hero too, only for that hero, or a new taunt.
- Replaced animations lose footstep and whoosh sounds that are built into the original; the build log says when.
- Only the hero's moves and the sound of a taunt go into the game. Props, lights and cameras stay in the editor.
- Some movements are layers on top of others and can't be replaced; they are greyed out.
- A model without a skeleton follows the nearest part of the original body. Rig it first (for example with Mixamo) if arms or legs bend badly.
- Shine, bumps and glow of your own model are used in the game; the preview shows its colours only.
- Effects only play in the game; the Effects page shows their colours. Effects that others use too are marked with "also" and only change when you pick them yourself; then they change for everyone listed.
- Scenery is often built into the map itself. Such pieces keep their look in the game, whatever you change.
- Skirts, capes, coats and long hair of your own models can move like cloth: pick the part on the Body and clothes page and tick **This part swings**. **Show it walking** plays it in the 3D view, also before anything is painted. The game's own cloth moves a little differently, so test it in the game too.
- Without that tick, a long coat from another hero follows the hips, not that hero's cloth.
- If another installed mod changes the same hero and its number is lower than 50 (like `pak02`), the game shows that one.

## Animation Editor

1. **Pose directly in the viewport** (Source Filmmaker style):
   - Click a bone, then drag a hand or foot: the arm or leg follows (IK). Drag an elbow or knee to swing it. `W` moves, `E` rotates, `Ctrl+click` adds to the selection.
   - **Pin Feet / Hands** keeps them planted while you move the hips.
   - `Tab` switches between posing and moving whole objects, weapons, props, lights and cameras.
2. **Animation Set Editor (left):** drag a preset (Rest Pose, Mirror, Previous Key, Next Key, In-Between, Smooth, Exaggerate, Copied Pose) to blend the selected controls towards it. Pick controls in the tree, type exact values below it.
3. **Timeline:** `F2` Dope Sheet, `F3` Motion Editor (soft time selection, so an edit fades in and out), `F4` Graph Editor. Auto Key is on by default; turn it off to preview a pose and press **Set Key** to keep it.
   - Right-click keys and choose **After These Keys**: Hold, Linear, Smooth or Ease In and Out, for these keys alone.
   - The **Timeline** menu starts or ends the clip at the playhead, changes its length, adds a pause or cuts frames out.
   - **Plant Feet** (above the viewport): a foot that stands in the same place at two keys stands still between them too, also in the game.
   - **Timeline > Add Music or a Voice Line** shows a sound under the timeline. Drag it to choose when it begins, right-click it for volume and more. It becomes part of the taunt. For hero animations it only helps you with the timing.
4. **Pose & Taunt Library (right):** ready poses, starter animations, Team Fortress 2 taunts and your own files (FBX, GLB, BLEND, BVH, SMD). Export FBX files with the character mesh ("With Skin" on Mixamo), otherwise they have no bind pose and are refused.
5. Save the scene (`Ctrl+S`), then **Taunt Wheel and Install** and **+ Add Current Scene** to add it to your taunts.

## Templates for hero pictures

Open **Pictures** and press **Get a template**. You get a page like a printer's template: a field for each of the hero's seven pictures with its name and size, cut lines, guide lines measured from all heroes in the game, and a legend. You can also get a larger page for just one picture.

1. Paint inside the fields, over the lines or on a new layer above them. Leave the template's own layer visible. Fields you leave empty stay as they are in the game.
2. Save as PNG with transparency, in the size of the whole page. If you opened it with "paint on it now", every save shows up in the studio by itself.
3. Otherwise press **Replace** or drop the file on the window. The studio cuts out each field and puts it in the right place. Lines and words are left away. Don't crop the page. If you erase a field later and save, the game's picture comes back.

## Disk space

The studio keeps copies of game files in `tools/cache` (installed: `cache`), so heroes and builds open fast. It clears what was used longest ago above 8 GB. Change the size or press **Clear Now** in **Settings**. Your mods, imports and projects are never part of it.


## CLI Usage

```bash
python taunt_studio.py              # Open the studio (default)
python taunt_studio.py build        # Taunts only: build dist/pak50_dir.vpk from taunts_manifest.json
python taunt_studio.py install      # Rebuild, then copy VPK + CFG into Deadlock (close the game first)
python taunt_studio.py export-zip   # Create shareable dist/DeadlockTauntMod_pak50.zip
```
