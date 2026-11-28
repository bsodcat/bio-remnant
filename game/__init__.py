"""BIO-REMNANT: a stealth / survival / hacking roguelike built on python-tcod.

Package map (grep for "tcod:" to find every place a tcod feature is used):

    main.py            window, context, the real-time main loop and the state stack
    game/config.py     settings + save folders (%APPDATA%/BIO-REMNANT)
    game/display.py    font loading (TrueType -> pixel tileset), context creation
    game/colors.py     palette
    game/tiles.py      tile ids and their graphics/flags as numpy lookup tables
    game/layout.py     deck blueprints: hull outline, hubs, corridors, landmarks; room shapes
    game/shipgen.py    builds decks on the blueprints: shaped BSP side rooms, hidden rooms, doors, vents
    game/world.py      Deck / Door / Light / Ship data, pathing graphs, lighting
    game/entities.py   player, the Remnant, custodian drones, items, containers
    game/items.py      item catalogue and what they do
    game/ai.py         the Remnant's brain, the "director", drone patrols
    game/engine.py     time, actions, noise, stealth, objectives, the message log
    game/lore.py       crew names, logs, terminal contents
    game/render.py     drawing the map, HUD, radar, log
    game/save.py       save stations (pickle + zlib)
    game/ui/*          every screen: title, menus, terminals, hacking and puzzles
"""

NAME = "BIO-REMNANT"
__version__ = "0.5.4"
