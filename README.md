# Bomberman Land 3 Widescreen Patch (16:9 up to Ultrawide)

A widescreen patch for **Bomberman Land 3** (PS2, NTSC-J, SLPM-62643) for PCSX2. Made for 16:9
TVs and monitors, and also works on 16:10, 21:9 ultrawide and 32:9 screens.

![Shiro's room on an ultrawide screen: the room fills the extra width and Shiro keeps his shape](screenshots/room-ultrawide.jpg)
*Ultrawide 3440x1440: Shiro's Room*

## Screen shapes

Each patch file has one group per screen shape. Turn on the one that matches your screen; it
also sets the picture to that shape, as long as PCSX2's **Aspect Ratio** is on **Auto 4:3/3:2**
(see [Install](#install-pcsx2-2x)). Play full screen.

| Group | Screens |
|---|---|
| Widescreen 16:9 | 1920x1080, 2560x1440, 3840x2160 and other 16:9 TVs and monitors |
| Widescreen 16:10 | 1920x1200, 2560x1600 and other 16:10 monitors and laptops |
| Ultrawide 2560x1080 | 21:9 monitors at 2560x1080 |
| Ultrawide 3440x1440 | 21:9 monitors at 3440x1440 |
| Super ultrawide 32:9 | 5120x1440 and 3840x1080 monitors (experimental) |

> [!IMPORTANT]
> Set **Aspect Ratio** to **Auto 4:3/3:2** in the game's own **Properties** → **Graphics** →
> **Display**, then restart the game. Any other setting can squeeze the picture: see
> [Install](#install-pcsx2-2x), step 3.

- The 3D world shows more at the sides instead of being stretched (Hor+).
- The 2D (menus, HUD, BOMPAD, text windows, title screen, comics) keeps its original shape and
  sits in the centre 4:3 area instead of being stretched.
- Covers the whole game, including Bomberman Kart and Battle Mode (a separate program on the disc,
  with its own patch file).

Works with the original Japanese release and with the
[English patch](https://github.com/GuiAugusti/bomberman-land-3-english) (same game code).

Version **1.1**. Feedback is welcome: see [Reporting a problem](#reporting-a-problem).

1.1 fixes a hang at the Grand Opening ceremony, and in other big crowds. The game freezes with a white
or still picture while the music keeps playing. The cause is a bug in the game's own list of characters
to draw: the wider view sees enough characters to fill it, which 4:3 never does. 1.0 hangs there on
every screen shape.


PCSX2's **Enable Widescreen Patches** might turn on the Widescreen 16:9 group by itself. To
use another group, turn that setting off and tick the group instead: only one group should be on.

## Screenshots

![Classroom minigame in 16:9, with the English patch: the score keeps its shape and the classroom fills the screen](screenshots/classroom-16x9.jpg)
*Widescreen 16:9: attractions*

![Let's Flight minigame on an ultrawide screen: the score and the Push!! prompt keep their shape while the course fills the extra width](screenshots/flight-ultrawide.jpg)
*Ultrawide 3440x1440: Attractions*

![Bomberman Kart on an ultrawide screen: the race HUD keeps its shape and the track fills the extra width](screenshots/kart-ultrawide.jpg)
*Ultrawide 3440x1440: Bomberman Kart*

![The park at night on an ultrawide screen, lit by strings of lights along the river](screenshots/park-night-ultrawide.jpg)
*Ultrawide 3440x1440: white zone at night*

## Install (PCSX2 2.x)

1. Copy both patch files into PCSX2's `patches` folder (replace any older copies):
   - `SLPM-62643_A72FEACC.pnach`: the main game
   - `SLPM-62643_0C7FC345.pnach`: Battle Mode. PCSX2 loads it by itself when the game starts
     Battle Mode; its groups have the same names, so the group you tick covers both.
2. Right-click the game → **Properties** → **Patches**, and tick **one** group for your screen
   (for 16:9, turning on Enable Widescreen Patches does the same).
3. Check that **Aspect Ratio** is on **Auto 4:3/3:2**, PCSX2's default, in **Settings** →
   **Graphics** → **Display** and also in the game's own **Properties** → **Graphics** →
   **Display** (the game's setting wins over the global one). Restart the game after changing
   it. PCSX2 only lets the patch set the shape when the game starts in Auto mode:
   - **4:3** or **10:7** squeezes the wide picture, and the game looks broken.
   - **16:9** works with the Widescreen 16:9 group only.
   - **Stretch** works when your screen has the same shape as the group you ticked.

   The **F6** hotkey cycles through these settings. If the picture suddenly looks squeezed, press
   F6 until it's back on Auto 4:3/3:2.
4. Start the game.

**Compare in game:** hold **L1** and press **SELECT** to turn the 2D fix off and on (the 3D stays
wide either way). With it off you see the stretched 2D of the original.

For sharp 2D, use the hardware renderer at 3x internal resolution or more: the 2D is drawn
narrower than the game intended, so at native resolution (or with the software renderer) small
text and icons can look uneven.

## What to expect

- 2D keeps its shape and sits in the centre 4:3 area. In the park, attractions and races the 3D
  fills the sides; screens that are only 2D (title, menus, comics) get black sides, as a 4:3
  picture should.
- HUD items stay inside the 4:3 area with the rest of the 2D (they don't move out to the screen
  edges).
- Full-screen fades and flashes still cover the whole screen.
- The Kart minimap, the BOMPAD background and the sky all follow the wider view.
- Battle Mode: the arena shows more at the sides; its HUD and menus keep their shape. The patch
  also turns off Battle Mode's TV flicker filter (it blended every frame with a copy one line
  lower), so its picture is sharper than the original's in PCSX2.

## Known issues

- **32:9 is experimental.** The 2D fills only the middle 37.5% of the screen, and the far sides
  of the 3D view may show objects popping in or missing scenery, because the game never drew
  that far to the sides. The same can happen in a few places on 21:9.
- Some minigames show where their world ends in the extra width, even at 16:9: the highway
  driving minigame has black triangles in its top corners, where the game never drew anything.
- Battle Mode has no L1 + SELECT switch.

## Reporting a problem

Open an issue with:

- the group you use and the screen (park, a menu, a minigame, Battle Mode...)
- a screenshot with the 2D fix on and one with it off (L1 + SELECT)
- if possible, a GS dump of that screen: **Tools → Save Single Frame GS Dump** (Shift+F8). It
  lands in PCSX2's `snaps` folder and shows exactly what the game draws.

## How it works

The game draws its 2D by writing screen positions directly, so a camera change alone only widens
the 3D. The patch adds small pieces of code to the game (in unused space of the executable)
that move every 2D coordinate towards the centre as the game hands its drawing to the graphics
chip, and leaves alone what must stay full-screen (fades, screen copies, render-to-texture). Battle
Mode is built on RenderWare and gets its own hooks in RenderWare's 2D drawing. Every address the
patch changes is listed at the top of [`tools/build_pnach.py`](tools/build_pnach.py), and the
assembly in `src/` explains each step.

## Building from source

The patch files are generated from the assembly in `src/`. You need Python 3 and your own copy of
the game's executables (`SLPM_626.43` and `BATTLES.ELF`, extracted from your disc).

```
pip install capstone keystone-engine unicorn
python tools/test_walker.py  <path to SLPM_626.43> [--shape 3440x1440]
python tools/test_battle.py  <path to BATTLES.ELF> [--shape 3440x1440]
python tools/build_pnach.py  <path to SLPM_626.43> <path to BATTLES.ELF>
```

The tests run the game's own code with the patch in an emulator and check the results. The build
checks every patched word against the executables (Japanese or English patch) and writes both
patch files. Another screen shape is one line in `SHAPES` in `tools/build_pnach.py`.

| Path | What |
|---|---|
| `SLPM-62643_A72FEACC.pnach` | patch file for the main game |
| `SLPM-62643_0C7FC345.pnach` | patch file for Battle Mode (BATTLES.ELF) |
| `screenshots/` | the pictures in this README |
| `src/walker2d.s` | the main game's 2D fix (EE assembly) |
| `src/minimap.s` | the Kart minimap |
| `src/capture.s` | screen captures (BOMPAD background, thumbnails) |
| `src/battle2d.s` | Battle Mode's 2D fix (RenderWare Im2D and raster blits) |
| `tools/build_pnach.py` | builds both patch files |
| `tools/asm.py`, `tools/mips.py` | assembler and executable reader used by the build |
| `tools/test_walker.py`, `tools/test_battle.py` | emulator tests (with `tools/gsdump.py`) |

## Legal

This repository contains no game data. The patch files contain only the patch's own code and the
addresses it changes; the tools read your own copy of the game from the paths you give them.
Bomberman Land 3 is © Hudson Soft / Konami. This project is not affiliated with or endorsed by
them.

Code and documentation: [MIT License](LICENSE). Made by GuiAugusti.
