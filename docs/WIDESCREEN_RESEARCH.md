# Bomberman Land 3 widescreen: research and possible solutions

Goal: a 16:9 patch where everything looks right: the 3D world shows more at the sides (Hor+),
and the 2D (menus, HUD, BOMPAD, text windows, title, comics) keeps its shape instead of being
stretched.

All addresses are for the Japanese executable `SLPM_626.43` (CRC A72FEACC). The English patch
keeps the same code and CRC, so everything here applies to both. Battle Mode is a separate
program, `BATTLES.ELF` (CRC 0C7FC345), covered in its own section.

## 1. Where things stand

**Version 1.0** (2026-11-29) is test 14 with the final group names (section 3.7); the patch
words are the same. History: **test build 9:** `SLPM-62643_A72FEACC.pnach` has the 3D fix, the flat-layer fix
and the 2D squeeze (3.1-3.3), with an in-game on/off switch for the 2D part (hold L1, press
SELECT). Since test 8 it also covers Battle Mode, with its own patch file (3.6). How to try it:
`README.md`. Test results: section 6. (Test 10 tried moving the HUD out to the screen edges and
was dropped, 3.2b.) **Test 11** squeezed Battle Mode's raster blits too (3.6). **Test 12**
squeezed Battle Mode 2D drawn with no current camera, squeezed full-screen pictures, cut sprites
at the 4:3 picture, and set the ultrawide picture shape as a ratio (43:18). **Test 13** fixes its
float compares (EE encodings, section 6): the main game's code is the test 9 one. **Test 14**
turns off Battle Mode's TV flicker filter.

Before it, the old patch (one word at 0x1327D8) only widened the 3D camera. On a 16:9 screen:

| Part | Status | Why |
|---|---|---|
| 3D world (park, zones, attractions, Kart) | OK | every camera goes through one function, `Camera_BuildMatrices` |
| 2D UI (menus, HUD, BOMPAD, text, title, comics) | stretched | the 2D code writes screen positions itself, so the camera fix never reaches it |
| Minigame layers drawn by VU1 with a flat camera | stretched | a separate orthographic path |
| Battle Mode | stretched | different program (RenderWare), the patch doesn't apply to it |

## 2. How the game draws a frame (main executable)

One DMA chain per frame, built on the EE and sent to the GS via VIF1:

- **3D** goes to VU1 (VIF UNPACK + MSCAL). The VU1 microprogram projects vertices with the matrices
  built by `Camera_BuildMatrices` (0x132740) and kicks them to the GS (PATH1).
- **2D** is written by the EE as raw GIF packets inside **VIF DIRECT chunks** (PATH2):
  - `FUN_0012e830` opens a chunk: it reserves one quadword for the DMA/VIF tag at the
    current buffer pointer (`gp-0x64AC`, start saved at `gp-0x64B8`, "open" flag at `gp-0x64BC`).
  - The 2D code appends GIF data: REGLIST sprites (regs PRIM RGBAQ UV XYZ3 UV XYZ2, the
    `...D310` register lists, NREG 1-12), and PACKED A+D register writes (TEST, ZBUF, TEX0,
    ALPHA, SCISSOR_1 0x40, XYOFFSET_1 0x18, ...).
  - `FUN_0012e860` closes it: writes the DMA `cnt` tag and `VIF DIRECT | qwc` in front.
  - **Every 2D draw in the main game and in the BOMHOUSE, KART and MINIGAME overlays goes
    through these two functions** (67 call sites in the main ELF, 35 in BOMHOUSE, 34 in KART,
    8 in MINIGAME). The texture cache (`FUN_00143160`) closes the chunk, uploads, and reopens it.
- Screen positions in the 2D packets are GS 12.4 fixed point: `pos * 16 + 0x8000`
  (101 such sites in 19+ functions), or via a matrix whose translation is (32768, 32768)
  (`Sprite_DrawCallback` 0x1D1BB0, `FUN_001373f0`). Either way the result lands in the same
  DIRECT chunks, centred on GS X = 0x8000.
- `XYOFFSET_1` is set per viewport by `FUN_00137980` (value = table entry + 0x8000; full screen
  gives 0x6C00, so window X 320 = GS X 0x8000). `SCISSOR_1` by `FUN_001379e0`.
- `maybe_Viewport_UploadFrameState` (0x131A10) also has an **orthographic VU1 mode**: when a
  layer's flag at `0x36E5F0 + layer` is set, VU1 draws with a 2/width, 2/height screen matrix
  instead of the camera. Only MINIGAME.BIN turns it on (layers 1 and 9, at 0x3F7544 / 0x3F7550).
- Game code does read the camera matrices, through getters by layer: 0x132430 (view), 0x132480
  (view x projection), 0x1324D0 (+0x140), 0x132520 (projection), 0x132570 (screen matrix). Some
  callers project a 3D point to the screen with them (e.g. `FUN_00184E70`: view, projection and
  screen into `FUN_00127480`, then the result places a 2D sprite with `FUN_001D56C0`; also
  0x18E8D8, 0x1ACCB4, 0x1C2C64, 0x1C2DE0, 0x28DCC4). The projection is already widened, and the 2D
  squeeze then moves the sprite towards the centre a second time, so **a marker that follows
  something in the 3D world would sit too close to the centre**. Not seen in game yet; if one
  shows up, the fix is to leave those sprites out of the squeeze (or to unsqueeze their position).
- The whole frame is built in one go inside `Gfx_KickFrame` (0x12FEA0), in DMA order:
  1. a first chunk (`FUN_00131E80`): FRAME_1 = the screen, ZBUF, XYOFFSET_1 0x6C00, SCISSOR, then
     the clear (A+D sprite strips); closed from 0x13012C (caller ra 0x130134)
  2. `FUN_001373F0` draws the 23 layers in order: for each one `maybe_Viewport_UploadFrameState`
     (viewport, scissor, matrices), then the layer's queued draws (`FUN_00140060`), which open and
     close their own chunks. It also sets the 2D matrix (scale w/640, h/448, translation 32768).
     Before layer 0x11 it runs the glow effect `FUN_0012F710` twice: copies of the frame buffer at
     1/2 and 1/4 size and back, in its own chunk (closed from 0x12FE68)
  3. `FUN_0012F000`: a deflicker pass (the frame copied with half-pixel Y offsets). Its chunk is
     closed by `FUN_0012E9B0` with a DMA `end` tag, not by the close function, so the hook never
     sees it
- Render-to-texture: `FUN_001367F0` (a 128x128 texture), `FUN_001755F0`, `FUN_00188E10` and
  MINIGAME.BIN point FRAME_1 elsewhere (`FUN_00137E20` writes FRAME_1, reg 0x4C), draw with their
  own XYOFFSET and scissor, then point it back at the screen.
- Pad: the buttons held are at gp-0x64E8 (halfword per pad), pressed this frame at gp-0x64F0,
  updated by `FUN_0012DAF0`.

## 3. Solutions, by part

### 3.1 3D world: keep the current fix (and tidy it)

- 0x1327D8 `lui a1, 0x4420` (640.0) -> `lui a1, 0x4455` (852.0). Covers every camera, every
  viewport, Kart split-screen included (the aspect already uses each viewport's width/height).
- **The sky has its own projection** (test 9). `FUN_00132EB0(out, layer, near, far)` builds a
  copy of a camera's projection with other near and far planes; the park sky dome uses it
  (callers 0x2662F0 / 0x266688), and so do three places in KART.BIN (0x56468, 0x57054, 0x58884).
  It divides by the screen width it reads (`FUN_001333C0`, 640) where Camera_BuildMatrices
  divides by the constant at 0x1327D8, so up to test 8 it stayed 4:3: in two dumps a small camera
  turn moved distant trees 64 pixels and the sky 124 (3440x1440), so the sky seemed to spin with
  the camera. 0x132F44 `mtc1 v0,f0` -> `lui v0, <camera width>` and 0x132F50 `cvt.s.w f2,f0` ->
  `mtc1 v0,f2` give it the same number as the camera. `tools/test_walker.py` runs both builders on
  one layer and checks the sky's x scale equals the camera's, as it does in the original game.
- Exact 16:9 needs 853.33; 852 is 0.16% narrower. Not visible, so not worth more instructions.
- The clip-space matrix is the one widened, so VU1 clipping widens with it. **To check in game:**
  objects popping in or out at the left/right edges would mean some EE-side culling still uses a
  4:3 frustum.

### 3.2 2D UI: recommended, one hook where the 2D chunks are closed

Hook `FUN_0012e860` (close DIRECT chunk). Before writing the tag, walk the GIF data of the chunk
(from `[gp-0x64B8] + 16` to `[gp-0x64AC]`) and squeeze every 2D X coordinate towards the centre:

```
X' = C + ((X - C) * 3) >> 2        C = XYOFFSET_1.X + 320*16 (0x8000 for full screen)
```

What the walker does:

- Reads each GIF tag (NLOOP, EOP, FLG, NREG, REGS) and steps through its data:
  - **PACKED**: for descriptors XYZ2 (5), XYZF2 (4), XYZ3 (0xD), XYZF3 (0xC), X is bits 0-15.
    For A+D (0xE), the register is the byte at +8: XYZ2/XYZ3/XYZF2/XYZF3 -> squeeze X;
    XYOFFSET_1 (0x18) -> remember OFX for C; SCISSOR_1 (0x40) -> squeeze SCX0/SCX1 unless it
    is full width (0..639). PRIM (0x00) -> remember type and TME for the next vertices.
  - **REGLIST**: 64-bit values, two per quadword (padded if odd); same rules on XYZ* values.
  - **IMAGE** (FLG 2/3): skip NLOOP quadwords (texture data).
- **Full-screen fades stay full**: an untextured sprite (TME = 0) whose two X values span the whole
  window is left alone, so fades and flashes still cover the whole 16:9 screen.
- **Viewports move with the 2D** (test 2): `XYOFFSET_1.X` is squeezed around the full-screen value
  0x6C00 and `SCISSOR_1` around pixel 320 (unless full width). A full-screen viewport doesn't
  change, so the 3D still fills the sides; a small viewport (the 8 Character Select previews,
  72x98 each, `FUN_00132A40`; Kart's 4-player quarters) moves to where its 2D frame went, and the
  camera fix already makes its contents 3/4 as wide. Vertices drawn after a moved offset get the
  difference added, so they land where the game meant them.
- **Chunks from the graphics core are left alone** (still parsed, to track XYOFFSET and FRAME_1):
  the frame start in `Gfx_KickFrame` (ra = 0x130134) and the glow effect `FUN_0012F710`
  (0x12F710-0x12FE9F, it copies the frame buffer). Test 1 also skipped the viewport set-up in
  `maybe_Viewport_UploadFrameState`; test 2 doesn't, because small viewports must move.
- **Only drawing into the screen moves**: the walker follows FRAME_1. The frame start's FRAME_1 is
  the screen; while FRAME_1 points anywhere else (render-to-texture), nothing is changed, so
  generated textures keep their shape.
- **The overlay layers are cut at the 4:3 picture** (test 4): the frame's 23 layers are drawn in
  order and the one being drawn is at gp-0x643C. Layers 1-16 are the 3D world; 17-22 are the
  overlay (the layout sprites go to 0x11, 0x15 and 0x16; the glow runs just before 0x11). In
  layers 17-22 a full-width `SCISSOR_1` becomes pixels 80-559, so all 2D there stops at the 4:3
  picture whatever primitive it uses. The main menu circles weren't sprites or plain quads, so
  the test 3 cut missed them. Fades: when an untextured vertex on or past a screen edge shows up,
  the last scissor cut of the frame is put back to full width (the frame is still being built,
  so the earlier packet can still be changed), so fades and flashes cover the whole screen.
- **A 3D layer that draws 2D past the 4:3 picture is cut too** (test 5): the main menu background
  (`FUN_00254BE0`, the task made by `FUN_002557D0` for front-end screens 1-6) is 32 layout sprites
  (circles) at random x in -384..383 (centre 0), drawn in a 3D layer, so the overlay rule missed
  them. The walker remembers each 3D layer's full-width scissor and, when that same layer draws
  a textured vertex outside pixels 80-560, cuts it to 80-559 (a fade can still put it back).
  In the Kart race dump no textured 2D goes past the screen edges, so in-game 3D isn't affected.
- **The Kart minimap follows the squeeze** (test 6): the minimap is drawn by `FUN_00136C10`
  (only Kart calls it, from 0x3D6044). It sets `SCISSOR_1` for a window placed relative to the
  screen centre (a 2D chunk, squeezed by the walker), then builds an orthographic clip matrix and
  a screen matrix for the window on its stack (X scale w/2 at sp+0xB0, X translation
  2048 + offset + w/2 at sp+0xE0) and uploads them with `FUN_00141AA0` / `FUN_001419F0`. The
  road and the kart markers are VU1 3D (PACKED RGBAQ + XYZF2 strips), so in tests 1-5 the window
  moved inwards and the road stayed outside it: a dark box. `src/minimap.s` replaces the
  `jal FUN_00141AA0` at 0x136E38: it multiplies the X scale by 0.75 and squeezes the X
  translation around 2048, then goes on to `FUN_00141AA0`. (Test 5 had patched Kart's
  custom-matrix callbacks `FUN_0040E370` / `FUN_004107A0` instead; those are queued into layers
  1-4 for 3D-world effects, so that code never touched the minimap and was removed.)
- **Textured 2D stops at the 4:3 picture** (test 3): after the squeeze, textured sprites (2
  vertices) and axis-aligned quads (4 vertices, fan or strip) in REGLIST rows are cut at pixels
  80 and 560, with U adjusted; one entirely outside gets zero width. Backgrounds the game draws
  wider than the screen no longer spill into the sides: 2D-only screens get clean black sides,
  and menus drawn over the 3D world show the world at the sides. Untextured drawing isn't cut,
  so fades still cover the whole screen. Rows using ST (floats) or rotated quads are left alone.
- **Screen captures get the full screen** (test 8): opening the BOMPAD copies the screen once
  (`FUN_00188E10`: one 640x448 sprite from the frame buffer into another buffer, then a download
  to RAM) and draws that copy, darkened, behind the BOMPAD every frame. `FUN_001755F0` does the
  same at half size (a 320x224 thumbnail). Neither sets `SCISSOR_1` before its copy sprite; both
  count on the scissor left by the chunk before being the full screen. With the overlay rule
  above, that scissor is the cut one, so only the middle of the screen was copied and the sides
  of the BOMPAD background showed old video memory (found in a GS dump: the uploaded 640x448
  picture changes content exactly at pixels 141 and 499, the 3440x1440 cut). `src/capture.s`
  replaces their `jal FUN_00137E20` (FRAME_1 for the capture buffer, 0x188F38 and 0x1756E8): it
  writes FRAME_1 as before and then `SCISSOR_1` = 0..639 x 0..447, the value the game expects.
  The walker leaves that scissor alone because FRAME_1 is no longer the screen. The minigame
  overlay has its own copy of the thumbnail capture (`jal FUN_00137E20` at 0x475F38); overlay
  code shares its addresses with other overlays, so it would need a conditional patch. Not done
  yet: no screen with that thumbnail has been seen.
- **The frame buffer drawn onto itself stays** (test 2): textured vertices are left alone while
  `TEX0_1` is a 640-wide colour buffer (TBW 10, PSMCT32/24/16). That's the ripple effect
  `FUN_001E2300` (the frame buffer as a texture, warped by a grid) and any screen copy. Paletted
  640-wide textures (the title logo, PSMT8) are still squeezed.

Why this one:

- One place covers the main game and all overlays (menus, park, attractions, minigames, Kart HUD),
  including sprites drawn through matrices, which per-site patches would miss.
- No change to any game data or layout; the original game logic is untouched.

What it looks like:

- Every 2D element keeps its shape and sits in the centre 4:3 area. On in-game screens the 3D world
  fills the sides; on 2D-only screens (title, menus, comics, credits) the sides are empty
  (pillarbox), which is how a 4:3 picture looks correct on a 16:9 screen.
- HUD items near the corners move inwards (they stay inside the 4:3 area). Anchoring them to the
  16:9 corners instead isn't safe in general, because one HUD element is drawn as many sprites
  that would come apart. Possible later for specific screens, with per-screen rules.

Space for the code (the walker is 493 instructions in test 8, the minimap hook 21, the capture code 23):

- **Used since test 3: 0x10E3B0-0x10EE77** (946 words): ten unused functions of Sony's memory
  card library (`FUN_0010E3B0` to `FUN_0010ECD8`, the start of a run of 20). No jal, j, address
  pair, pointer in data or branch to them in the ELF or the overlays
  (`tools/find_free_code.py`), and Ghidra finds no references to any of the ten. The English
  patch doesn't touch them. Walker from 0x10E3B0, minimap hook at 0x10ED00, capture code at
  0x10ED58, variables 0x10EDC0-0x10EE5B (not written by
  the patch file, so they keep their values from frame to frame).
- Tests 1 and 2 used 0x1167E0-0x116CD7 (318 words, four more unused memory card functions); the
  cut didn't fit there. It's free again.
- **Not usable: 0x127108 and 0x127690.** They were the first candidates, but the English patch
  already uses both (its credits screen and auction helpers).

Alternatives considered:

| Option | Verdict |
|---|---|
| Patch the 2D math in each drawing function (101 `+0x8000` sites, plus the sprite matrices) | Many patches, easy to miss one; the matrix path (layout sprites) would still be stretched |
| Change the 2D matrix scale (`lui v0, 0x4420` at 0x137444) | Already tried: no visible effect, most 2D doesn't use that matrix |
| Emulator settings only | Not possible: PCSX2 can stretch or not stretch the whole picture, it can't tell 2D from 3D |
| Walk the whole frame's DMA chain at `Gfx_KickFrame` instead | Same idea, more work (must follow tags across the chain); no gain over the close hook |

### 3.2b HUD anchoring (test 10: tried, dropped)

With the squeeze, every piece of 2D sits inside the 4:3 picture, so on a wide screen the HUD is
far from the edges. Test 10 moved HUD elements back out, each as a whole, so they kept their shape.
**Result:** the rule works on menus too: on the main menu the item labels, the title, Back / Next
and the preview picture slid out to the edges while the menu background stayed in the 4:3 area.
Dropped at the owner's request: the 2D stays in the centre 4:3 area as in test 9. `src/hud.s` is
kept for reference but isn't built (`tools/build_pnach.py` doesn't use it); the walker, the
build and the tests are the test 9 versions. If it's ever tried again, it needs a limit: only
the draw functions of in-game HUDs (e.g. KART.BIN's HUD draws), or no moving at all in frames
that show a menu. What was learnt:

- **What an element is.** The frame's 23 layers are lists of queued draws: `FUN_00137660(draw,
  arg, arg1, layer, bucket)` queues one (nodes of 0x18 bytes from the pool at gp-0x6464:
  next, draw, arg, arg1, layer u16 at +0x10, bucket u16 at +0x12), and `FUN_00140060(layer
  entry, bucket)` calls them in order with `jalr v0` at 0x140098 (layer entries at 0x36F060,
  12 bytes each; bucket lists 16 bytes each; bucket counts per layer at 0x2B5DB0). Each HUD
  widget is its own queued draw: Kart queues its HUD from KART.BIN into layers 17 and 21
  (0x3D02E0 .. 0x3D5A40), sprite objects go through `FUN_001dad50` (draw 0x1DAFC0), text windows
  through the 0x1D41F0 family. In the Kart race dump the HUD draws are separate groups of chunks
  without any SCISSOR_1 or XYOFFSET_1 of their own: "th", LAP + "/", "1" (the timer's digits), HP /
  FP, the speedometer, its digits, the needle, "8", "1" + "2" (the lap numbers). "8" and "th", and
  the lap label and its numbers, are separate draws, so the rule must move them the same way.
- **The rule.** For each queued draw of an overlay layer (17-22), the walker notes every 2D X it
  squeezes while that draw runs (window X before the squeeze, and the address). When the draw
  returns: all on the left of the centre (largest X <= 320) -> every noted X moves left by
  320 * (1 - k); all on the right (smallest X >= 320) -> right by the same; across the centre ->
  stays. The window X then ends at X * k (left) or 640 - (640 - X) * k (right): each element
  keeps its shape and its distance from the edge is scaled like everything else (16:9: HP bar
  24..232 -> 18..174; the timer's right end 599 -> 609).
- **Left alone:** a draw that writes SCISSOR_1 or XYOFFSET_1 (the Kart minimap: its road is VU1
  3D that follows its own matrix, src/minimap.s), draws into something other than the screen,
  draws with the frame buffer as texture, uses an offset other than the full-screen one, or notes
  more than 512 coordinates. VU1 drawing in an overlay draw isn't seen by the walker; if a HUD
  element mixes VU1 3D and 2D, its 2D would move without the 3D.
- **Scissor.** The overlay layers' full-width scissor is cut to the 4:3 picture (test 4). The
  walker now notes each overlay layer's cut (per layer); when a draw of that layer moves, the
  layer's scissor goes back to 0-639 so the moved element isn't cut off. The per-sprite cut of
  test 3 still keeps wide backgrounds of the other draws inside the picture.
- **Risk:** menus and dialogues built from several draws, some entirely on one side (a cursor, a
  name tag, a Yes / No box), would come apart; HUD rows that cross the centre (a minigame's
  "HI-SCORE 300 SCORE 0" row) keep their centre piece and move their ends. Markers that follow
  the 3D world (if any are drawn in overlay layers) would move off their target when entirely on
  one side. Test 10 shows how much of this happens; if needed, the rule can be limited (by layer,
  by draw function, or by turning it off for frames that show a menu).
- **Code (test 10 only, not in the build now):** `src/hud.s` at 0x10EE80 (the rest of the unused memory card run, 0x10EE78-0x10FF07,
  original CRC 44F81A1A), variables from 0x10F400, the noted addresses 0x10F440-0x10FC3F. Hooks:
  0x140098 `jalr v0` -> `jal 0x10EE80`; in the walker, squeeze_x calls `hud_note` while H_ON is
  set, a SCISSOR_1 or XYOFFSET_1 write clears H_ON, `sc_cut` notes the layer's scissor, and the
  frame start calls `hud_kick` (clears the notes, reads R1 + SELECT).
- Tests (in `tools/test_walker.py` during test 10, removed with the code): the game's own `FUN_00140060` ran queued test draws
  that close their chunks through `FUN_0012e860`: left, right, across, exactly at the centre,
  several draws in a row, scissor / XYOFFSET / render-to-texture / too many coordinates (stay),
  3D layers (stay), the layer scissor going back to full width, both switches.

### 3.3 Minigame layers drawn by VU1 with a flat camera

`maybe_Viewport_UploadFrameState` builds that screen matrix with a shared 1.0 for both axes
(`lui v0, 0x3F80` at 0x131AE0, used by `mul.s` at 0x131B04 for X and 0x131B40 for Y). Two words:

```
0x131AE0  lui v0, 0x3F80  ->  lui v0, 0x3F40   (0.75 for X)
0x131B40  mul.s f0,f0,f2  ->  nop              (Y keeps 2/height, as times 1.0)
```

The layer's centre comes from a separate term, so it stays centred. Only MINIGAME.BIN uses this
mode (layers 1 and 9): find which minigame and check it in game.

### 3.4 Full-screen pictures: a choice to make

2D-only screens drawn from a large picture (title background, comic pages, some menu backgrounds)
are drawn as strips, so the walker squeezes them like everything else: correct shape, empty
sides. The alternative is to keep big textured pictures full width, which fills the screen but
stretches the art and misaligns anything drawn on top. Recommendation: squeeze (correct shape),
then decide screen by screen after seeing it.

Effects that copy the frame buffer back onto itself would shrink if squeezed. Handled: the glow
effect (`FUN_0012F710`, skipped by return address), the deflicker pass (`FUN_0012F000`, never seen
by the hook), render-to-texture (skipped through FRAME_1) and, since test 2, anything textured
from a 640-wide colour buffer (the ripple effect `FUN_001E2300`, which shrank the room picture in
test 1).

Backgrounds drawn wider than the screen (the main menu circles, Character Select and Attractions
checkers, the Attractions picture grid, the Accessories tiles) showed their off-screen parts at
the sides once squeezed, with gaps where the original never drew anything. Test 3 cuts textured
2D at the 4:3 picture instead (see 3.2).

### 3.5 Text and small art

Squeezing to 3/4 width samples the 2D textures at 0.75. In PCSX2 at 2x internal resolution or
more this looks clean. At native resolution (or on a real PS2), thin lines in text and icons can get
uneven if the game uses nearest filtering for 2D. If needed, the walker can switch TEX1 to
bilinear for 2D sprites.

### 3.6 Battle Mode (BATTLES.ELF, RenderWare 3.6)

A separate executable built on RenderWare 3.6 (strings `//RenderWare/RW36Active/rwsdk`) with
its own 2D library (`maglib/spr`, `maglib/layout`). It needs its own fixes and its own pnach
(CRC 0C7FC345; PCSX2 switches patch files when the game loads it).

- **3D**: RenderWare cameras keep the view window at camera+0x68 (x), +0x6C (y), and its
  reciprocal at +0x70/+0x74, read by every render pipeline. Found:
  - `RwCameraSetViewWindow` at 0x246310 (copies the RwV2d, computes 1/x and 1/y, updates the
    frustum via 0x2481D0).
  - The game's wrapper at 0x1884D0: `vw.x = 1/sx; vw.y = 1/sy; RwCameraSetViewWindow(cam, &vw)`.
    Hor+ = make vw.x 4/3 bigger: change its numerator 1.0 (`lui at, 0x3F80` at 0x1884EC) to 4/3.
    Exact 4/3 needs `lui at, 0x3FAA` + `ori at, at, 0xAAAB`; there is room by moving the two
    load-delay nops (0x1884EC-0x1884FC, 4 words). 1.328 (`lui at, 0x3FAA` alone) is 0.4% off.
  - The only other caller of `RwCameraSetViewWindow` is RenderWare's camera stream reader
    (0x243598). If some battle camera comes from a file and stays stretched, patch
    `RwCameraSetViewWindow` itself instead (a short detour that scales x before the reciprocal).
    Because the frustum is computed from the view window, culling widens too.
  Test 8 does exactly that: 0x1884EC-0x1884F8 load the exact float 1/factor (4/3 for 16:9) with
  lui + ori in place of the 1.0 and one of the nops.
- **2D**: 0x253B20 turned out to be RenderWare's DMA packet opener, used by the 3D pipelines too,
  so it's no place for the squeeze. Two GS dumps (the rules menu and a battle with the timer)
  show all the 2D as textured triangle fans at the end of the frame, after the 3D, with the
  normal XYOFFSET (0x6C00, 0x7200). They come from RenderWare's **Im2D**: the game's 2D library
  (`maglib/spr`, `maglib/layout`, e.g. the sprite function `FUN_001D4400`) and two debug text
  printers (`FUN_00192C38`, `FUN_00193308`) fill RwIm2DVertex arrays (0x40 bytes per vertex, x
  and y in screen pixels at +0 / +4, u v q at +0x10, colour floats at +0x20) and call
  `fpIm2DRenderPrimitive` through RenderWare's globals (0x565708; the line entry is 0x565700).
  The device sets these pointers at 0x26BC20: line 0x26BC78, triangle 0x26BCD0, primitive
  0x26BD30, indexed 0x26BDA0 (nothing in the game uses the last two). Each entry picks a VU1
  code block (0x4D4100 / 0x4D4110) and a per-primitive function (tables at 0x4BE0B0 /
  0x4BE0C8); VU1 does the float to GS conversion, so the vertices are the place to change.
- **2D, the fix** (`src/battle2d.s`, 0x2A5150 in unreferenced Sony file I/O functions:
  sceRemove, sceMkdir...; `tools/find_free_code.py` now handles BATTLES.ELF): the first two
  words of the primitive and line entries become `j` to the new code, which squeezes the
  vertices around x = 320 by the same factor as the main game, calls a copy of the two replaced
  words (which goes on into the game's own function) and then puts the x values back (the first
  64 exactly from a buffer at 0x2A5600, any further ones by the inverse), so a caller's vertex
  array ends up as it was. Left alone: primitives that reach both screen edges (fades and
  full-screen pictures keep covering everything) and anything drawn while the current camera's
  frame buffer (RwCamera +0x60, raster width at +0x0C) isn't 640 wide (render to texture). The
  current camera is RwGlobals +0 (0x5656D8).
- **2D raster blits** (test 11): Game Mode Select / Character Select draw some pieces (the
  titles, Back / Next, name plates) as whole pictures copied onto the screen with RenderWare's
  raster render functions, not Im2D. The device's RwRasterRender (0x261B30),
  RwRasterRenderScaled (0x2636E8) and RwRasterRenderFast (0x264D48), entries of the table at
  0x4BDDB4, each draw into a camera raster with one sprite per strip of up to 64 rows:
  `FUN_00260A88(2)` sets FRAME_1, ZBUF, TEST and XYOFFSET_1 = the target raster's offset (+0x1C /
  +0x1E, 1728 / 1824 for the screen), then `FUN_00260CE0(x0, y0, x1, y1, u0, v0, u1, v1, alpha)`
  writes PRIM sprite, UV, XYZ2, RGBAQ, UV, XYZ2 with x / y in GS pixels (position + offset).
  The target raster is at gp-0x4150 (0x4DB2A0; width at +0x0C). The fix: in FUN_00260CE0, the
  'sll a0, s3, 0x14' / 'sll a0, s7, 0x14' before each XYZ2 (0x260DB4, 0x260E0C) become
  `jal` to src/battle2d.s (+0x10 / +0x18): the following 'sll v0, s4/s8, 4' (x in 1/16
  pixels) runs in the delay slot, the new code does the replaced shift and squeezes v0 around
  (offset + 320) * 16 by the main game's integer factor (SQ_K), so the picture keeps its shape
  (UV unchanged). Same rules as the Im2D squeeze: only while the target raster is 640 wide, and
  a sprite from pixel <= 1 to >= 639 stays (full-screen pictures, fades). Tests:
  `tools/test_battle.py` runs the game's FUN_00260CE0 (its sq / lq / pcpyld adapted for the
  emulator) with the hooks.
- **Test 11 result**: no visible change: the stretched menu pieces aren't raster blits. The blit
  squeeze stays (it's right for any blit) but wasn't the cause.
- **Menus drawn with no current camera** (test 12): every camera the game makes draws into a
  640-wide raster (FUN_001878a4: camera 0 gets a 640x448 camera raster, the others full-size
  sub-rasters of it), and the Im2D entries don't look at the camera at all. The camera check of
  test 8 (current camera's raster 640 wide) left alone everything drawn while no camera is
  current: in the rules screen dump the item frames (Im2D fans like the name plates) stayed
  stretched while the plates moved; on Game Mode Select / Character Select the titles, Back /
  Next, frames and plates. maglib draws some layers after the camera's update. Now: with no
  current camera, the device's current raster decides (gp-0x4150 = 0x4DB2A0, set by the
  SetRasterContext function 0x266858, std function 11): 640 wide or none -> the screen.
  Only the primitive and line entries are called by the game (absolute loads of 0x565708 /
  0x565700 at 11 + 1 places); the triangle and indexed entries aren't.
- **Full-screen pictures** (test 12): the whole-width exemption now needs every vertex to have
  the same u and v (fades, flat fills). The menus' checkerboard is one textured full-width
  picture: it stayed stretched behind the squeezed menu and showed at the sides. Now it's
  squeezed (black sides on 2D-only menus). Raster blits are always pictures, so they lost the
  exemption too.
- **Cut at the 4:3 picture** (test 12, `clip4`): a squeezed trifan of 4 vertices in maglib's
  sprite order (TL TR BR BL, FUN_001D4400: x0 = x3, x1 = x2, u0 = u3, u1 = u2; also mirrored) is
  cut at x = 320 -/+ 320 * factor with u adjusted, or given zero width when entirely outside, so
  sprites drawn past the screen edges (scrolling backgrounds, text sliding in) don't show in the
  sides. u0 / u1 are kept at 0x2A5D10 and put back after the call. The saved x values moved to
  0x2A5C00 (the unreferenced run goes on to 0x2A6CA7; 0x2A5150-0x2A5D1F has the same bytes in
  the Japanese and the English BATTLES.ELF, CRC 6FD2F5AA).
- **Delivery**: `SLPM-62643_0C7FC345.pnach` with the same group names as the main file. PCSX2
  reports "ELF changed, active CRC ..." and loads the patch file for the new CRC when the game
  starts BATTLES.ELF; the enabled groups are matched by name. `tools/test_battle.py` runs the
  game's own Im2D entries and FUN_001884d0 in the emulator (14 cases per shape).

### 3.7 Output and delivery

- PCSX2: one pnach per program (`SLPM-62643_A72FEACC.pnach` for the game,
  `SLPM-62643_0C7FC345.pnach` for Battle Mode), with the same five groups in both, so the group
  ticked for the game also applies in Battle Mode: **Widescreen 16:9**, **Widescreen 16:10**,
  **Ultrawide 2560x1080**, **Ultrawide 3440x1440**, **Super ultrawide 32:9**. Each sets
  `gsaspectratio` to its shape as numbers (16:9, 16:10, 64:27, 43:18, 32:9): PCSX2 2.x rejects a
  name like `Stretch`. The 16:9 group is named exactly `Widescreen 16:9` because PCSX2's "Enable
  Widescreen Patches" setting turns on the group with that name (and a group on disk wins over a
  bundled one with the same name).
- Everything shape-dependent comes from one factor k, the width of the 4:3 picture on the screen
  (`tools/build_pnach.py`, `shape()`): k = (4/3) / (width/height), rounded to what one `lui` can
  load (so the 2D, the flat layers and the minimap all use exactly the same value, and k * 4096 is
  a whole number for the walker's integer multiply). The camera width is 640 / k, rounded the
  same way. 16:9: k = 0.75, camera 852, picture pixels 80-559. 3440x1440: k = 0.558594
  (exact 0.558140), camera 1144, picture pixels 141-498. The walker and the minimap hook take
  the values as `@NAME@` placeholders (`tools/asm.py`).
  The code can live in a pnach first (fast to test), then move into a disc patch.
- Real PS2: the patched disc plus a TV in 16:9 (full/stretch) mode.
- Works with the Japanese game and the English patch alike (same code and CRC).

## 4. Plan

1. **Prototype the 2D walker as a pnach** (main game): done. The hook at `FUN_0012E860`, the
   walker at 0x1167E0, the ortho fix and the camera fix; the 2D squeeze turns off / on with L1 +
   SELECT. The walker, the minimap hook and the capture code pass 92 emulator tests
   (`tools/test_walker.py`), for both screen shapes (`--shape 3440x1440` checks against the
   model). The capture tests run the game's own `FUN_00188E10` and `FUN_001755F0` and also show
   the bug coming back without `src/capture.s`.
2. **Offline check, optional**: a PCSX2 GS dump of a few screens lets the walker run on real
   frames in Python before writing MIPS, and shows any 2D that isn't in DIRECT chunks.
3. **Test round in PCSX2** (list below), then fix the cases found (fades, framebuffer copies,
   per-screen exceptions).
4. **Battle Mode**: started in test 8 (3D view window, 2D through Im2D), finished in tests 11-14
   (raster blits, sprites cut at the picture edge, flicker filter off).
5. **Package**: pnach for PCSX2 (v1.0); later an optional disc patch.

### Test list

- Boot logos, title screen (ENGLISH! logo), main menu, save/load, Character Select
- Park walking around: HUD, BOMPAD (every app, money with the coin), dialogue boxes, shops, auction
- Screen transitions and fades (into houses, zone changes, loading screen with the bomb)
- Attractions: bingo, slots, pachinko, double-up, quiz, baseball, the robot game
- Minigames (find the one with the flat VU1 layers 1/9)
- Bomberman Kart: 1P, 2P split-screen (HUD per half), Course Select, results
- Battle Mode: menus, stage, results
- Comic strips, credits screen, ending
- Edges: objects popping in or out at the left/right sides (culling)

## 5. Tools

Game files are read from paths given on the command line; no game data is kept in this folder.

- `src/walker2d.s`: the 2D walker (EE assembly, commented). `src/minimap.s`, `src/capture.s`:
  the Kart minimap and screen capture hooks.
- `tools/build_pnach.py <SLPM_626.43>`: assembles it, checks every patched word against the
  executable (Japanese or English, both pass) and writes `SLPM-62643_A72FEACC.pnach`.
- `tools/test_walker.py <SLPM_626.43>`: runs the game's own close function with the hook in an
  emulator (unicorn) on test packets and compares with a Python model of the same rules.
- `tools/test_battle.py <BATTLES.ELF>`: runs Battle Mode's Im2D entries and camera wrapper with
  the patch in the emulator.
- `tools/find_free_code.py <SLPM_626.43> <OVL>`: unreferenced code runs (space for new code).
- `tools/scan_widescreen.py`: reruns the searches above (2D `+0x8000` sites, chunk callers,
  camera users, overlay constants, RenderWare camera in BATTLES.ELF).
- `tools/mips.py`, `tools/asm.py`: capstone scanner helpers and a keystone wrapper that uses the
  PS2's register names.

Needs `pip install capstone keystone-engine unicorn`.

## 5b. Frame rate (60 fps: tried, not practical)

- The dumps show a new frame every vsync in Kart races and the BOMPAD, and every second vsync in
  the park (30 fps). Battle Mode battles look like 30 too (separate program, not looked at).
- Main loop at 0x14BABC: `FUN_0014B930(n)` waits n vsyncs (a vsync thread signals a semaphore;
  the counter is at 0x37790C, read with `FUN_00156EA0`), then the frame's updates, then
  `Gfx_KickFrame(vsync + 1 + n)`. n is the frame interval at gp-0x70A0 (0x338E50); the only code
  that writes it is the setter `FUN_0014B9B0`, called by each mode with 1 or 2 (0 in two places).
  Getter `FUN_0014B9C0`.
- Only a few places read the interval: the play-time counters add it every frame (0x12E740, so
  play time stays right), and two cutscene / animation set-ups pick a doubled speed or a flag when
  it is 2 (0x17F48C, 0x17F6C4). That suggests most game logic moves a fixed step per frame, which
  would run twice as fast at 60. Unknown until tried.
- The experiment (test 9, a separate group, now removed): the setter's body became `srl v0,a0,1;
  subu a0,a0,v0; jr ra; sw a0,-0x70A0(gp)`, so 2 became 1 and 0 / 1 stayed (0x14B9B0-0x14B9BC,
  using the two padding words after it).
- **Result** (2026-11-29): the park ran at 60 fps but twice as fast: movement, animations, text.
  Only the music kept its speed (the sound runs on its own clock). The game logic moves a fixed
  step per frame, so a real 60 fps patch would have to halve every speed and timer in the park
  separately. Not practical; dropped.
- More than 60 isn't possible: the game paces itself to the TV's 59.94 Hz vsync.

## 6. Test log

**Test 1** (2026-11-28, PCSX2, English patch):

| Screen | Result | Cause | Status |
|---|---|---|---|
| Hammer attraction | 3D wide, coin counter squeezed | - | looks right |
| Room in the house | whole picture squeezed into 80-560, light blue sides | ripple effect `FUN_001E2300` draws the frame buffer onto itself | fixed in test 2 (TEX0 rule) |
| Character Select | 2D boxes squeezed, 3D characters at the old 4:3 places | each character is drawn in its own small viewport, which didn't move | fixed in test 2 (viewports move) |
| Main menu | 2D squeezed, background circles at the sides with some black gaps | background wider than the screen | expected; option: clip to 4:3 |
| Attractions | 2D squeezed, extra pictures at the sides | the picture grid is wider than the screen | expected; option: clip to 4:3 |
| Kart race | HUD squeezed, minimap is a dark box | not known yet | needs a GS dump if test 2 still shows it |

**Test 2** (2026-11-28):

| Screen | Result | Cause | Status |
|---|---|---|---|
| Main menu | circles still at the sides, with black gaps | background wider than the screen | test 3 cuts textured 2D at 4:3 |
| Accessories (house) | bomb tiles spill into the sides, the room shows at the right edge | same | test 3: clean edge, the room fills both sides |

**Test 3** (2026-11-28):

| Screen | Result | Cause | Status |
|---|---|---|---|
| Character Select | fixed | - | - |
| Main menu | circles still at the sides | they aren't drawn as sprites or plain quads, so the cut missed them | test 4 cuts the overlay layers with the scissor |
| Kart minimap | dark box, sometimes a grey strip with the kart arrow | not known yet | compare with the squeeze off; GS dump |

**Test 4** (2026-11-28, with a GS dump of a Kart race taken with the squeeze off):

| Screen | Result | Cause | Status |
|---|---|---|---|
| Main menu | circles still at the sides | the circles are 2D sprites drawn in a 3D layer | test 5 cuts such a layer too |
| Kart minimap | dark box with the squeeze on, road strip with it off | road and markers are VU1 3D with Kart's own matrix; only the box moved | test 5 squeezes that matrix |

**Test 5** (2026-11-28):

| Screen | Result | Cause | Status |
|---|---|---|---|
| Main menu | fixed | - | - |
| Kart minimap | still a dark box | the minimap isn't drawn by those callbacks but by `FUN_00136C10`, with its own screen matrix | test 6 hooks `FUN_00136C10` |

**Test 6** (2026-11-28): the Kart minimap works. The HUD sits inside the 4:3 picture, as
designed; moving HUD items to the screen edges in races and the park is a possible later option
(per item, by which side it's on; menus stay centred). Test 7 adds a 3440x1440 ultrawide group.

**Test 7** (2026-11-28, 3440x1440, with a GS dump of the BOMPAD):

| Screen | Result | Cause | Status |
|---|---|---|---|
| Park, races | work; the software renderer makes the squeezed 2D blocky | the 2D is drawn at 0.56 of its width in a 640-wide buffer | use the hardware renderer at 3x or more |
| BOMPAD open | broken picture at the sides | the screen capture behind the BOMPAD was clipped by the 4:3 scissor left by the previous chunk | test 8 gives the capture a full-screen scissor |
| Minigames | fine | - | - |
| Park | the sky spins with the camera | the sky's own projection (`FUN_00132EB0`) wasn't widened | test 9 |

**Test 8** (2026-11-29, 3440x1440):

| Screen | Result | Cause | Status |
|---|---|---|---|
| BOMPAD | fine | - | - |
| Battle Mode: battle, timer, pause menu | fine | - | - |
| Battle Mode: Game Mode Select, Character Select | the bars and descriptions are squeezed; the title, Back / Next, portraits and name plates are still stretched | drawn some other way than Im2D (all Im2D calls are single shapes, and every game camera is the full 640x448 screen); likely RenderWare's raster blit (`RwRasterRender`, which ends in the sprite function 0x260CE0) | test 11 squeezes the raster blits (3.6) |

**Test 8** adds Battle Mode (3.6), from two GS dumps taken without it (rules menu, battle).

**Test 9** (2026-11-29, 3440x1440): the park sky and the Kart backgrounds now turn with the 3D
view. 60 fps was tried and dropped (5b). Remaining: the HUD sits in the centre 4:3 area, far from
the edges on an ultrawide screen; test 10 adds HUD anchoring (3.2b).

**Test 10** (2026-11-29, 3440x1440): HUD anchoring also pulled the main menu apart (labels,
title, Back / Next and the preview at the screen edges, background in the 4:3 area). Dropped;
back to test 9.

**Test 11** (2026-11-29, 16:9): Battle Mode raster blits squeezed. No visible change: Game Mode
Select / Character Select titles, Back / Next, frames and plates still stretched, the
checkerboard still showing at the sides; on the rules screen the item frames stayed stretched
while the text moved. PCSX2's log showed the Battle Mode patch active, and rejected the ultrawide
group's `gsaspectratio=Stretch` (PCSX2 2.x wants a ratio).

**Test 12** (2026-11-29, 16:9, GS dumps of Game Mode Select and Character Select): most menu
pieces vanished: the title, Back / Next, frames, portraits (2D pictures) and the checkerboard tiles
were all drawn with zero width (355 of 363 quads on Character Select). Cause: the float
compares. The EE's FPU only has C.F / C.EQ / C.LT / C.LE with function codes 0x30 / 0x32 / 0x34
/ 0x36 (the game's own code: 517 x 0x34, 236 x 0x36, 132 x 0x32); keystone assembles `c.lt.s` /
`c.le.s` as 0x3C / 0x3E, which the EE doesn't decode, so the branch after them follows whatever
condition was left. Unicorn (MIPS IV) runs 0x3C / 0x3E correctly, so the tests passed. The same
compares were in the Im2D squeeze since test 8 (the min / max and whole-width check), which
explains test 8-11's mix of squeezed and stretched menu pieces better than the camera theory;
test 12's no-camera fallback stays (it's right either way). Fix: `c.olt.s` / `c.ole.s`
(0x34 / 0x36), and `tools/asm.py` refuses any other FPU compare or a double-precision
instruction. Checked against real data: the 28 menu quads of the unpatched rules-screen dump
all come out squeezed to 3/4 width inside the picture (2 cut at the edge); the 20 checkerboard
columns of Game Mode Select (x -409..871): 9 whole, 2 cut at the edge, 9 off-screen hidden.

**Test 13** (2026-11-29, 16:9): test 12 with the EE compare encodings. Battle Mode menus fixed:
Game Mode Select, Character Select and the rules screen in shape, no background at the sides.
Battle Mode still looks rough in PCSX2 (as unpatched): soft, doubled horizontal edges and streaks.

**Test 14** (2026-11-29): Battle Mode's TV flicker filter off. PMODE 0x8067 = both read circuits,
blended 50/50 (ALP 0x80); libgraph's sceGsPutDispEnv (0x27CEF8, the path at 0x27CF5C) writes PMODE,
SMODE2, DISPFB2 (DBY 1) and DISPLAY2 (DH 447); RenderWare's flip (0x252914) writes DISPFB1 (DBY 0)
and DISPLAY1 (DH 448), so every output line is the average of two frame lines. Four GS dumps
(fields 0 and 1, both buffers) show the same offsets, so circuit 1 alone is the exact frame.
The rewrite of 0x27CF5C-0x27CFA3 stores through one base register and, when both circuits are
on, writes PMODE with EN2 off and ALP 0xFF (0x8067 -> 0xFF65); any other PMODE is unchanged.
The main game uses one circuit (PMODE 0x66) and its own deflicker pass, so it isn't affected.
Note for mutation tests of tools/build_pnach.py: run with PYTHONDONTWRITEBYTECODE=1, or a same-size
edit restored within a second can leave a stale .pyc in use.

**v1.0** (2026-11-29): test 14 with final group names (no "(test build)"; the 16:9 group is
exactly "Widescreen 16:9") and v1.0 in the descriptions. The patch lines are identical to test 14
(diffed). All emulator tests pass for 16:9, 3440x1440 and 32:9. Not checked in game yet: Kart 2P,
the ending and credits, Battle Mode's results screen.
