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
         "scientist2", "tech1", "tech2", "cook", "pilot", "officer", "mech1", "mech2", "mech3",
         "scientist3"]                       # scientist3 is missing: named in logs, never found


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
        (f"{stamp(rng, 216)} RESTRICTED", (
            "The specimen has begun exhibiting coordinated movement across multiple isolated "
            "tissue samples.\n"
            "Each sample appears to respond to stimuli originating from other samples.\n"
            "This suggests the organism may possess a distributed nervous system.\n"
            "It is possible that the entire station has become part of its sensory apparatus.\n"
            "I have instructed the remaining research personnel to cease all communication "
            "regarding this discovery.\n"
            "Corporate command has been notified.\n"
            "Their response was unexpected.\n"
            "They have requested that the specimen remain alive.")),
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
            "They've told me what happens to my pension, my license, my family's "
            "settlement. I don't care anymore.")),
        (f"{stamp(rng, 219)} SELF-DESTRUCT AUTHORIZATION", (
            "Reactor overload sequence - command authorization.\n\n"
            f"    OVERRIDE CODE:  {override}\n\n"
            f"Procedure ({eng} walked me through it): release all three coolant safety "
            "interlocks on Engineering, then enter the override at reactor control. "
            "The shuttle on C has a launch window of a few minutes. Make them count.")),
        (f"{stamp(rng, 219)} unsent - personal", (
            "Ilse - if this reaches you, I'm sorry. Tell the kids the ship was beautiful. "
            "I shou-I love you.")),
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
            "Course locked for the relay at Tesh. 61 days. We won't survive that long."
            "We don't have the rations.")),
    ]


# ---------------------------------------------------------------------- filler

AMBIENT = [
    ("Maintenance ticket #{n}", "Vent grate in {room} rattles. Replaced fasteners twice. "
     "Something keeps working them loose from the inside. Next time someone calls me, "
     "I'll be in the lounge, I have a feeling that pipe near {room} is gonna act up soon."),
    ("Shift roster", "{a} and {b} swapped nights again. Third time this week. Somebody tell "
     "Payroll. Oh and one more thing, don't annoy {a} this week he's had it rough already."),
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
     "i saw stars. it left. im headed for medical."),
    ("Note to self", "The motion tracker picks it up through bulkheads, but the thing can hear "
     "the tracker chirp too. Keep it down when it's close. I have to get to that shuttle before "
     "it finds me."),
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


# notes on bodies in vent-only hidden rooms (hideout_note): crew surnames by role, {me}, and
# {first} = another crew member's first name
HIDEOUT_NOTES = [
    "Nobody checks the crawlspaces. I've got water, a light, and the grate wedged shut. "
    "I have a nitrogen tank slowly opened near the vent, It can't smell me up here, It can't.",
    "Day four in the void. I hear it in the ducts at night, passing. It doesn't make much noise anymore.",
    "The screams are fewer and farther between, I took a soccer ball from {first}'s room, Nik is my friend now.",
    "Moved the good supplies up here before the lockdown. If you found this, don't stay too long.",
    "Company manifest says this compartment doesn't exist. Good. Neither do I, as far as It knows.",
    "I keep the light off. The thing sees the glow through the grate slats. Learned that the hard way.",
    "It doesn't react to extreme cold, but it doesn't like heat. The stun baton does nothing, it just angers it.",
]


def pad_title(name: str, kind: str, text: str) -> str:
    """'2291.217 08:10 Name - kind'. The date comes from its own generator, seeded by the entry,
    so dating a pad never shifts the ship's random numbers (a seed still builds the same ship)."""
    return f"{stamp(random.Random(f'{name}|{text}'))} {name} - {kind}"


def body_note(rng, c, role: str, text: str) -> tuple[str, str]:
    return (pad_title(c[role], "personal datapad", text), text)


def hideout_note(rng, c, role: str) -> tuple[str, str]:
    """A HIDEOUT_NOTES entry, filled in: crew surnames by role, {me}, and {first} - the first name
    of someone else aboard. Names come from their own generator, so the ship's dice don't move."""
    text = rng.choice(HIDEOUT_NOTES)
    pick = random.Random(f"{c[role]}|{text}")
    other = pick.choice([r for r in c if r != role])
    fill = {r: surname(name) for r, name in c.items()}
    fill.update(me=surname(c[role]), first=c[other].split()[0])
    return body_note(rng, c, role, text.format(**fill))


# ---------------------------------------------------------------------- personal datapads
# What a dead crew member's own datapad says, by role. Each entry turns up at most once per ship;
# when a role's pool runs dry the pad falls back to an AMBIENT line.
#
# Placeholders (all surnames):
#   {surname}   a colleague of the writer (see COLLEAGUES) - never the writer
#   {captain} {engineer} {manager} {security} {medic} {comms} {scientist1} {scientist2}
#   {tech1} {tech2} {cook} {pilot}   that crew member
#   {me}        the writer          {a} {b}  two other random crew
#   {room}      room the pad lies in    {n}  a 3-digit number    {d}  days out from Kessra
#   {custodian} the rogue custodian unit's ID, e.g. CU-417 (one unit per ship, same in every entry)
# A single \n is a line break, \n\n a blank line. An entry is either the text alone (titled
# "<name> - personal datapad") or a (kind, text) pair, titled "<name> - <kind>".

SCIENTIST = [
    "The specimen continues to demonstrate cellular regeneration at a rate previously thought "
    "impossible.",
    "We have observed complete reconstruction of damaged tissue within minutes. More concerning "
    "is its apparent ability to reproduce the structural properties of foreign biological "
    "material.",
    "Yesterday, a tissue sample from the moon below was tested against human blood, even though I explicitly told "
    "{surname} not to use our own blood and use the mice instead, he was so excited he forgot to log the tools out.",
    "This morning, the sample had developed something resembling a vascular system, however it consumed the way a slime "
    "mold would, but there was no reaction to external stimuli, it only reacted to proteins enriched in an oxygen environment.\n"
    "Dr. {surname} believes this is merely an adaptive response.\n"
    "I am less convinced. Our deadline was pulled and we have 2 cycles to turn around and head back. I don't want to bother "
    "the commander with this but I should've told them about its resistance to cryogenics, we don't have long term storage "
    "for this thing in the 30 month journey back, I don't know what to do.",
    "I have requested that we discontinue live exposure testing.",
    ("Private research log - medical ward",
     "I found the remains of the missing personnel in the specimen's chamber.\n"
     "They were discovered in the vents outside the captain's quarters, obviously everyone's on their toes. "
     "We held a couple people in the brig for hiding medical supplies and makeshift EMPs in their rooms. "
     "Anyways, my analysis was that whatever kind of biology we're looking at here is aggressive, the "
     "way it tore through bone like it was butter, complete disregard for the size and shape of arteries.\n"
     "There were no identifiable limbs. No real organs. It was a mass of human tissue glued together by green something, "
     "only vaguely human. After we quarantined the area, I held a sample myself, "
     "after a while the green resin like substance fell apart. I never did find out why.\n"
     "It had faces. It had her face.\n"
     "Not complete faces. A jaw, bones in impossible shapes, there was something keeping it alive. "
     "Something inteligent.\n"
     "One of them was speaking.\n"
     "I recognized the voice.\n"
     "It belonged to Dr. {scientist3}.\n"
     "He's been missing for six days."),
]

SECURITY = [
    ("Maintenance report",
     "I don't care what the science team says.\n"
     "Something is running through the ventilation shafts.\n"
     "I heard it last night. Three bangs, then a hiss. I called engineering, but they said "
     "the Custodians had already inspected the ducts.\n"
     "Funny thing is, when I checked the maintenance report, there was no inspection scheduled.\n"
     "I asked {custodian} about it.\n"
     "It told me the ducts were occupied.\n"
     "I asked by what.\n"
     "It just stood there.\n"
     "I swear these machines are getting worse."),
    ("Emergency incident report",
     "Biological containment breach confirmed at 0341 station time.\n"
     "Three personnel unaccounted for. Two confirmed fatalities.\n"
     "Security footage indicates the specimen exited containment through an access hatch despite "
     "all primary and secondary locks remaining engaged.\n"
     "No structural damage was detected on the chamber itself.\n"
     "The specimen appears to have torn through the observation wall.\n"
     "All personnel are ordered to remain in designated safe areas until further notice."),
]

MEDIC = [
    ("Medical report",
     "Patient: Custodian Unit {custodian}.\n"
     "The unit was recovered from the lower laboratory. Its outer plating was partially dissolved. "
     "Internal components showed extensive organic contamination.\n"
     "The strange part is not the contamination.\n"
     "The unit's central processing core has been replaced.\n"
     "Something has grown around it, it's some sort of resin-like substance.\n"
     "I can see electrical impulses traveling through what appears to be living tissue. The unit "
     "is still functioning, but its behavior is no longer consistent with its original "
     "programming.\n"
     "It keeps asking where the other units are. I wonder if it caught what it's seen in its "
     "camera lens.\n"
     "I have pulled its memory core for an immediate investigation."),
]

# the officer who barricaded the armory on Deck A (not the Chief - that's "security")
OFFICER = [
    ("Final security transmission",
     "This is Officer {me}. Anyone receiving this, listen carefully.\n"
     "Do not trust the Custodians.\n"
     "I repeat, do not trust the Custodians.\n"
     "They're opening doors. I've watched them do it. They stand outside sealed rooms for hours, "
     "then the locks disengage.\n"
     "They're not malfunctioning.\n"
     "They're helping it - this thing.\n"
     "I just saw {custodian} dragging something down the corridor. I thought it was a body.\n"
     "It was still moving.\n"
     "I'm locking myself inside the armory. If anyone is left, come find me.\n"
     "Don't bring a Custodian."),
]

# engineering crew on Deck C (mech1-3)
MECHANIC = [
    ("Systems engineer log",
     "I ran the diagnostics again.\n"
     "The Custodians are receiving instructions from an unidentified source.\n"
     "The signal originates from somewhere inside the biological containment wing.\n"
     "I disconnected the external communications relay.\n"
     "The signal continued.\n"
     "I removed the network interface.\n"
     "The signal continued.\n"
     "I shut down the entire maintenance grid.\n"
     "Three units powered back on without authorization.\n"
     "They are communicating through something other than the station network.\n"
     "I don't know how."),
    ("Engineering note",
     "I found something inside the maintenance network.\n"
     "It's not a virus. It doesn't rewrite code. It doesn't even appear to understand the "
     "architecture of the systems it's interacting with.\n"
     "It sends electrical patterns through the Custodians.\n"
     "The units respond by performing maintenance tasks. And these high-pitched chirps, I think "
     "it's reprogrammed them.\n"
     "Opening doors. Moving equipment. Disabling lights. Repairing ventilation.\n"
     "It is using them as hands.\n"
     "We built a workforce that never sleeps, never questions orders, and can access almost every "
     "part of this station.\n"
     "I think we built hell with our own hands."),
    ("Unsent message",
     "I think it remembers them.\n"
     "Not their memories. Not their thoughts.\n"
     "It mimics them, it's getting better at it.\n"
     "When I saw them pick up {engineer}'s body, I swear I saw something I-\n"
     "It has started recreating sounds recorded throughout the station. Conversations. Emergency "
     "announcements. Personal logs.\n"
     "Last night, I heard my wife calling my name through my wall, there's just empty space out there.\n"
     "My wife died eleven years ago!\n"
     "I checked the recording archives inside my room. And exterior cameras.\n"
     "There was no recording of her voice. Nothing out there.\n"
     "I can't stay here anymore."),
]

PERSONAL: dict[str, list] = {
    "scientist1": SCIENTIST,
    "scientist2": SCIENTIST,
    "security": SECURITY,
    "officer": OFFICER,
    "medic": MEDIC,
    "mech1": MECHANIC,
    "mech2": MECHANIC,
    "mech3": MECHANIC,
}

# who {surname} may be, per writer; roles not listed pick anyone else aboard
COLLEAGUES = {
    "scientist1": ["scientist2", "manager"],
    "scientist2": ["scientist1", "manager"],
    "officer": ["security"],
    "mech1": ["engineer", "mech2", "mech3"],
    "mech2": ["engineer", "mech1", "mech3"],
    "mech3": ["engineer", "mech1", "mech2"],
}


def locked_room_transcript(rng) -> list[tuple[str, str]]:
    """Terminal log in a lockdown-sealed room: someone outside, a custodian at the panel."""
    return [(f"{stamp(rng, 218)} Audio transcript", (
        '"Custodian, open the door."\n'
        '"Access denied. Quarantine protocol active."\n'
        '"Please. There\'s something out here."\n'
        '"Access denied."\n'
        '"I\'m injured. Please let me in."\n'
        '"Biological contamination detected."\n'
        '"I\'m human! Open the door!"\n'
        '"I\'m sorry, Dave. I\'m afraid I can\'t do that."\n'
        '"PLEASE I-"\n'
        '[Three seconds of silence.]\n'
        '"Would you like assistance?"\n'
        '[Recording terminated.]'))]


class Pads:
    """Deals personal datapads for one ship, so no entry turns up twice."""

    def __init__(self, rng: random.Random, c: dict[str, str]):
        self.rng, self.c, self.used = rng, c, set()
        self.custodian = f"CU-{rng.randint(100, 999)}"     # the same rogue unit in every entry

    def note(self, role: str, room: str) -> tuple[str, str]:
        rng, c = self.rng, self.c
        pool = [t for t in PERSONAL.get(role, []) if t not in self.used]
        if not pool:
            return body_note(rng, c, role, ambient(rng, c, room, 1)[0][1])
        entry = rng.choice(pool)
        self.used.add(entry)
        kind, text = entry if isinstance(entry, tuple) else ("personal datapad", entry)
        others = [r for r in c if r != role]
        a, b = rng.sample(others, 2)
        fill = {r: surname(name) for r, name in c.items()}
        fill.update(me=surname(c[role]), surname=surname(c[rng.choice(COLLEAGUES.get(role, others))]),
                    a=surname(c[a]), b=surname(c[b]), room=room, n=rng.randint(100, 999),
                    d=rng.randint(20, 90), custodian=self.custodian)
        body = text.format(**fill)
        return (pad_title(c[role], kind, body), body)


# What a custodian says while it chases you: one script per chase, a line every few seconds,
# never the same script twice running. Each line is shouted (it makes noise). When a script runs
# out, the unit falls back to CUSTODIAN_BARKS.
CUSTODIAN_SCRIPTS = [
    ["Good evening, personnel.",
     "You appear to be injured.",
     "Please remain still while I assess the damage.",
     "Thank you for your cooperation."],
    ["Maintenance request received.",
     "Please identify the damaged structure.",
     "...",
     "You are damaged.",
     "I can repair you."],
    ["Personnel identification required.",
     "Scanning.",
     "Scanning.",
     "You have been reported deceased.",
     "Would you like to dispute this report?"],
    ["The remainder has requested your presence.",
     "Please follow me.",
     "There is no need to be afraid.",
     "We have already prepared a place for you."],
]

CUSTODIAN_BARKS = ["PLEASE REMAIN CALM.", "COMPLIANCE IS MANDATORY.", "YOU ARE IN A RESTRICTED AREA.",
                   "MEDICAL ASSISTANCE IS EN ROUTE."]


# where you wake (shipgen picks one per ship): the opening paragraph and your patient file
WAKE = {
    "gurney": (
        "You wake to the hiss of a failing IV line.\n\n"
        "Quarantine observation, Deck B. You are strapped to a medical gurney, the straps "
        "slack. The sedation monitor beside you reads ERROR. The lights stutter. Somewhere "
        "above the ceiling, something heavy shifts its weight and goes still.",
        "Patient: systems technician, sedated for observation after suit breach on the "
        "Kessra surface run. Vitals normal. Sedation cycle: 72h. Do not wake without "
        "Dr. {manager}'s approval."),
    "cryo": (
        "You wake to the shriek of a cryo pod venting.\n\n"
        "Cryogenics, Deck B. Frost cracks off the lid as it swings up. The stasis monitor "
        "flashes EMERGENCY THAW - POWER FAULT. The other pods are dark. The lights stutter. "
        "Somewhere above the ceiling, something heavy shifts its weight and goes still.",
        "Patient: systems technician, placed in cryo-stasis for observation after suit breach "
        "on the Kessra surface run. Vitals normal. Stasis cycle: 72h. Do not thaw without "
        "Dr. {manager}'s approval."),
}

_INTRO_END = (
    "\n\nYou are the systems technician aboard the DSV CALDERA VANE. Everyone else is "
    "either dead or hiding. The thing they brought back from Kessra IV is loose.\n\n"
    "Nobody is coming. Destroy the ship. Get off it alive."
)


def intro(wake: str = "gurney") -> str:
    return WAKE.get(wake, WAKE["gurney"])[0] + _INTRO_END


INTRO = intro("gurney")

VICTORY = (
    "NARROW MERCY tears free of the clamps and falls away into the dark.\n\n"
    "Behind you the CALDERA VANE blooms - first a blue-white seam along the engineering "
    "decks, then everything, all at once, silent and enormous.\n\n"
    "Whatever came up from Kessra IV goes with it.\n\n"
    "You set the beacon, dim the cabin, and listen to the hull tick as it cools. "
    "Ships creak. That's all it is. Ships creak."
)
