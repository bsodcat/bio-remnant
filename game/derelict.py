"""How far gone the CALDERA VANE is: flavour text for everything you can look at.

Shown when you Examine something (right-click > Examine), when you walk into a piece of
furniture or machinery, and the first time you step into each room. The same object always
reads the same way; different objects of the same kind get different lines.

Add or rewrite lines freely - each entry is a list, and any length works. Keys are the names
the game uses (tile names from tiles.py, room kinds from shipgen.KINDS / plan_a/b/c).
A tile's gameplay hint (tiles.py `desc`, e.g. "Big enough to hide in.") is shown after this.
"""
from __future__ import annotations

# ---------------------------------------------------------------------- tiles (by tile name)

TILES: dict[str, list[str]] = {
    "deck plating": [
        "Scuffed plating. Boot prints in the dust, all heading the same way.",
        "A floor panel sits loose in its frame and rocks underfoot.",
        "The non-slip coating has worn through to bare, pitted metal.",
        "Something sticky has dried here in a long, smeared arc.",
        "Grit, a torn glove, a ration wrapper. Nobody has swept in weeks.",
    ],
    "corridor grating": [
        "Grating over a dark sub-floor. Cold air breathes up through it.",
        "The grating is bent downward, as if something heavy dropped onto it.",
        "Loose cable ties and a single shoe are caught in the mesh.",
        "Condensation beads on the grating and drips into the dark below.",
    ],
    "bulkhead": [
        "A bulkhead streaked with rust where the coolant lines sweat.",
        "Someone has scratched tally marks into the paint. They stop at nineteen.",
        "A safety poster, half peeled away: REPORT ALL SPILLS. SMILE, YOU'RE H-O.",
        "Deep parallel gouges run across the panel, too wide for any tool.",
        "The wall is warm to the touch, and very faintly vibrating.",
        "A deck map behind scratched plastic. Someone has circled the shuttle bay in marker.",
    ],
    "outer hull": [
        "The outer hull. Frost has crept in along the seams.",
        "You can feel the cold of space radiating off it.",
        "A hull rib, bolted and re-bolted. The patch welds are new and hurried.",
    ],
    "space": [
        "Nothing out there. Nothing coming.",
    ],
    "door": [
        "The door's status strip flickers between two error codes.",
        "Handprints, smeared and overlapping, around the door seal.",
        "The door motor whines and clicks as you get close, as if trying to wake.",
        "A strip of tape across the door reads DO NOT OPEN in someone's shaking hand.",
        "Dents bulge outward from the far side of the door.",
    ],
    "open door": [
        "The door has jammed half open. The motor gave up long ago.",
        "The seal is torn and hangs from the frame in a rubber tongue.",
        "Scorch marks around the frame. Someone tried to weld it shut and ran out of time.",
    ],
    "viewport": [
        "Your own reflection floats over the stars, pale and thin.",
        "Hairline cracks spider out from one corner of the glass.",
        "Kessra IV hangs out there, the colour of a bruise.",
        "Someone has written GO HOME in the condensation, backwards, from the outside of the "
        "inner pane.",
    ],
    "vent grate": [
        "The grate's screws are missing. It sits in place by habit alone.",
        "A smell drifts out of the vent: copper and wet meat.",
        "The grate's slats are bent outward, from the inside.",
        "Warm air. Then nothing. Then warm air again, like breathing.",
    ],
    "terminal": [
        "A terminal, its screen burned in with a frozen alert.",
        "Cracked screen, still glowing. Someone's coffee ring dried on the keyboard.",
        "The terminal has been logged in for days. The cursor blinks, patient.",
        "Sticky notes cover the bezel: passwords, a child's drawing, a phone number.",
    ],
    "locker": [
        "A dented locker. The name tag has been torn off.",
        "The locker door is scratched around the latch, as if someone fumbled it in the dark.",
        "A crew locker. It smells of sweat, deodorant and fear.",
        "Photos are taped inside the vent slits. Faces, a beach, a dog.",
    ],
    "desk": [
        "Papers spill off the desk onto the floor, stamped with boot prints.",
        "A chair is overturned behind the desk. A mug lies shattered beside it.",
        "The desk drawers are all pulled open and empty.",
        "Someone has carved a word into the desktop: QUIET.",
    ],
    "cargo crate": [
        "Cargo containers stamped HALVORSEN-OKAFOR. One has been pried open and emptied.",
        "The crates are strapped down, though the straps are frayed and one has snapped.",
        "A crate sealed with biohazard tape. The tape has been cut, then retaped.",
        "Something has been nesting between the crates: torn insulation, shredded uniforms.",
    ],
    "lift": [
        "The lift car groans on its cables. Its floor is gritty with dried blood.",
        "The lift's mirror is cracked. Someone has written FLOOR C in lipstick.",
        "The lift has a call button that's been pressed so hard the casing split.",
    ],
    "emergency comm station": [
        "An emergency station. The distress light pulses, steady, unanswered.",
        "The comm station's handset hangs from its cord, swinging slightly.",
        "A sticker on the comm station: IN CASE OF EMERGENCY, REMAIN CALM.",
    ],
    "power junction": [
        "A power junction, panel scorched black around the busbars.",
        "The junction hums unevenly. Breakers have been taped down in the ON position.",
        "Someone has labelled each breaker in marker. Half the labels are crossed out.",
    ],
    "breaker conduit": [
        "The conduit box is torn open. The cables inside are shredded, not cut.",
        "Melted insulation drips from the conduit in black, glossy strings.",
    ],
    "bunk": [
        "An unmade bunk. The sheets are knotted, as if someone thrashed in their sleep.",
        "A bunk with the mattress slashed open. Someone was looking for something.",
        "A bunk, neatly made. A folded letter sits on the pillow, never read.",
        "The bunk curtain has been pulled down and wound into a rope.",
    ],
    "table": [
        "A table set for a meal nobody finished. The food has grown fur.",
        "Cards spread across the table mid-game. Someone was winning.",
        "The table is pushed against the door, then pulled away again.",
    ],
    "hydroponic rack": [
        "A hydroponic rack gone wild. Roots coil out of the trays and down the walls.",
        "The plants have died in their trays, brown and brittle. The pumps still drip.",
        "Among the lettuces, something pale has taken root. It turns slightly toward you.",
    ],
    "blood-slick plating": [
        "Blood, tacky and dark. The drag marks lead toward the nearest vent.",
        "A wide smear, and a single handprint at the end of it, reaching.",
    ],
    "resin": [
        "The resin pulses faintly. You decide you didn't see that.",
        "Things are embedded in the resin: a wristwatch, a tooth, an ID badge.",
        "The resin has grown over the floor like wax over a candle.",
    ],
    "reactor core": [
        "The core's blue glow throws your shadow long against the walls.",
        "Warning placards around the core have blistered in the heat.",
    ],
    "reactor control": [
        "Reactor control. Every warning light is lit, as if the console has given up on "
        "choosing.",
        "A laminated card on the console: THINK BEFORE YOU OVERRIDE. Someone has added: OR DON'T.",
    ],
    "coolant interlock": [
        "Frost has built up around the interlock valve. The wheel is stiff with rime.",
        "A tag hangs from the interlock: LOCKED OUT - DO NOT OPERATE. The signature is a smear.",
    ],
    "shuttle airlock": [
        "The shuttle's airlock window is fogged from the inside. The cabin lights are on.",
        "NARROW MERCY, stencilled in chipped paint. Someone has scratched out MERCY.",
    ],
    "launch clamp panel": [
        "The clamp panel's casing is pried loose. Someone was here before you.",
    ],
    "cryo pod": [
        "A cryo pod, its lid fogged. You can't tell if anything is inside. You don't check.",
        "The pod is open and empty. The gel inside still holds the shape of a body.",
        "The pod's readout says OCCUPANT: NOMINAL. The pod is empty.",
    ],
    "specimen tank": [
        "The tank's fluid has drained into a reeking puddle. Shards crunch underfoot.",
        "The tank is intact, full, and cloudy. Something small knocks against the glass.",
        "A specimen tank, label torn away. Claw marks score the inside of the glass.",
    ],
    "med station": [
        "The auto-medic's arms hang limp. Its tray is full of used needles.",
        "The med station's screen reads: SUPPLIES LOW. PLEASE REMAIN CALM.",
    ],
    "pipework": [
        "Pipes sweat and tick. One has been patched with tape and a prayer.",
        "A pipe has burst here and refrozen into a frill of dirty ice.",
        "Something has wrapped itself around the pipework: thin, fibrous strands, still damp.",
    ],
    "control console": [
        "A dead console, buttons sticky with something that isn't coffee.",
        "The console cycles through the same three readouts, over and over.",
        "Someone smashed this console with a fire extinguisher. The extinguisher is still here.",
    ],
    "gurney": [
        "A gurney, straps undone. The mattress is stained through.",
        "A gurney with the straps snapped. Not unbuckled - snapped.",
        "The gurney's wheels are locked. Something on it was meant to stay put.",
    ],
    "tankage": [
        "Riveted tanks, their gauges all reading zero.",
        "One of the tanks has been dented inward from the inside.",
    ],
    "vending machine": [
        "A vending machine, front glass cracked. A few packets still cling to their coils.",
        "SNAX-O-MAT. The display scrolls HAVE A NICE SHIFT in dead pixels.",
        "The vending machine hums and glows, the only thing on this deck that seems happy.",
        "Someone has kicked a dent into the vending machine. The coin slot is jammed with a "
        "wedding ring.",
    ],
    "docking pad": [
        "Yellow-and-black docking markings, scuffed by years of loader tyres.",
        "A clamp anchor point, bolts sheared. Scorch marks fan out from the engine bells.",
        "Fuel hoses snake across the pad to the shuttle, still connected, still dripping.",
    ],
    "bay doors": [
        "The bay's space doors. Frost has crept in through the seal.",
        "Hazard stripes and a stencil: KEEP CLEAR - VACUUM BEYOND.",
    ],
    "shuttle hull": [
        "NARROW MERCY's hull is pocked with micrometeorite pits. She's older than she looks.",
        "The shuttle's paint is chipped down to primer. Someone has scrawled GET IN on it.",
        "A service hatch on the shuttle, bolted shut. Fresh scratches around it.",
        "The shuttle's hull ticks as it cools. The engines were warmed and then abandoned.",
    ],
    "cockpit glass": [
        "Through the canopy: two empty seats, a pre-flight checklist half ticked.",
        "The cockpit glass is fogged from the inside, as if someone was breathing in there.",
    ],
    "heavy machinery": [
        "Machinery cased in steel, shuddering on its mounts.",
        "Something rattles deep inside the machinery, rhythmic, like a heartbeat.",
    ],
}

# ---------------------------------------------------------------------- the first time you enter a room

ROOMS: dict[str, list[str]] = {
    "observation": ["The quarantine room. Your gurney is the only one with the straps undone."],
    "cryo": [
        "Cryogenics. Rows of pods under frost. Most of the readouts have gone dark.",
        "The cryo bay is cold enough to see your breath. One pod's lid is fogged from inside.",
        "Cryogenics. Thaw alarms blink on every pod, ignored. The coolant smells of pennies.",
    ],
    "quarters": [
        "Crew quarters. Personal things everywhere, left in a hurry.",
        "The quarters smell of old laundry and something sweeter underneath.",
        "Bunks stripped and barricaded against the door. The barricade didn't hold.",
    ],
    "cabin": [
        "A crew cabin, barely wider than the bunk. Photos are taped over every inch of the wall.",
        "Someone's cabin. The bunk is made with military corners; the locker hangs open, empty.",
        "A cabin. A half-packed duffel sits on the bunk, as if they meant to leave on the shuttle.",
        "The cabin door was jammed with a chair. The chair is in pieces now.",
        "A cabin that smells of coffee gone cold. The reading light is still on.",
    ],
    "mess": [
        "The mess hall. Trays left mid-meal, chairs tipped back from the tables.",
        "A banner over the galley: 100 DAYS INCIDENT-FREE. The 100 has been crossed out.",
    ],
    "office": [
        "An office ransacked by someone looking for something specific.",
        "The office lights hum. The chair is still turning, very slowly.",
        "Files spilled everywhere. A desk lamp still burns over an empty chair.",
    ],
    "storage": [
        "Storage racks, half emptied. Whatever was useful left with the crew.",
        "Shelves toppled into each other like dominoes.",
        "A storage room. The inventory sheet on the door is signed by someone now dead.",
    ],
    "hydro": [
        "The garden has grown over itself. The air is thick and wet and green.",
        "Hydroponics. The grow lights stutter. Something rustles that isn't the fans.",
    ],
    "comms": ["Comms. Headsets dangle over every chair, all of them whispering static."],
    "lockers": [
        "Rows of lockers, doors hanging open. Uniforms on the floor like shed skins.",
        "A locker room. One locker is welded shut. Something inside has stopped knocking.",
    ],
    "rec": [
        "The rec room. A film is still paused on the screen, a sunny beach, frozen.",
        "A pool table, its felt torn. The balls have rolled into the corners and stayed.",
    ],
    "lav": [
        "The washroom. Every mirror is broken.",
        "A tap runs, and has been running for days.",
    ],
    "lab": [
        "A research lab. Samples spilled, centrifuges still spinning down.",
        "Lab benches pushed into a barricade. Whatever they were keeping out got in.",
        "The lab smells of formaldehyde and burnt hair.",
    ],
    "containment": [
        "A containment cell, its viewing glass starred with impact cracks.",
        "The cell's door was opened from the inside.",
        "Restraints bolted to the floor, every one of them torn open.",
    ],
    "morgue": [
        "The morgue. Every drawer is open. Every drawer is empty.",
        "Cold air and the smell of antiseptic. One drawer has been clawed open from within.",
    ],
    "server": [
        "Server racks blink to themselves. The cooling fans are clogged with something fibrous.",
        "A server room, warm and loud. One rack has been pulled apart, cables strewn like veins.",
    ],
    "machine": [
        "A machine shop. Tools hang on their pegboard outlines; some outlines are empty.",
        "The lathe is still running. Nobody turned it off.",
    ],
    "pumps": [
        "Coolant pumps thud in sequence. One has a dent in its housing the size of a head.",
        "The pump room is ankle-deep in leaked coolant, slick and rainbowed.",
    ],
    "generator": [
        "The aux generator coughs and catches, coughs and catches.",
        "Scorch marks climb the walls behind the generator.",
    ],
    "armory": ["The armory. The weapon racks are mostly empty. The door was barricaded from inside."],
    "security": ["The security office. Monitors show empty corridors. One shows a vent, and movement."],
    "bridge": ["The bridge. Every seat empty. The nav display still plots the long way home."],
    "captain": ["The captain's quarters, tidy and cold. A family photo sits face down."],
    "medbay": [
        "The medlab. Beds pushed together, sheets stained. Someone ran triage here until "
        "they couldn't.",
    ],
    "reactor": ["The reactor core. The hum gets into your teeth and stays there."],
    "interlock": ["An interlock station, frosted over. Frozen boot prints lead in and don't lead out."],
    "bay": ["The shuttle bay. NARROW MERCY sits in its clamps, waiting, cabin lights on."],
    "cache": ["A crawlspace someone made a home of. A blanket, empty tins, a light left off on purpose."],
    "void": ["A dead space between the decks. Nobody was ever meant to come here."],
}

# ---------------------------------------------------------------------- things that aren't tiles

BODY = [
    "Their face is turned away. You're grateful.",
    "Still clutching something. The fingers don't want to let go.",
    "No visible wound. Just very, very still.",
    "Curled up small, the way people sleep when they're cold.",
    "The ID badge is too stained to read.",
]

CUSTODIAN = [
    "A custodian unit. Its paint is scraped down to bare alloy, and its lens is wet.",
    "The custodian's chassis is crusted with resin around the seams.",
    "A custodian. Something dark is dried into the treads.",
    "The custodian hums a three-note chime, over and over, very quietly.",
]


# eating from a vending machine (one line per snack) / finding it empty
VENDING_EAT = [
    "You thump the machine. A protein bar clunks down. Stale, sweet, wonderful.",
    "A can of Halvorsen-Okafor Electrolyte Plus rolls out. Warm. You drink it anyway.",
    "The coil turns and a packet of crackers drops. Two years past expiry. You don't care.",
    "A chocolate bar, half melted and set again. It tastes like childhood.",
    "Nutri-paste, berry flavour. It is not berry flavour. You keep it down.",
    "Dried fruit, rattling in its bag. Your hands shake as you tear it open.",
]

VENDING_EMPTY = [
    "The coils are empty. Someone has licked the dispenser tray clean.",
    "SOLD OUT, the display says. It's been saying it for a while.",
    "The machine whirs, the coil turns, and nothing falls. Empty.",
]


def pick(lines: list[str], *key) -> str:
    """The same line for the same thing every time (no randomness that changes between looks)."""
    if not lines:
        return ""
    h = 0
    for k in key:
        for ch in str(k):
            h = (h * 131 + ord(ch)) & 0xFFFFFFFF
    return lines[h % len(lines)]
