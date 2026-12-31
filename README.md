# BIO-REMNANT

A survival-horror stealth roguelike built with [python-tcod](https://github.com/libtcod/python-tcod).

You're the last living crew member of the deep-salvage ship **DSV CALDERA VANE**. The thing they
brought back from Kessra IV is loose in the ducts. You can't kill it. Hack your way through a
locked-down ship, arm the reactor's self-destruct, and reach the shuttle before it goes up.

![Waking in Cryogenics, splicing the lockdown door and heading out onto Deck B with the flashlight and tracker up](docs/screenshots/explore.gif)

**Windows:** download `bio-remnant.exe` from the [latest release](../../releases/latest) and run it.

**Linux (x64):** download `bio-remnant-linux-x64.tar.gz` from the [latest release](../../releases/latest), then:

```
tar -xzf bio-remnant-linux-x64.tar.gz
./bio-remnant
```

It's built on Ubuntu 24.04, so older distributions may not run it.

**Mac (untested):** from the [latest release](../../releases/latest), download `bio-remnant-mac-apple-silicon.zip` (M1 or newer) or `bio-remnant-mac-intel.zip`, unzip it and open `bio-remnant.app`. The app isn't notarized, so if macOS blocks it, go to **System Settings > Privacy & Security > Open Anyway**. If you try it, please [say how it went](../../issues).

## Controller

Controllers work in the Windows, Linux and Mac builds through SDL's gamepad support. Plug one in or pair it at any time. So far it has only been tested on **Windows with an Xbox Series X controller**, so [reports](../../issues) from other pads and systems are welcome.

| Button (Xbox names) | In game |
|---|---|
| D-pad / left stick | Move, including diagonals |
| A / B / X / Y | Interact / wait one second / crouch / flashlight |
| LB / RB | Motion tracker / hold breath |
| LT | Radial menu |
| RT (hold) | Run |
| L3 / R3 | Close door / skip 10 seconds |
| Back / Start | Map / pause menu |

- **Radial menu:** holds everything without its own button, plus your quick items. No ship time passes while it's open.
- **Remapping:** Options > Controller > Controller buttons. Options also shows the name of the connected pad.
- **Hints:** on-screen key hints switch to button names once you use the pad, and back when you type or click.
- **Mouse still needed** for the examine / context menu and for typing a ship seed.

## In motion

| | |
|---|---|
| ![A custodian follows you down a corridor, reciting its script](docs/screenshots/chase.gif) | ![Across the docking pad into NARROW MERCY, then the launch](docs/screenshots/escape.gif) |
| A custodian follows you down a corridor: *"You have been reported deceased. Would you like to dispute this report?"* | The escape: across the docking pad with the reactor counting down, into NARROW MERCY, and away |

## Screenshots

| | |
|---|---|
| ![Title screen: a derelict ship, about to pull away from the gas giant](docs/screenshots/title.png) | ![Deck map](docs/screenshots/map.png) |
| Title: a derelict ship pulls away and shrinks into the dark | Deck map: explored rooms, locks, lifts and terminals |
| ![Signal Lattice door hack](docs/screenshots/hack-lattice.png) | ![Observation terminal](docs/screenshots/terminal.png) |
| Splicer **Signal Lattice**: pick the glyphs in order before the window closes | Crew terminals: logs, codes and systems (ship time keeps running) |
| ![Main breaker conduit puzzle](docs/screenshots/conduit.png) | ![The same corridor in the IBM VGA 9x16 ROM font](docs/screenshots/game-vga9x16.png) |
| Conduit routing: rotate pipes to bring the breaker back | Options > Font: the same corridor in the IBM VGA 9x16 ROM font |
| ![Out of quarantine on Deck B: flashlight on, the motion tracker picking up movement](docs/screenshots/game.png) | |
| Out on Deck B: flashlight on, the motion tracker picking up movement | |

## Run

```
pip install -r requirements.txt
python main.py
```

Tests (headless, ~45 s): `python -m unittest discover -s tests`

Your save, map texture packs and extra fonts live in `saves/`, `textures/` and `fonts/` next to the game (if that folder isn't writable, they go in the settings folder instead). A save from an older version is copied over automatically. Settings and `crash.log` live in `%APPDATA%\BIO-REMNANT` on Windows and `~/.bio-remnant` on Mac and Linux.

The screenshots and GIFs are rendered headless from the real game screens (no window, no sound):
`python tools/screenshots.py`, `tools/explore_gif.py`, `tools/chase_gif.py` and
`tools/escape_gif.py`. Each takes an optional seed and output path.

## Features

- **Procedural ship on a fixed frame**: three decks (Command, Research, Engineering) laid out like
  a deep-space towing vehicle's deck plans. They share a stepped nose, refinery tankage, the
  landing claw chamber and the hyperdrive space aft. Each deck has its own octagonal junction hubs,
  45-degree corridors and landmark rooms: the bridge, medlab, hypersleep, air scrubbers, cargo
  bays and the reactor with its coolant tanks. Around that frame, every run grows different side
  rooms in BSP leaves, all uniquely shaped: octagons, pods, L, T, U and cross shapes, and
  pillared halls. Vents and ducts, windows, lights and furniture depend on the room type. Keys
  are always placed where you can reach them without the lock they open.
- **Hidden rooms**: every deck has sealed compartments with no door. Only a vent grate leads
  in, and they're missing from the deck schematic. Stowaways' stashes are inside, and so is a
  science blister on Engineering that someone wanted kept quiet.
- **Crew Dorms**: a wing of cramped cabins on the Command deck, each with its owner's name on it.
- **The Remnant**: roams, investigates sounds, hunts on sight, searches lockers, crawls through
  the ducts (a two-layer pathfinding graph), and follows you between decks. A "director" keeps
  it from ever staying away too long. Burn it and it hides in the vents for a few minutes,
  slinking off to another vent if you come near.
- **Stealth**: light-based visibility (lamps, flares, your flashlight), stance, cover, desks to
  crawl under, lockers with breath-holding, and noise that travels by path through the deck
  (closed doors muffle it). There are HUD meters for noise and how visible you are, plus noise
  ripples drawn on the map.
- **Shut doors buy time**: close a door on the Remnant and it has to batter its way through,
  longer on easier difficulties. Once it gets through, that door is wrecked and never closes again.
- **Motion tracker**: a sweeping radar with pings, including hollow pings for things in the
  vents. It chirps when something is close, and the Remnant can hear the chirp.
- **Hacking & puzzles**: Signal Lattice door hacks, Mastermind terminal ciphers, keypads, a
  pipe-rotation breaker conduit, and power-junction rewiring (lights vs. door locks vs. vent
  seals vs. lifts). Ship time keeps running while you work.
- **Skip ahead** (Z): let 10 seconds pass at once. It stops if anything happens.
- **Terminals** with crew logs and commands. A datapad keeps every log you read and notes any
  codes in them.
- **The dead tell the story**: crew bodies carry personal datapads written for their role (lab
  scientists, security, the medic, engineers), and each entry turns up once per ship.
- **Custodian drones** that patrol, attack, and recite unsettling scripts while they chase you.
- **A derelict ship**: everything you examine or walk into, and every room you enter for the first
  time, describes how far gone the ship is.
- **Wake in cryo or on a gurney**: each run you start either in a Cryogenics pod or strapped to a
  gurney in Quarantine Observation.
- **Vending machines** for a quick bite of health, if you can stand the noise.
- **NARROW MERCY** sits docked on the pad in the aft shuttle bay, nose to the bay doors.
- **Save stations only** (☼). A self-destruct countdown with klaxon lighting, and two endings.
  The klaxon's flashing can be turned off in Options (Self-destruct flashing).
- **Controller support** with a radial menu and button remapping (see above).
- **Map zoom** from 1x to 4x: mouse wheel over the map or `+` / `-`; `0` or `[ RESET ]` goes back.
- **Map texture packs** (Options > Display > Map textures): draw the map with your own images
  instead of font glyphs. A pack is a folder in `textures/` with one `.png` per thing
  (`wall.png`, `door_closed.png`, `remnant.png`...; `python tools/texture_pack.py --list` names
  them all). Any size works, as long as the pack's images match, and they're never stretched
  to the font's shape. **Texture colors** (same menu) decides who picks the colors:
  - *Game tint*: draw your images white or gray and the game colors them.
  - *Own + lighting*: your images keep their own colors, darkened by the ship's lighting.
  - *Own, unlit*: your own colors at full brightness wherever you can see.

  Remembered areas are dimmed in every mode. Five sample packs are included: *derelict*
  (16x32) and *station32* (32x32) in grays for Game tint, and *derelict-color* and
  *station32-color*, the same drawings painted in their own colors for the Own modes. They're
  drawn by `python tools/texture_pack.py` and `python tools/texture_pack32.py`. The fifth,
  *station32-detail* (32x32), is mostly hand-painted grimy, worn metal for the Own modes. Scaling is crisp nearest-neighbor by default; Options > Display > Smooth
  scaling turns on bilinear filtering.
- **Full mouse support**: click to walk (with path preview), click to interact, a right-click
  context menu, hover tooltips, clickable HUD slots, menus that follow hover, and wheel
  scrolling in the log and every list.
- **CRT shader** (Options, modeled on CRT-Royale):
  - 2 px scanlines and a 2 px aperture-grille phosphor mask
  - bloom and halation
  - barrel curvature, with the center at 100% scale

  It's built from SDL render passes and a curved mesh, and mouse clicks are mapped back through the curve.

## Where tcod is used (grep for `tcod:`)

| Feature | Where |
|---|---|
| `tcod.context.new`, `present(keep_aspect, integer_scaling)`, `convert_event` | `main.py`, `game/display.py` |
| `tcod.render.SDLConsoleRender` / `SDLTilesetAtlas`, `Context.sdl_renderer`: render targets, `Renderer.geometry` meshes, blend modes (CRT shader, title-ship sprite) | `game/present.py` |
| `tcod.tileset.load_truetype_font` / `load_bdf` / `load_tilesheet`, per-glyph `get_tile`/`set_tile`, `procedural_block_elements`, `Context.change_tileset` (live font switching) | `game/fonts.py`, `game/ui/title.py` |
| `Console(order="F")`, `console.rgb` numpy drawing, `draw_frame(decoration=)`, `blit` (screen shake) | `game/render.py`, `game/ui/base.py`, `main.py` |
| `tcod.bsp.BSP.split_recursive` + `tcod.random.Random`: leaves for the shaped side rooms | `game/shipgen.py` |
| `tcod.map.compute_fov` (symmetric shadowcast): player sight, lamp light, flares, flamer cone | `game/engine.py`, `game/world.py` |
| `tcod.path.CustomGraph` 3D (deck + ducts) + `Pathfinder` | `game/world.py` (`alien_graph`) |
| `tcod.path.path2d`: auto-walk, drones | `game/world.py`, `game/ui/game.py` |
| `tcod.path.dijkstra2d` + `maxarray`: sound propagation, generator checks | `game/world.py`, `game/shipgen.py` |
| `tcod.los.bresenham`: line of sight, throwing | `game/ai.py`, `game/engine.py` |
| `tcod.noise.Noise`: light flicker, title windows, explosion | `game/world.py`, `game/ui/*.py` |
| `tcod.event`: keys, mouse motion/buttons/wheel, `event.wait(timeout)` real-time loop | `main.py`, `game/ui/*.py` |
| `tcod.sdl.joystick`, controller button / axis / device events | `game/gamepad.py`, `game/ui/padscreens.py` |

## Sound

The music and the electronic sounds are synthesized from scratch. The physical effects (doors, fire,
footsteps, switches) are edited together from public domain (CC0) clips, listed in
`tools/sfx_src/SOURCES.txt`. It all plays through tcod's SDL audio (`game/audio.py`). Volumes are in Options.

- **Music follows the situation**, crossfading between seamless 90 s loops:
  - **Menus:** quiet strings, with every 5 minutes a minute of the reactor cue.
  - **Exploring:** a breathing drone, the hull groaning, metal ticking.
  - **Hunted** by the Remnant: a heartbeat, scraping in the walls.
  - **Reactor armed:** a pulsing countdown.
- **Sound effects** for menus, terminals, hacks, keypads, doors, lockers, vents, the tracker, every item,
  and the custodians' robot voices. Effects out on the deck are panned and fade with distance.

The sounds are rendered into `audio/` by `python tools/build_audio.py` (needs `scipy` and `ffmpeg`; the game
doesn't).
To audition them: `python tools/ambient.py play title` or `python tools/sfx.py play`
(the synthesized versions).

## Fonts

Options > Font (Enter opens the list; moving the cursor previews each font on the whole screen):

- **Classic Console** (bundled TrueType) at cell heights 12-40.
- **BIOS / ROM fonts**, pixel-exact: IBM VGA 8x16 / 9x16 / 8x14 / 9x14 / 9x8, EGA, MDA, CGA,
  BIOS, ATI, Amstrad, Epson MGA, Tandy, Toshiba. Zoom 1x-4x. 8x8 fonts are line-doubled.
- **Dot matrix printer** faces (FX-80 draft, NLQ).
- **Windows**: Fixedsys, Terminal, and monospace TrueType fonts like Consolas and Lucida Console.
- **Your own**: drop `.ttf` / `.otf` / `.fon` / `.fnt` / `.bdf` / 16x16 CP437 `.png` tile sheets into
  `fonts/` next to the game or `%APPDATA%\BIO-REMNANT\fonts`.

Glyphs a font lacks are borrowed from Classic Console, and block elements are always drawn
procedurally so bars and the title planet stay seamless.

## Credits

Font: Classic Console Neue (`fonts/clacon2.ttf`) © DeeJayy, MIT license. See
`fonts/LICENSE-clacon2.txt`.
BIOS / ROM fonts (`fonts/oldschool`): The Ultimate Oldschool PC Font Pack by VileR,
https://int10h.org/oldschool-pc-fonts/, CC BY-SA 4.0. See `fonts/oldschool/LICENSE.TXT`.
