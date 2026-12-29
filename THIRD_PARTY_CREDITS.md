# Third-Party Credits & Open-Source Attribution

Deadlock Modding Studio would be absolutely nothing without the incorporates ported code, tools and assets from the following open-source projects.

---

## Source 2 Viewer (`ValveResourceFormat`)

- **Project:** [ValveResourceFormat / Source 2 Viewer](https://github.com/ValveResourceFormat/ValveResourceFormat)
- **License:** MIT License ([ValveResourceFormat-MIT.txt](release/licences/ValveResourceFormat-MIT.txt))
- **Copyright:** Copyright (c) 2015 ValveResourceFormat Contributors

### What Was Used / Ported

1. **Bone Constraint Solver ([tools/vrf_constraints.py](tools/vrf_constraints.py))**
   - Ported from `Renderer/Animation/BoneConstraintSolver.cs` in ValveResourceFormat.
   - Implements Source 2 `.vmdl` `AnimConstraintList` evaluation (`TiltTwist`, `Orient`, `Aim`, `Point`, `Parent` constraints) for hero helper bones (scapula, elbow/knee helpers, neck/limb twist bones) in the 3D preview.
2. **Icon & Texture Binary Decoders ([tools/vrf_icons.py](tools/vrf_icons.py))**
   - Ported from `Resource/Resource.cs`, `Resource/ResourceTypes/Panorama.cs`, `Resource/ResourceTypes/Texture.cs`, and `TextureDecoders/DecodeDXT1.cs` / `DecodeDXT5.cs` in ValveResourceFormat.
   - Reads `.vsvg_c` (Panorama vector icons) and `.vtex_c` (`BGRA8888`, `RGBA8888`, `PNG`, `DXT1`, `DXT5` textures) directly in Python without spawning external CLI processes.
3. **Jiggle Bone Solver ([tools/vrf_jiggle.py](tools/vrf_jiggle.py))**
   - Ported from `Renderer/Animation/JiggleBoneSolver.cs` in ValveResourceFormat.
   - Simulates damped tip-spring pendulum motion with cone limits and body-capsule collisions for dangling accessories, hair strands, ribbons, and charms.
4. **Flex Controller & Expression Evaluator ([tools/vrf_flex.py](tools/vrf_flex.py))**
   - Ported from `Resource/ResourceTypes/ModelFlex/` and `Renderer/Renderer/FlexStateManager.cs` in ValveResourceFormat.
5. **Physics / Cloth Collision Capsule Extractor ([tools/vrf_femodel.py](tools/vrf_femodel.py))**
   - Ported from `ValveResourceFormat/IO/Extract/Cloth/ClothExtract.Collision.cs`.
6. **Compiled Sound Header Reader ([tools/vrf_sound.py](tools/vrf_sound.py))**
   - Ported from `ValveResourceFormat/Resource/ResourceTypes/Sound.cs`.
7. **Citadel PBR Viewport Shader ([app/viewport_3d.py](app/viewport_3d.py))**
   - GGX microfacet specular, tangent-space normal Z reconstruction, and rim shading inspired by `Renderer/Shaders/citadel/pbr.frag.slang` and `generic.frag.slang` in ValveResourceFormat.
8. **Source2Viewer-CLI ([tools/extract_game_model.py](tools/extract_game_model.py), [tools/asset_catalog.py](tools/asset_catalog.py), [tools/kit_game.py](tools/kit_game.py))**
   - Uses the official `Source2Viewer-CLI` binary from ValveResourceFormat releases to read VPK archives and decompile/export `.vmdl_c`, `.vtex_c`, `.vmat_c`, `.vsvg_c`, and `.vcss_c` resources.

### MIT License Notice

> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.

---

## Other Open-Source Components

Full license texts are stored in [release/licences/](release/licences/):

- **Lucide Icons** (ISC License) & **Tabler Icons** (MIT License) — UI toolbar, panel, and Blender add-on icons in `app/pictures/icons/` and `blender_addon/deadlock_studio/icons/` ([Icons-Lucide-ISC-Tabler-MIT.txt](release/licences/Icons-Lucide-ISC-Tabler-MIT.txt)).
- **PySide6 / Qt**, **NumPy**, **Pillow**, **PyOpenGL**, **Blender** (GPL-3.0 / LGPL) — see [release/licences/](release/licences/) for details.

---
## Thank yous
Like I said at the very beginning, this project would be nothing without the hard work of the Source Community, please send all these lovely people lots of love and support. I know most people don't read this, but danke fürs lesen and letting me waste your time!!!
