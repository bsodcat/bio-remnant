"""Crew, logs and terminal text. All of it is generated from the ship seed, so names and codes
change between runs but the story beats stay put.

The story: the deep-salvage ship DSV CALDERA VANE (Halvorsen-Okafor Biotech) pulled a biological
"remnant" out of a ruin on Kessra IV. It got out. You are the systems technician they kept
sedated in quarantine observation. You wake up alone - almost.
"""
from __future__ import annotations

import random

FIRST = ["Ada", "Bram", "Cass", "Dimitri", "Esme", "Farid", "Greta", "Hollis", "Ines", "Jonah",
         "Kofi", "Lena", "Marek", "Noor", "Otto", "Priya", "Quinn", "Rosa", "Silas", "Tamsin",
         "Ulla", "Viktor", "Wen", "Yusuf", "Zora", "Abel", "Mina", "Teo", "Hana", "Rui"]
LAST = ["Imrie", "Okafor", "Lindqvist", "Varga", "Achebe", "Moreau", "Haldane", "Sato", "Brennan",
        "Kowalski", "Reyes", "Abara", "Novak", "Castellan", "Draper", "Quist", "Mbeki", "Faulk",
        "Harrow", "Ishikawa", "Petrov", "Lund", "Okoro", "Vance", "Whitlock", "Zeller"]

ROLES = ["captain", "engineer", "manager", "security", "medic", "comms", "scientist1",
         "scientist2", "tech1", "tech2", "cook", "pilot"]


def crew(rng: random.Random) -> dict[str, str]:
    firsts, lasts = rng.sample(FIRST, len(ROLES)), rng.sample(LAST, len(ROLES))
    return {r: f"{f} {l}" for r, f, l in zip(ROLES, firsts, lasts)}


def surname(full: str) -> str:
    return full.split()[-1]


def stamp(rng: random.Random, day: int | None = None) -> str:
    d = day if day is not None else rng.randint(211, 219)
    return f"2291.{d:03d} {rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}"


# ---------------------------------------------------------------------- fixed beats

def manager_logs(rng, c, cold_code: str, cold_name: str) -> list[tuple[str, str]]:
    m = surname(c["manager"])
    return [
        (f"{stamp(rng, 212)} R-0 intake", (
            f"Dr. {m}, research lead.\n\nSpecimen R-0 recovered intact from the Kessra IV "
            "ruin - dormant, encysted, roughly 40 kg. Halvorsen-Okafor want it alive and "
            "they want it quiet. Containment B-3. Nobody touches it without my say-so.")),
        (f"{stamp(rng, 215)} It is not dormant", (
            "The cyst wall thinned 30% overnight. It responds to sound - not light, SOUND. "
            "Footsteps in the corridor set off movement inside the cyst. Told everyone on "
            "the research deck to keep their voices down. They laughed.")),
        (f"{stamp(rng, 217)} {cold_name} access", (
            f"Moved the field kits and the spare EMP charges into {cold_name} after "
            f"Security started 'requisitioning'. Keypad code is {cold_code}. "
            "Don't write it on the door this time, Haldane.")),
        (f"{stamp(rng, 218)} unsent", (
            "Breach in B-3. It went into the ducts. It's in the DUCTS.\n\n"
            "The tech in observation is still sedated. If anyone reads this - the security "
            "office has the command keycards. My amber card should be on me. Wherever I end up.")),
    ]


def security_logs(rng, c) -> list[tuple[str, str]]:
    s = surname(c["security"])
    return [
        (f"{stamp(rng, 218)} Lockdown order", (
            f"Chief {s}: Deck B under lockdown, all research rooms sealed. Custodian units "
            "re-tasked to enforce. They don't distinguish crew from contamination anymore - "
            "if one grabs you, the baton puts them down for a minute or two.")),
        (f"{stamp(rng, 218)} Re: the breaker", (
            "Main breaker on B tripped when the thing tore through the conduit trunk. Cargo "
            "lift to Engineering is dead until somebody rebuilds the conduit routing AND "
            "feeds it power from the junction. Lights will have to go - we don't have the "
            "budget for both.")),
        (f"{stamp(rng, 219)} Flamethrowers", (
            "Engineering welders, modified. Fire is the only thing it backs off from. "
            "Two units went up to the armory on A. Captain has the keypad code.")),
    ]


def comms_logs(rng, c, armory_code: str) -> list[tuple[str, str]]:
    cap = surname(c["captain"])
    return [
        (f"{stamp(rng, 216)} Distress buoy", (
            "Automated distress call launched. Nearest H-O vessel: 61 days out. The company "
            "response came back in four hours: 'Preserve cargo. Await recovery team.'")),
        (f"{stamp(rng, 219)} Captain {cap} - all hands", (
            "To whoever is left: the armory is open to anyone who can get to it. Code "
            f"{armory_code}. Take the flamethrowers. Do not try to kill it. Make it leave.")),
    ]


def captain_logs(rng, c, override: str) -> list[tuple[str, str]]:
    cap = surname(c["captain"])
    eng = surname(c["engineer"])
    return [
        (f"{stamp(rng, 219)} Captain's log", (
            f"Captain {cap}. We are not taking this thing home. I've told the company. "
            "They've told me what happens to my pension, my licence, my family's "
            "settlement. I don't care anymore.")),
        (f"{stamp(rng, 219)} SELF-DESTRUCT AUTHORIZATION", (
            "Reactor overload sequence - command authorization.\n\n"
            f"    OVERRIDE CODE:  {override}\n\n"
            f"Procedure ({eng} walked me through it): release all three coolant safety "
            "interlocks on Engineering, then enter the override at reactor control. "
            "The shuttle on C has a launch window of a few minutes. Make them count.")),
        (f"{stamp(rng, 219)} unsent - personal", (
            "Ilse - if this reaches you, I'm sorry. Tell the kids the ship was beautiful. "
            "It was, once.")),
    ]


def engineer_logs(rng, c, interlock_code: str, interlock_room: str) -> list[tuple[str, str]]:
    e = surname(c["engineer"])
    return [
        (f"{stamp(rng, 218)} Reactor safety primer", (
            f"Chief Engineer {e}. For anyone trying something stupid: the reactor won't "
            "overload while any of the three coolant interlocks are seated. Each one has to "
            "be cranked open by hand. It's loud. Then reactor control will take a command "
            "override code - Captain has it.")),
        (f"{stamp(rng, 219)} Shuttle clamps", (
            "NARROW MERCY's launch clamps cooked a fuse when the grid surged. Spare launch "
            "fuses are in the parts cage (one is locked down). Clamp panel ALSO needs its "
            "own power line from the Deck C junction - takes two units.")),
        (f"{stamp(rng, 219)} {interlock_room}", (
            f"Keypad on {interlock_room} reset itself. New code {interlock_code}. "
            "Seriously, people, stop slamming the door.")),
    ]


def bridge_logs(rng, c) -> list[tuple[str, str]]:
    p = surname(c["pilot"])
    return [
        (f"{stamp(rng, 214)} Nav log", (
            f"Pilot {p}. Holding station over Kessra IV. The ruin's thermal signature "
            "spiked again when the surface team cut into the inner chamber.")),
        (f"{stamp(rng, 218)} Nav log", (
            "Course locked for the relay at Tesh. 61 days. We will not survive 61 days.")),
    ]


# ---------------------------------------------------------------------- filler

AMBIENT = [
    ("Maintenance ticket #{n}", "Vent grate in {room} rattles. Replaced fasteners twice. "
     "Something keeps working them loose from the inside."),
    ("Shift roster", "{a} and {b} swapped nights again. Third time this week. Somebody tell "
     "Payroll."),
    ("Re: noises", "It's the hull cooling, {a}. Ships creak. Go back to sleep."),
    ("Re: Re: noises", "Ships don't creak in a rhythm, {b}."),
    ("Medical note", "{a} reports insomnia, auditory hallucinations ('breathing in the walls'). "
     "Prescribed sedatives. Recommend rest rotation."),
    ("Personal", "Day {d} out from Kessra. I miss rain. I miss stupid things, like bus stops."),
    ("Inventory", "Flares: 40. Noisemakers: 25. Trauma kits: 30. Someone keeps taking the "
     "noisemakers for 'pranks'. Not funny, {a}."),
    ("Custodian fault", "Unit CU-{n} ignored a stop command and kept mopping the same corridor "
     "for six hours. Firmware rollback scheduled."),
    ("unsent", "if you hear it in the vents DON'T MOVE. it hunts by sound. it found {a} "
     "because she ran."),
    ("unsent", "hid in a locker for two hours. it stood right outside. i held my breath until "
     "i saw stars. it left. it LEFT."),
    ("Note to self", "The motion tracker picks it up through bulkheads, but the thing can hear "
     "the tracker chirp too. Keep it down when it's close."),
    ("Lights", "Turning the lights off made it worse for us, not it. Or better? It can't see "
     "you in the dark. Neither can the drones."),
    ("Re: custodians", "The custodians announce themselves. Loudly. If one spots you, IT "
     "hears. Get away from them."),
    ("Payroll", "Hazard bonus for the Kessra retrieval approved at 0.4%. Thanks, H-O."),
]


def ambient(rng: random.Random, c: dict[str, str], room: str, k: int) -> list[tuple[str, str]]:
    picks = rng.sample(AMBIENT, k)
    names = list(c.values())
    out = []
    for title, body in picks:
        a, b = rng.sample(names, 2)
        fill = dict(n=rng.randint(100, 999), room=room, a=surname(a), b=surname(b),
                    d=rng.randint(20, 90))
        out.append((f"{stamp(rng)} {title.format(**fill)}", body.format(**fill)))
    return out


HIDEOUT_NOTES = [
    "Nobody checks the crawlspaces. I've got water, a light, and the grate wedged shut. "
    "It can't smell me up here. I hope.",
    "Day four in the void. I hear it in the ducts at night, passing. It never stops at my grate. Yet.",
    "Moved the good supplies up here before the lockdown. If you found this, you crawled too. Take it.",
    "Company manifest says this compartment doesn't exist. Good. Neither do I, as far as they know.",
    "I keep the light off. The thing sees the glow through the grate slats. Learned that the hard way.",
]


def body_note(rng, c, role: str, text: str) -> tuple[str, str]:
    return (f"{c[role]} - personal datapad", text)


INTRO = (
    "You wake to the hiss of a failing IV line.\n\n"
    "Quarantine observation, Deck B. The sedation monitor beside your cot reads ERROR. "
    "The lights stutter. Somewhere above the ceiling, something heavy shifts its weight "
    "and goes still.\n\n"
    "You are the systems technician aboard the DSV CALDERA VANE. Everyone else is "
    "either dead or hiding. The thing they brought back from Kessra IV is loose.\n\n"
    "Nobody is coming. Destroy the ship. Get off it alive."
)

VICTORY = (
    "NARROW MERCY tears free of the clamps and falls away into the dark.\n\n"
    "Behind you the CALDERA VANE blooms - first a blue-white seam along the engineering "
    "decks, then everything, all at once, silent and enormous.\n\n"
    "Whatever came up from Kessra IV goes with it.\n\n"
    "You set the beacon, dim the cabin, and listen to the hull tick as it cools. "
    "Ships creak. That's all it is. Ships creak."
)
