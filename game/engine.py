"""The game engine: time, the player's actions, sight, light, sound, stealth and objectives.

TIME. Everything runs on ship ticks (10 ticks = 1 second). The player's action sets when they
next act; `advance` then lets every AI actor that is due before that moment take its turn, in
order (a simple priority scheduler). Screens that are "live" (terminals, hacking, puzzles)
call `pass_time` from real time, so the world keeps moving while you're busy.

STEALTH. `visibility` (0..1+) is how easy you are to see: the light on your tile (lamps,
flares, your own flashlight), your stance, cover. The Remnant compares it with distance each
turn (ai.py). `make_noise` floods the deck with tcod's Dijkstra (world.Deck.sound_distance) and
anything close enough by sound - not straight-line distance - hears it.

UI REQUESTS. The engine never opens screens itself; it appends to `requests` and the game
screen (ui/game.py) turns them into the right terminal / hack / puzzle.
"""
from __future__ import annotations

import math
import random
import uuid

import numpy as np
import tcod
import tcod.los

from . import ai
from . import colors as C
from . import derelict
from . import shipgen
from . import tiles as T
from .entities import AWAY, HUNT, RETREAT, Alien, Container, Drone, Item, Player
from .items import ITEMS
from .world import FOV_ALGO, Deck, Door

TICKS = 10                                    # ticks per second
MOVE_COST = {"sneak": 16, "walk": 10, "run": 6}
MOVE_NOISE = {"sneak": 1, "walk": 4, "run": 9}
COUNTDOWN = {"Survivor": 3600, "Hardened": 2700, "Nightmare": 2000}
FIRST_ARRIVAL = {"Survivor": 900, "Hardened": 600, "Nightmare": 350}
TRACKER_RANGE = 18
SIGHT = 40


class Message:
    __slots__ = ("text", "fg", "count", "tick")

    def __init__(self, text: str, fg: tuple, tick: int):
        self.text, self.fg, self.count, self.tick = text, fg, 1, tick

    @property
    def full(self) -> str:
        return self.text if self.count == 1 else f"{self.text} (x{self.count})"



def dilate_secret(secret: np.ndarray) -> np.ndarray:
    """Hidden rooms plus their walls, so the schematic doesn't even show their outline."""
    out = secret.copy()
    out[1:] |= secret[:-1]
    out[:-1] |= secret[1:]
    grown = out.copy()
    grown[:, 1:] |= out[:, :-1]
    grown[:, :-1] |= out[:, 1:]
    return grown

class Engine:
    def __init__(self, seed: int, difficulty: str = "Hardened"):
        self.seed, self.difficulty = seed, difficulty
        # this playthrough, so dying only offers a save it wrote (save.belongs_to); a restart of
        # the same seed is a new playthrough. Not from self.rng: seeds must build the same ships
        self.run_id = uuid.uuid4().hex
        self.rng = random.Random(seed ^ 0x5EED)
        self.ship, info = shipgen.generate(seed, difficulty)
        self.crew, self.codes = info["crew"], info["codes"]
        self.start_room = info["start_room"]
        self.wake = info.get("wake", "gurney")                    # cryo | gurney
        self.start_name = info.get("start_name", "Quarantine Observation")
        self.deck_letter = "B"
        x, y = info["start"]
        self.player = Player(x, y, "@", C.PLAYER, "you", stance="sneak")
        self.alien = Alien(0, 0, "&", C.ALIEN, "the Remnant", hp=999, max_hp=999, state=AWAY, deck="B",
                           arrive_at=FIRST_ARRIVAL[difficulty])
        self.time = 0
        self.env_clock = 0
        self.messages: list[Message] = []
        self.requests: list[tuple] = []
        self.fx: list[tuple] = []          # sound effects for the UI to play (audio.py)
        self.notes: list[tuple[str, str]] = []          # datapad: (title, body)
        self.known_codes: dict[str, str] = {}           # door/console label -> code
        self.flags: dict = {"left_start": False, "breaker": False, "override": False,
                            "interlocks": [False, False, False], "armed_at": None, "fuse": False,
                            "medstations": []}
        self.flares: list[list] = []                    # [x, y, deck, until]
        self.noisemakers: list[list] = []               # [x, y, deck, until]
        self.fires: list[list] = []                     # [x, y, deck, until]
        self.ripples: list[list] = []                   # [x, y, radius, real_time] (render only)
        self.pings: list[tuple] = []                    # motion tracker contacts (x, y, layer, kind)
        self.stats = {"seen": 0, "hidden": 0, "hacks": 0, "saves": 0, "deaths": 0, "steps": 0}
        self.dead: str | None = None
        self.ending: str | None = None
        self.real_time = 0.0
        self.last_sound_cue = -999
        self.alerts = 0                                 # bumps when something should stop auto-walk
        self.shake = 0.0                                # seconds of screen shake left (render only)
        self.visible = np.zeros((self.deck.w, self.deck.h), bool)
        self.flash = np.zeros((self.deck.w, self.deck.h), np.float32)
        for d in self.ship.decks.values():
            for a in d.actors:
                a.next_act = self.rng.randint(0, 20)
        self.say("Quarantine Observation. Deck B. The door is sealed by the lockdown.", C.MSG_STORY)
        self.say("Search the body (⟨interact⟩). Move with ⟨move⟩, crouch with ⟨crouch⟩, ⟨help⟩ for help.", C.MSG_SYSTEM)
        self.update_fov()

    # ------------------------------------------------------------------ pickling
    def __getstate__(self):
        state = self.__dict__.copy()
        state["requests"] = []
        state["fx"] = []
        state["ripples"] = []
        state["shake"] = 0.0
        return state

    # ------------------------------------------------------------------ basics
    @property
    def deck(self) -> Deck:
        return self.ship.decks[self.deck_letter]

    def say(self, text: str, fg=C.MSG_DEFAULT) -> None:
        if self.messages and self.messages[-1].text == text:
            self.messages[-1].count += 1
            self.messages[-1].tick = self.time
            return
        self.messages.append(Message(text, fg, self.time))
        if len(self.messages) > 400:
            del self.messages[:100]

    def alert(self, text: str, fg=C.MSG_ALERT) -> None:
        self.say(text, fg)
        self.alerts += 1

    def note(self, title: str, body: str) -> bool:
        if (title, body) in self.notes:
            return False
        self.notes.append((title, body))
        for label, code in self.scan_codes(body):
            self.known_codes[label] = code
        return True

    def scan_codes(self, body: str) -> list[tuple[str, str]]:
        """Pick door codes out of text you read so the datapad can list them."""
        out = []
        for key, label in (("cold", "Cold Storage"), ("armory", "Armory"), ("interlock", "Interlock Beta"),
                           ("override", "Reactor override")):
            if self.codes[key] in body:
                out.append((label, self.codes[key]))
                if key == "override":
                    self.flags["override"] = True
        return out

    def clock(self) -> str:
        s = self.time // TICKS
        return f"{s // 3600:02d}:{s // 60 % 60:02d}:{s % 60:02d}"

    def countdown_left(self) -> int | None:
        if self.flags["armed_at"] is None:
            return None
        return max(0, self.flags["armed_at"] + COUNTDOWN[self.difficulty] - self.time)

    def direction(self, x: int, y: int) -> str:
        dx, dy = x - self.player.x, y - self.player.y
        if abs(dx) < 2 and abs(dy) < 2:
            return "right here"
        ang = math.degrees(math.atan2(-dy, dx)) % 360
        names = ["east", "north-east", "north", "north-west", "west", "south-west", "south", "south-east"]
        return names[int((ang + 22.5) // 45) % 8]

    # ------------------------------------------------------------------ light & sight
    def dynamic_light(self) -> np.ndarray:
        """The deck's lamps + flares + fires + your flashlight beam."""
        light = self.deck.light_map(self.real_time).copy()
        trans = None
        for fx, fy, deck, until in self.flares + [[f[0], f[1], f[2], f[3]] for f in self.fires]:
            if deck != self.deck_letter:
                continue
            if trans is None:
                trans = self.deck.transparency()
            r = 7
            fov = tcod.map.compute_fov(trans, (fx, fy), r, algorithm=FOV_ALGO)   # tcod: flare glow
            x0, x1, y0, y1 = max(0, fx - r), min(self.deck.w, fx + r + 1), max(0, fy - r), min(self.deck.h, fy + r + 1)
            gx, gy = np.mgrid[x0:x1, y0:y1]
            k = 0.85 + 0.15 * math.sin(self.real_time * 13 + fx)
            fall = np.clip(1 - np.hypot(gx - fx, gy - fy) / (r + 0.5), 0, 1) * k
            np.maximum(light[x0:x1, y0:y1], np.where(fov[x0:x1, y0:y1], fall, 0), out=light[x0:x1, y0:y1])
        return np.maximum(light, self.flash)

    def update_fov(self) -> None:
        """Recompute what you can see. tcod.map.compute_fov gives line of sight; a cell is only
        *seen* if it's also lit (lamps, flares, your flashlight) or right next to you."""
        p, d = self.player, self.deck
        w, h = d.w, d.h
        self.flash = np.zeros((w, h), np.float32)
        if p.in_vent:
            ducts = d.duct.copy()
            fov = tcod.map.compute_fov(ducts, (p.x, p.y), 6, light_walls=False, algorithm=FOV_ALGO)
            fov &= ducts
            if (p.x, p.y) in d.vents:                  # peering down through a grate
                fov |= tcod.map.compute_fov(d.transparency(), (p.x, p.y), 7, algorithm=FOV_ALGO)
            self.visible = fov
            d.explored |= fov & ~d.duct
            self.seen_ducts = fov & ducts
            return
        self.seen_ducts = None
        radius = 4 if p.hidden_in else SIGHT
        fov = tcod.map.compute_fov(d.transparency(), (p.x, p.y), radius, light_walls=True, algorithm=FOV_ALGO)
        gx, gy = np.mgrid[0:w, 0:h]
        dist = np.hypot(gx - p.x, gy - p.y)
        if p.flashlight and p.battery > 0 and not p.hidden_in:
            fx, fy = p.facing
            norm = math.hypot(fx, fy) or 1
            with np.errstate(invalid="ignore", divide="ignore"):
                cosang = ((gx - p.x) * fx + (gy - p.y) * fy) / (dist * norm)
            beam = (cosang > 0.72) & (dist <= 11)
            self.flash = np.where(fov & beam, np.clip(1.1 - dist / 12, 0.25, 1.0), 0).astype(np.float32)
            self.flash = np.maximum(self.flash, np.where(fov & (dist <= 2.5), 0.45, 0).astype(np.float32))
        light = self.dynamic_light()
        self.visible = fov & ((light > 0.1) | (dist <= 1.5))
        d.explored |= self.visible

    def light_at_player(self) -> float:
        p = self.player
        light = self.dynamic_light()
        return float(light[p.x, p.y])

    def compute_visibility(self) -> float:
        """0 = invisible .. 1+ = lit up like a beacon."""
        p, d = self.player, self.deck
        if p.hidden_in:
            v = 0.0
        elif p.in_vent:
            v = 0.15
        else:
            v = min(1.0, float(self.deck.light_map(self.real_time, flicker=False)[p.x, p.y]) * 1.1)
            for fx, fy, deck, _ in self.flares:
                if deck == self.deck_letter and math.hypot(fx - p.x, fy - p.y) < 6:
                    v = max(v, 0.9)
            v = max(v, 0.08)
            if p.flashlight and p.battery > 0:
                v += 0.45
            if p.crouched:
                v *= 0.55
                if T.CROUCH_ONLY[d.tiles[p.x, p.y]]:
                    v *= 0.35                              # under a desk
                elif any(T.COVER[d.tiles[p.x + dx, p.y + dy]] for dx, dy in shipgen.DIRS4):
                    v *= 0.75
            if p.running:
                v *= 1.3
        p.visibility = round(v, 3)
        return v

    # ------------------------------------------------------------------ time
    def actors_on_deck(self) -> list:
        out = [a for a in self.deck.actors if a.alive]
        if self.alien.deck == self.deck_letter and self.alien.state != AWAY:
            out.append(self.alien)
        return out

    def advance(self, until: int) -> None:
        """Run every AI turn due before `until`, interleaved with once-a-second upkeep."""
        guard = 0
        while not self.dead and not self.ending:
            actors = self.actors_on_deck()
            due = min(actors, key=lambda a: a.next_act) if actors else None
            if due is None or due.next_act >= until:
                break
            self.env_to(due.next_act)
            if self.dead:
                return
            self.time = max(self.time, due.next_act)
            ai.act(self, due)
            guard += 1
            if guard > 5000:
                break
        self.env_to(until)
        self.time = max(self.time, until)

    def pass_time(self, ticks: int) -> None:
        """Let the world run while you're busy (terminals, hacking, cranking...)."""
        if self.dead or self.ending:
            return
        self.player.next_act = self.time + ticks
        self.advance(self.player.next_act)
        self.update_fov()

    def act(self, cost: int, noise: int = 0) -> None:
        """The player spent `cost` ticks making `noise`."""
        p = self.player
        p.last_noise = noise
        if noise:
            self.make_noise(p.x, p.y, noise, "you")
        self.compute_visibility()
        p.next_act = self.time + cost
        self.advance(p.next_act)
        self.update_fov()
        self.compute_visibility()
        p.running = False

    def env_to(self, t: int) -> None:
        while self.env_clock + TICKS <= t and not self.dead and not self.ending:
            self.env_clock += TICKS
            self.time = max(self.time, self.env_clock)
            self.second()

    def second(self) -> None:
        """Once per ship second: bodies, batteries, timers, sounds, the tracker, the director."""
        p, a = self.player, self.alien
        if p.holding_breath:
            p.breath -= 7
            if p.breath <= 0:
                p.breath, p.holding_breath = 0, False
                self.alert("You gasp for air!")
                self.make_noise(p.x, p.y, 7, "you")
        else:
            p.breath = min(100, p.breath + 5)
        if not p.running:
            p.stamina = min(100, p.stamina + (6 if p.crouched else 4))
        drain = (0.25 if p.flashlight else 0) + (0.12 if p.tracker_up else 0)
        if drain:
            p.battery = max(0.0, p.battery - drain)
            if p.battery <= 0 and (p.flashlight or p.tracker_up):
                p.flashlight = p.tracker_up = False
                self.alert("Battery dead. Flashlight and tracker shut off.", C.WARN)
        # thrown things
        for nm in list(self.noisemakers):
            if self.time >= nm[3]:
                self.noisemakers.remove(nm)
            elif nm[2] == self.deck_letter:
                self.make_noise(nm[0], nm[1], 16, "noisemaker")
        for f in list(self.flares):
            if self.time >= f[3]:
                self.flares.remove(f)
                self.deck.decals.pop((f[0], f[1]), None)
            elif f[2] == self.deck_letter and (self.time // TICKS) % 4 == 0:
                self.make_noise(f[0], f[1], 5, "flare")
        self.fires = [f for f in self.fires if self.time < f[3]]
        # the reactor
        left = self.countdown_left()
        if left is not None:
            if left <= 0:
                self.kill("You were still aboard when the reactor went critical.")
                return
            if left % 300 == 0 or (left <= 300 and left % 100 == 0):
                self.alert(f"SHIP VOICE: \"Reactor overload in {left // TICKS} seconds.\"", C.ALARM)
        # the Remnant: arrival, director
        if a.state == AWAY and self.time >= a.arrive_at and a.deck == self.deck_letter:
            ai.arrive(self)
        ai.director(self)
        self.update_pings()
        self.sound_cues()

    # ------------------------------------------------------------------ sound
    def make_noise(self, x: int, y: int, loud: int, source: str) -> None:
        """Spread a sound across the deck; whoever is close enough *by sound path* hears it."""
        self.ripples.append([x, y, loud, self.real_time, self.deck_letter, source])
        a = self.alien
        if source == "remnant" or a.deck != self.deck_letter or a.state in (AWAY, RETREAT):
            return
        reach = loud * ai.HEARING[self.difficulty]
        if math.hypot(a.x - x, a.y - y) > reach * 1.5 + 2:
            return
        dist = self.deck.sound_distance((x, y), int(reach) + 2)
        heard = dist[a.x, a.y]
        if a.layer == 1:
            heard = min(heard, int(math.hypot(a.x - x, a.y - y) * 1.2))   # ducts carry sound
        if heard <= reach:
            ai.hear(self, (x, y), loud, source)

    def sound_cues(self) -> None:
        """Tell the player what they hear - with a direction, never a position."""
        a, p = self.alien, self.player
        if a.deck != self.deck_letter or a.state == AWAY or self.time - self.last_sound_cue < 80:
            return
        d = math.hypot(a.x - p.x, a.y - p.y)
        if d > 16 or self.visible[a.x, a.y]:
            return
        where = self.direction(a.x, a.y)
        if a.layer == 1:
            text = self.rng.choice(["Something heavy shifts in the vents", "Metal flexes in the ducts",
                                    "A slow scraping crawls through the ducts"])
        else:
            text = self.rng.choice(["Heavy footfalls", "A wet clicking hiss", "Something breathes",
                                    "Claws tick on the plating"])
        self.say(f"{text} - {where}{' - close' if d < 8 else ''}.", C.MSG_SOUND)
        self.last_sound_cue = self.time
        if d < 9:
            self.alerts += 1

    def update_pings(self) -> None:
        p = self.player
        self.pings = []
        if not (p.tracker_up and p.battery > 0):
            return
        movers = [(d.x, d.y, 0, "drone") for d in self.deck.actors if d.alive and d.moved]
        a = self.alien
        if a.deck == self.deck_letter and a.state != AWAY and a.moved:
            movers.append((a.x, a.y, a.layer, "remnant"))
        for x, y, layer, kind in movers:
            if math.hypot(x - p.x, y - p.y) <= TRACKER_RANGE:
                self.pings.append((x, y, layer, kind))
        for d in self.deck.actors:
            d.moved = False
        a.moved = False
        if self.pings:
            near = min(math.hypot(x - p.x, y - p.y) for x, y, _, _ in self.pings)
            self.sfx("tracker_ping_close" if near < 7 else "tracker_ping")
            if near < 7:
                self.make_noise(p.x, p.y, 2, "tracker")   # the chirp carries

    def sfx(self, name: str, x: int | None = None, y: int | None = None) -> None:
        """Queue a sound effect (audio.py plays it). With x, y it's placed on the deck: panned
        and faded by its distance from you."""
        self.__dict__.setdefault("fx", []).append((name, x, y, self.deck_letter))

    # ------------------------------------------------------------------ dying, winning
    def kill(self, cause: str) -> None:
        if self.dead or self.ending:
            return
        self.dead = cause
        self.shake = 0.6
        self.player.alive = False
        self.stats["deaths"] += 1
        self.requests.append(("death",))

    def hurt(self, dmg: int, cause: str) -> None:
        p = self.player
        p.hp -= dmg
        self.alert(f"{cause} ({dmg} damage)")
        if p.hp <= 0:
            p.hp = 0
            self.kill(cause)

    # ------------------------------------------------------------------ player actions
    def toggle_stance(self) -> None:
        p = self.player
        if p.in_vent or p.hidden_in:
            return
        if p.stance == "sneak" and T.CROUCH_ONLY[self.deck.tiles[p.x, p.y]]:
            self.say("Not enough headroom to stand here.", C.WARN)
            return
        p.stance = "walk" if p.stance == "sneak" else "sneak"
        self.say("You crouch low." if p.crouched else "You stand up.", C.MSG_SYSTEM)
        self.act(4, 0)

    def toggle_flashlight(self) -> None:
        p = self.player
        if p.battery <= 0:
            self.say("The flashlight's battery is flat.", C.WARN)
            return
        p.flashlight = not p.flashlight
        self.sfx("flashlight_on" if p.flashlight else "flashlight_off")
        self.say("Flashlight on." if p.flashlight else "Flashlight off.", C.MSG_SYSTEM)
        self.update_fov()
        self.compute_visibility()

    def toggle_tracker(self) -> None:
        p = self.player
        if not p.has("tracker"):
            self.say("You don't have a motion tracker.", C.WARN)
            return
        if p.battery <= 0:
            self.say("The tracker is out of power.", C.WARN)
            return
        p.tracker_up = not p.tracker_up
        self.sfx("tracker_raise" if p.tracker_up else "toggle_off")
        self.say("Tracker raised." if p.tracker_up else "Tracker lowered.", C.MSG_SYSTEM)
        self.update_pings()

    def hold_breath(self) -> None:
        p = self.player
        if not p.hidden_in:
            self.say("You only need to hold your breath while hiding.", C.MSG_SYSTEM)
            return
        if p.breath < 15 and not p.holding_breath:
            self.say("You're still catching your breath.", C.WARN)
            return
        p.holding_breath = not p.holding_breath
        self.say("You hold your breath..." if p.holding_breath else "You breathe out, slowly.", C.MSG_SYSTEM)

    def wait(self) -> None:
        self.act(TICKS, 0)

    def move(self, dx: int, dy: int, run: bool = False) -> bool:
        """One step. Returns False if nothing happened (so auto-walk can stop)."""
        p, d = self.player, self.deck
        if self.dead or self.ending:
            return False
        if dx or dy:
            p.facing = (dx, dy)
        if p.hidden_in:
            return self.leave_locker(dx, dy)
        nx, ny = p.x + dx, p.y + dy
        if not d.in_bounds(nx, ny):
            return False
        if p.in_vent:
            if not d.duct[nx, ny] or d.vents_sealed():
                self.update_fov()
                return False
            p.x, p.y = nx, ny
            self.act(16, 2)
            return True
        door = d.door_at(nx, ny)
        if door and not door.is_open:
            return self.try_door(door)
        if d.actor_at(nx, ny):
            drone = d.actor_at(nx, ny)
            if p.has("baton"):
                return self.use_baton(drone)
            self.say(f"The {drone.name.split()[0]} blocks the way.", C.WARN)
            return False
        if self.alien.deck == self.deck_letter and self.alien.layer == 0 and (self.alien.x, self.alien.y) == (nx, ny) \
                and self.alien.state != AWAY:
            return False
        tile = d.tiles[nx, ny]
        if T.CROUCH_ONLY[tile] and not p.crouched:
            self.say("It's too low to walk under - crouch (⟨crouch⟩) to crawl beneath.", C.MSG_SYSTEM)
            return False
        if not T.WALKABLE[tile] and not T.CROUCH_ONLY[tile]:
            self.bump_describe(nx, ny)
            return False
        if dx and dy and not (d.walkable(p.x + dx, p.y) or d.walkable(p.x, p.y + dy)):
            return False                                   # no squeezing between corners
        mode = "sneak" if p.crouched else "walk"
        if run and not p.crouched and p.stamina >= 6:
            mode = "run"
            p.running = True
            p.stamina -= 6
        elif run and p.stamina < 6:
            self.say("You're too winded to run.", C.WARN)
        p.x, p.y = nx, ny
        self.stats["steps"] += 1
        self.pick_up_here()
        self.check_room_entry()
        self.act(MOVE_COST[mode], MOVE_NOISE[mode] + (2 if tile == T.RESIN else 0))
        return True

    def check_room_entry(self) -> None:
        p, d = self.player, self.deck
        rid = int(d.room_id[p.x, p.y])
        seen = self.flags.setdefault("seen_rooms", set())
        if (self.deck_letter, rid) not in seen:
            seen.add((self.deck_letter, rid))
            room = next((r for r in d.rooms if r.id == rid), None)
            if room is not None:
                line = derelict.pick(derelict.ROOMS.get(room.kind, []), self.deck_letter, rid, room.kind)
                if line:
                    self.say(line, C.MSG_SYSTEM)
        if self.deck_letter == "B" and rid != self.start_room and not self.flags["left_start"]:
            self.flags["left_start"] = True
            where = getattr(self, "start_name", "Quarantine Observation").lower()
            self.say(f"You're out of {where}. Find a way to arm the self-destruct - and a way off.",
                     C.MSG_STORY)

    def pick_up_here(self) -> None:
        p, d = self.player, self.deck
        for item in d.item_at(p.x, p.y):
            d.items.remove(item)
            self.gain(item.kind, item.qty)

    def gain(self, kind: str, qty: int) -> None:
        p = self.player
        if kind == "fuel" and p.has("flamer"):
            p.fuel = min(100, p.fuel + 30 * qty)
            self.say(f"Fuel canister: flamethrower at {p.fuel}%.", C.MSG_ITEM)
            return
        p.add(kind, qty)
        if kind == "flamer":
            fuel = p.inventory.pop("fuel", 0)
            p.fuel = min(100, 40 + 30 * fuel)
        d = ITEMS[kind]
        self.sfx("pickup")
        self.say(f"Picked up: {d.name}{'' if qty == 1 else f' x{qty}'}.", C.MSG_ITEM)
        if kind == "splicer":
            self.say("The splicer hums. You can hack lockdown doors and terminals now.", C.MSG_GOOD)
        elif kind == "tracker":
            self.say("Motion tracker acquired. T raises it.", C.MSG_GOOD)

    # ------------------------------------------------------------------ doors
    def try_door(self, door: Door) -> bool:
        d, p = self.deck, self.player
        if not d.door_blocked(door):
            d.set_door(door, True)
            self.sfx("door_open", door.x, door.y)
            self.say(f"The {door.label} door slides open.", C.MSG_SYSTEM)
            self.act(10, 2 if p.crouched else 4)
            return True
        if door.lock == "lockdown":
            if p.has("splicer"):
                self.requests.append(("hack", door))
            else:
                self.sfx("door_locked", door.x, door.y)
                self.say("LOCKDOWN. The panel wants an override - or a splicer.", C.WARN)
            return False
        if door.lock in ("amber", "red"):
            card = f"{door.lock}_card"
            if p.has(card):
                door.released = True
                d.set_door(door, True)
                self.sfx("keypad_ok", door.x, door.y)
                self.sfx("door_open", door.x, door.y)
                self.say(f"You swipe the {ITEMS[card].name}. The {door.label} door opens.", C.MSG_GOOD)
                self.act(10, 3)
                return True
            self.sfx("access_denied", door.x, door.y)
            self.say(f"{door.label}: {door.lock.upper()} clearance required.", C.WARN)
            return False
        if door.lock == "keypad":
            self.requests.append(("keypad", door))
            return False
        return False

    def close_door(self) -> bool:
        p, d = self.player, self.deck
        doors = [d.door_at(p.x + dx, p.y + dy) for dx, dy in shipgen.DIRS8]
        wrecked = any(x and x.broken for x in doors)
        doors = [x for x in doors if x and x.is_open and not x.broken and not d.actor_at(x.x, x.y)
                 and (x.x, x.y) != (self.alien.x, self.alien.y)]
        if not doors:
            self.say("That door is wrecked. It won't close." if wrecked else
                     "There's no open door next to you.", C.MSG_SYSTEM)
            return False
        fx, fy = p.x + p.facing[0], p.y + p.facing[1]
        door = next((x for x in doors if (x.x, x.y) == (fx, fy)), doors[0])
        d.set_door(door, False)
        door.barred = True                              # now it has to be battered down
        self.sfx("door_close", door.x, door.y)
        self.say(f"You close the {door.label} door.", C.MSG_SYSTEM)
        self.act(8, 2 if p.crouched else 4)
        return True

    def unlock(self, door: Door, how: str) -> None:
        door.released = True
        self.deck.set_door(door, True)
        self.sfx("door_open", door.x, door.y)
        self.say(f"{door.label}: {how}.", C.MSG_GOOD)

    # ------------------------------------------------------------------ interaction
    def interact_targets(self) -> list[tuple[int, int]]:
        p, d = self.player, self.deck
        out = []
        for dx, dy in ((0, 0),) + shipgen.DIRS8:
            x, y = p.x + dx, p.y + dy
            if not d.in_bounds(x, y):
                continue
            if (x, y) in d.features or (x, y) in d.terminals or (x, y) in d.lifts \
                    or d.tiles[x, y] in (T.LOCKER, T.VENT, T.MEDSTATION, T.VENDING) or d.container_at(x, y) \
                    or (d.door_at(x, y) and dx | dy):
                out.append((x, y))
        fx, fy = p.x + p.facing[0], p.y + p.facing[1]
        out.sort(key=lambda c: (c != (p.x, p.y) or d.tiles[c] != T.VENT, c != (fx, fy),
                                d.door_at(*c) is not None))
        return out

    def interact(self, at: tuple[int, int] | None = None) -> bool:
        p, d = self.player, self.deck
        if self.dead or self.ending:
            return False
        if p.hidden_in:
            return self.leave_locker(0, 0)
        if p.in_vent:
            if (p.x, p.y) in d.vents:
                return self.exit_vent()
            self.say("You need a grate to climb out.", C.MSG_SYSTEM)
            return False
        if at is None:
            targets = self.interact_targets()
            if not targets:
                self.say("Nothing to use here.", C.MSG_SYSTEM)
                return False
            at = targets[0]
        x, y = at
        if max(abs(x - p.x), abs(y - p.y)) > 1:
            return False
        if (x, y) != (p.x, p.y):
            p.facing = (x - p.x, y - p.y)
        tile = d.tiles[x, y]
        box = d.container_at(x, y)
        if box:
            return self.search(box)
        door = d.door_at(x, y)
        if door:
            if door.broken:
                self.say("The door is wrecked. It won't close.", C.MSG_SYSTEM)
                return False
            if door.is_open:
                return self.close_door()
            return self.try_door(door)
        if tile == T.VENT and (x, y) == (p.x, p.y):
            return self.enter_vent()
        if tile == T.VENT:
            self.say("Stand on the grate to climb in.", C.MSG_SYSTEM)
            return False
        if tile == T.LOCKER:
            return self.enter_locker(x, y)
        if (x, y) in d.terminals:
            self.requests.append(("terminal", (x, y)))
            return True
        if (x, y) in d.lifts:
            self.requests.append(("lift", (x, y)))
            return True
        if tile == T.MEDSTATION:
            return self.use_medstation(x, y)
        if tile == T.VENDING:
            return self.use_vending(x, y)
        feat = d.features.get((x, y))
        if feat is None:
            return False
        kind = feat["kind"]
        if kind == "save":
            self.requests.append(("save",))
        elif kind == "junction":
            self.requests.append(("rewire",))
        elif kind == "conduit":
            if d.breaker_ok:
                self.say("The conduit hums - the breaker is live.", C.MSG_SYSTEM)
            else:
                self.requests.append(("conduit",))
        elif kind == "interlock":
            if feat["open"]:
                self.say("This interlock is already released.", C.MSG_SYSTEM)
            else:
                self.requests.append(("crank", (x, y)))
        elif kind == "reactor":
            return self.reactor()
        elif kind == "clamps":
            return self.clamps(feat)
        elif kind == "shuttle":
            return self.shuttle()
        return True

    def search(self, box: Container) -> bool:
        if box.searched and not box.contents:
            self.say(f"You've already searched the {box.name}.", C.MSG_SYSTEM)
            return False
        self.say(f"You search the {box.name}...", C.MSG_SYSTEM)
        for kind, qty in box.contents:
            self.gain(kind, qty)
        box.contents = []
        if box.note and self.note(*box.note):
            self.say(f"Datapad entry saved: \"{box.note[0]}\" (⟨datapads⟩ to read).", C.MSG_STORY)
        box.searched = True
        self.act(20, 2)
        return True

    def enter_locker(self, x: int, y: int) -> bool:
        p = self.player
        a = self.alien
        watched = (a.deck == self.deck_letter and a.state != AWAY and a.layer == 0
                   and ai.can_see(self, a, p.x, p.y) and self.compute_visibility() > 0.15)
        p.out_of = (p.x, p.y)
        p.hidden_in = (x, y)
        p.x, p.y = x, y
        p.flashlight = False
        a.saw_hide = watched
        self.stats["hidden"] += 1
        self.sfx("locker")
        self.say("You squeeze into the locker. ⟨breath⟩ to hold your breath, any move to get out.", C.MSG_SYSTEM)
        self.act(14, 2)
        return True

    def leave_locker(self, dx: int, dy: int) -> bool:
        p, d = self.player, self.deck
        cand = [(p.x + dx, p.y + dy)] if (dx or dy) else []
        cand += [p.out_of] if p.out_of else []
        cand += [(p.x + a, p.y + b) for a, b in shipgen.DIRS8]
        for x, y in cand:
            if d.walkable(x, y, True) and not d.actor_at(x, y) and d.tiles[x, y] != T.LOCKER \
                    and not (self.alien.layer == 0 and (self.alien.x, self.alien.y) == (x, y)):
                p.x, p.y = x, y
                p.hidden_in = None
                p.holding_breath = False
                self.sfx("locker")
                self.say("You ease the locker open and step out.", C.MSG_SYSTEM)
                self.act(12, 3)
                return True
        return False

    def enter_vent(self) -> bool:
        p, d = self.player, self.deck
        if d.vents_sealed():
            self.say("The vent seals are powered. The grate won't budge.", C.WARN)
            return False
        p.in_vent = True
        p.flashlight = False
        p.stance = "sneak"
        self.sfx("vent_crawl")
        self.say("You pull the grate aside and haul yourself into the crawlspace.", C.MSG_SYSTEM)
        self.act(20, 3)
        return True

    def exit_vent(self) -> bool:
        p, d = self.player, self.deck
        if d.actor_at(p.x, p.y) or (self.alien.layer == 0 and (self.alien.x, self.alien.y) == (p.x, p.y)):
            self.say("Something's standing under the grate.", C.WARN)
            return False
        p.in_vent = False
        self.sfx("vent_crawl")
        self.say("You drop out of the vent.", C.MSG_SYSTEM)
        self.act(14, 4)
        return True

    def use_medstation(self, x: int, y: int) -> bool:
        key = (self.deck_letter, x, y)
        if key in self.flags["medstations"]:
            self.say("The med station's reservoir is empty.", C.MSG_SYSTEM)
            return False
        p = self.player
        if p.hp >= p.max_hp:
            self.say("You're not hurt.", C.MSG_SYSTEM)
            return False
        self.flags["medstations"].append(key)
        p.hp = p.max_hp
        self.say("The auto-medic hisses and staples you back together. Fully healed.", C.MSG_GOOD)
        self.act(40, 4)
        return True

    def reactor(self) -> bool:
        if self.flags["armed_at"] is not None:
            self.say("The overload is running. GET TO THE SHUTTLE.", C.ALARM)
            return False
        if not all(self.flags["interlocks"]):
            n = sum(self.flags["interlocks"])
            self.say(f"REACTOR CONTROL: override refused - {3 - n} coolant interlock(s) still seated.", C.WARN)
            return False
        self.requests.append(("keypad", "reactor"))
        return True

    def arm(self) -> None:
        self.flags["armed_at"] = self.time
        secs = COUNTDOWN[self.difficulty] // TICKS
        self.alert(f"SHIP VOICE: \"Reactor overload sequence initiated. {secs // 60}:{secs % 60:02d} to "
                   "detonation.\"", C.ALARM)
        self.say("Klaxons. Red light everywhere. Somewhere in the ship, something screams back.", C.MSG_STORY)
        self.sfx("klaxon")
        ai.enrage(self)

    def clamps(self, feat: dict) -> bool:
        p, d = self.player, self.deck
        if not feat["fuse"]:
            if p.take("fuse"):
                feat["fuse"] = True
                self.flags["fuse"] = True
                self.say("You seat the launch fuse. The panel blinks: AWAITING POWER.", C.MSG_GOOD)
                self.act(20, 4)
                return True
            self.say("The clamp panel's fuse socket is empty. You need a launch fuse.", C.WARN)
            return False
        if not d.powered("clamps"):
            self.say("Fuse seated. The clamps need power - reroute it at the junction.", C.WARN)
            return False
        self.say("LAUNCH CLAMPS: READY. The shuttle can launch.", C.MSG_GOOD)
        return True

    def clamps_ready(self) -> bool:
        c = self.ship.decks["C"]
        return self.flags["fuse"] and c.powered("clamps")

    def shuttle(self) -> bool:
        if not self.clamps_ready():
            self.say("The shuttle's launch clamps are locked: it needs a fuse at the clamp panel and power.",
                     C.WARN)
            return False
        self.requests.append(("launch",))
        return True

    def launch(self) -> None:
        self.ending = "destroyed" if self.flags["armed_at"] is not None else "fled"
        self.requests.append(("ending", self.ending))

    def crank_step(self, pos: tuple[int, int]) -> float:
        """One second of cranking an interlock. Returns progress 0..1."""
        feat = self.deck.features[pos]
        feat["progress"] = feat.get("progress", 0) + 1
        self.make_noise(pos[0], pos[1], 7, "interlock")
        self.sfx("hack_tick", pos[0], pos[1])
        self.pass_time(TICKS)
        if feat["progress"] >= 8 and not feat["open"]:
            feat["open"] = True
            self.flags["interlocks"][feat["id"]] = True
            n = sum(self.flags["interlocks"])
            self.sfx("breaker_on", pos[0], pos[1])
            self.say(f"The interlock shears open with a bang. ({n}/3 released)", C.MSG_GOOD)
            self.shake = 0.3
            self.make_noise(pos[0], pos[1], 12, "interlock")
        return min(1.0, feat["progress"] / 8)

    def change_deck(self, dest: str, lift_pos: tuple[int, int]) -> None:
        here = self.deck
        info = here.lifts.get(lift_pos)
        if info and info["needs"] and not (here.powered(info["needs"]) and here.breaker_ok):
            self.say("The cargo lift is dead. It needs the breaker restored AND power from the junction.", C.WARN)
            return
        old = self.deck_letter
        self.deck_letter = dest
        p = self.player
        p.x, p.y = self.deck.arrive[old]
        for a in self.deck.actors:
            a.next_act = max(a.next_act, self.time + self.rng.randint(5, 40))
            a.path = []
        self.visible = np.zeros((self.deck.w, self.deck.h), bool)
        self.sfx("lift")
        self.say(f"The lift grinds to Deck {dest}: {self.deck.name}.", C.MSG_STORY)
        ai.player_changed_deck(self, old)
        self.act(40, 6)

    def apply_terminal(self, action: str, arg: str) -> str:
        d = self.ship.decks.get(arg, self.deck)
        if action == "release":
            n = 0
            for door in d.doors.values():
                if door.lock == "lockdown" and not door.released and door.room != self.start_room:
                    door.released = True
                    n += 1
            d.dirty()
            return f"{n} lockdown door(s) released on Deck {d.letter}." if n else "No doors under lockdown."
        if action == "schematic":
            mapped = T.WALKABLE[d.tiles] | (d.tiles == T.DOOR_CLOSED) | ~T.WALKABLE[d.tiles] & (d.tiles != T.VOID)
            d.explored |= mapped & ~dilate_secret(d.secret)      # hidden rooms aren't on it
            return f"Deck {d.letter} schematic downloaded to your map (⟨map⟩)."
        return "Nothing happens."

    # ------------------------------------------------------------------ items
    def use_item(self, kind: str) -> bool:
        """Self-use items; throwables/aimed items go through the targeting screen."""
        p = self.player
        if not p.has(kind):
            return False
        d = ITEMS[kind]
        if d.use in ("throw",):
            self.requests.append(("target", kind))
            return True
        if kind == "flamer":
            self.requests.append(("target", kind))
            return True
        if kind == "baton":
            drones = [a for a in self.deck.actors if a.alive and max(abs(a.x - p.x), abs(a.y - p.y)) == 1]
            if not drones:
                self.say("Nothing in reach to jolt.", C.MSG_SYSTEM)
                return False
            return self.use_baton(drones[0])
        if kind == "medkit":
            if p.hp >= p.max_hp:
                self.say("You're not hurt.", C.MSG_SYSTEM)
                return False
            p.take(kind)
            p.hp = min(p.max_hp, p.hp + 45)
            self.sfx("trauma_kit")
            self.say("You tear open the trauma kit and patch yourself up.", C.MSG_GOOD)
            self.act(30, 2)
            return True
        if kind == "battery":
            p.take(kind)
            p.battery = min(100.0, p.battery + 50)
            self.sfx("toggle_on")
            self.say(f"Power cell swapped in. Battery {p.battery:.0f}%.", C.MSG_GOOD)
            self.act(8, 1)
            return True
        if kind == "fuel":
            if not p.has("flamer"):
                self.say("You've nothing to put fuel in. Yet.", C.MSG_SYSTEM)
                return False
            p.take(kind)
            p.fuel = min(100, p.fuel + 30)
            self.act(8, 1)
            return True
        self.say(f"You can't use the {d.name} like that.", C.MSG_SYSTEM)
        return False

    def throw_path(self, tx: int, ty: int, rng: int = 9) -> tuple[int, int]:
        """tcod: Bresenham line from you to the target; the item stops at the first obstacle."""
        p, d = self.player, self.deck
        last = (p.x, p.y)
        for x, y in tcod.los.bresenham((p.x, p.y), (tx, ty)).tolist()[1:]:
            if not d.in_bounds(x, y) or not T.TRANSPARENT[d.tiles[x, y]] \
                    or max(abs(x - p.x), abs(y - p.y)) > rng:
                break
            last = (x, y)
            if not T.WALKABLE[d.tiles[x, y]] and not T.CROUCH_ONLY[d.tiles[x, y]]:
                break
        return last

    def throw(self, kind: str, tx: int, ty: int) -> bool:
        p, d = self.player, self.deck
        if not p.take(kind):
            return False
        x, y = self.throw_path(tx, ty)
        p.facing = (int(np.sign(tx - p.x)), int(np.sign(ty - p.y)))
        if kind == "noisemaker":
            self.noisemakers.append([x, y, self.deck_letter, self.time + 60])
            self.sfx("noisemaker", x, y)
            self.say("The noisemaker clatters away and starts to SHRIEK.", C.MSG_ITEM)
            self.make_noise(x, y, 16, "noisemaker")
        elif kind == "flare":
            self.flares.append([x, y, self.deck_letter, self.time + 700])
            d.decals[(x, y)] = ("¡", (255, 120, 80))
            self.sfx("flare", x, y)
            self.say("The flare sputters into hot red light.", C.MSG_ITEM)
            self.make_noise(x, y, 6, "flare")
            d.dirty()
        elif kind == "emp":
            n = 0
            for a in d.actors:
                if a.alive and math.hypot(a.x - x, a.y - y) <= 4.5:
                    a.stunned_until = self.time + 400
                    a.state, a.path = "patrol", []
                    n += 1
            self.say(f"The EMP charge pops with a blue crack.{' Custodians drop!' if n else ''}", C.MSG_ITEM)
            self.make_noise(x, y, 8, "emp")
            self.sfx("emp", x, y)
            if n:
                self.sfx("custodian_shutdown", x, y)
        self.act(10, 2)
        return True

    def flame(self, tx: int, ty: int) -> bool:
        """A flamethrower burst towards (tx, ty): a short cone. Fire is the one thing it fears."""
        p, d = self.player, self.deck
        if p.fuel < 20:
            self.sfx("flashlight_off")
            self.say("*click* - the flamethrower's dry.", C.WARN)
            return False
        p.fuel -= 20
        dx, dy = tx - p.x, ty - p.y
        n = math.hypot(dx, dy) or 1
        dx, dy = dx / n, dy / n
        p.facing = (int(round(dx)), int(round(dy)))
        trans = d.transparency()
        fov = tcod.map.compute_fov(trans, (p.x, p.y), 6, algorithm=FOV_ALGO)
        hit = set()
        for x in range(p.x - 6, p.x + 7):
            for y in range(p.y - 6, p.y + 7):
                if not d.in_bounds(x, y) or not fov[x, y] or (x, y) == (p.x, p.y):
                    continue
                vx, vy = x - p.x, y - p.y
                dist = math.hypot(vx, vy)
                if dist <= 5.5 and (vx * dx + vy * dy) / dist > 0.8:
                    hit.add((x, y))
                    if T.WALKABLE[d.tiles[x, y]]:
                        self.fires.append([x, y, self.deck_letter, self.time + self.rng.randint(20, 50)])
        a = self.alien
        if a.deck == self.deck_letter and a.layer == 0 and (a.x, a.y) in hit:
            ai.scare(self)
        for drone in d.actors:
            if drone.alive and (drone.x, drone.y) in hit:
                drone.hp -= 40
                if drone.hp <= 0:
                    drone.alive = False
                    self.say(f"The {drone.name} melts down in a shower of sparks.", C.MSG_GOOD)
        self.sfx("flamethrower")
        self.say("WHOOMPH - a tongue of fire rolls down the corridor.", C.MSG_ITEM)
        self.act(12, 12)
        return True

    def use_baton(self, drone: Drone) -> bool:
        p = self.player
        if p.battery < 25:
            self.sfx("toggle_off")
            self.say("The baton fizzles - not enough charge.", C.WARN)
            return False
        p.battery -= 25
        drone.stunned_until = self.time + 300
        self.sfx("stun_baton")
        self.sfx("custodian_shutdown", drone.x, drone.y)
        drone.state, drone.path = "patrol", []
        self.say(f"You jam the baton into {drone.name}. It locks up, twitching.", C.MSG_GOOD)
        self.act(10, 5)
        return True

    # ------------------------------------------------------------------ objectives
    def objectives(self) -> list[tuple[str, bool]]:
        f = self.flags
        return [
            (f"Escape {getattr(self, 'start_name', 'Quarantine Observation')}", f["left_start"]),
            ("Find the captain's self-destruct override code", f["override"]),
            ("Restore Deck B's breaker and power the cargo lift", f["breaker"] and self.ship.decks["B"].powered("lift")),
            (f"Release the coolant interlocks ({sum(f['interlocks'])}/3)", all(f["interlocks"])),
            ("Arm the reactor overload at reactor control", f["armed_at"] is not None),
            ("Fuse and power the shuttle's launch clamps", self.clamps_ready()),
            ("Escape on the shuttle NARROW MERCY", self.ending is not None),
        ]

    def hint(self) -> str:
        p, f = self.player, self.flags
        if not p.has("splicer"):
            return (f"Search the body in {getattr(self, 'start_name', 'Quarantine Observation')} "
                    "(stand next to it, press ⟨interact⟩).")
        if not f["left_start"]:
            return "Hack the lockdown door: walk into it with the splicer."
        if not p.has("amber_card") and not p.has("red_card"):
            return "Find an amber keycard. The lab director's office on Deck B?"
        if not p.has("red_card"):
            return "Command keycards are kept in the Security Office (amber door, Deck B)."
        if not f["override"]:
            return "Take the fore lift to Deck A. The captain's quarters (red door) hold the override."
        b = self.ship.decks["B"]
        if not (f["breaker"] and b.powered("lift")):
            if not f["breaker"]:
                return "Restore Deck B's main breaker in the Breaker Room (lockdown door)."
            return "Reroute power to the Cargo Lift at Deck B's junction (Φ)."
        if not all(f["interlocks"]):
            return "Deck C: crank open the coolant interlocks Alpha, Beta (keypad) and Gamma (amber)."
        if f["armed_at"] is None and not self.clamps_ready():
            return "Prep your escape first: launch fuse (Parts Cage) + clamp power at the junction."
        if f["armed_at"] is None:
            return "Reactor Control (red door, Deck C): enter the override code."
        if not self.clamps_ready():
            return "The fuse and clamp power! Then the shuttle - hurry!"
        return "RUN. The shuttle bay, aft of Deck C."

    # ------------------------------------------------------------------ describing things
    VENDING_STOCK = 2           # snacks per machine
    VENDING_HEAL = 15

    def use_vending(self, x: int, y: int) -> bool:
        """A little health, a lot of noise. Each machine has a couple of things left in it."""
        p, key = self.player, (self.deck_letter, x, y)
        used = self.flags.setdefault("vending", {})
        n = used.get(key, 0)
        if n >= self.VENDING_STOCK:
            self.say(derelict.pick(derelict.VENDING_EMPTY, *key), C.MSG_SYSTEM)
            return False
        if p.hp >= p.max_hp:
            self.say("You're not hurt. Not worth the noise.", C.MSG_SYSTEM)
            return False
        used[key] = n + 1
        gain = min(self.VENDING_HEAL, p.max_hp - p.hp)
        p.hp += gain
        self.sfx("pickup", x, y)
        self.say(derelict.pick(derelict.VENDING_EAT, *key, n) + f" (+{gain} health)", C.MSG_GOOD)
        self.act(25, 6)                               # the clunk carries
        return True

    def flavor(self, x: int, y: int) -> str:
        """What the thing at (x, y) looks like now (derelict.py), plus its gameplay hint."""
        d, key = self.deck, (self.deck_letter, x, y)
        drone = d.actor_at(x, y)
        if drone and self.visible[x, y]:
            return derelict.pick(derelict.CUSTODIAN, drone.name)
        box = d.container_at(x, y)
        if box is not None and box.body:
            return derelict.pick(derelict.BODY, *key)
        tid = int(d.tiles[x, y])
        text = derelict.pick(derelict.TILES.get(T.name(tid), []), *key)
        hint = T.DESCRIPTIONS.get(tid) or ""
        return " ".join(s for s in (text, hint) if s)

    def bump_describe(self, x: int, y: int) -> None:
        """Walking into furniture describes it - once, until you bump into something else."""
        tid = int(self.deck.tiles[x, y])
        if tid in (T.WALL, T.HULL, T.VOID, T.TANKAGE, T.MACHINERY):
            return                       # plain walls would spam the log while you steer
        key = (self.deck_letter, x, y)
        if getattr(self, "last_bump", None) == key:
            return
        self.last_bump = key
        text = self.flavor(x, y)
        if text:
            self.say(text, C.MSG_SYSTEM)

    def describe(self, x: int, y: int) -> list[str]:
        d, p = self.deck, self.player
        if not d.in_bounds(x, y):
            return []
        if not d.explored[x, y] and not self.visible[x, y]:
            return ["unexplored"]
        out = []
        vis = self.visible[x, y]
        if (x, y) == (p.x, p.y):
            out.append("you" + (" (hiding)" if p.hidden_in else " (in the vents)" if p.in_vent else ""))
        a = self.alien
        if vis and a.deck == self.deck_letter and a.layer == 0 and (a.x, a.y) == (x, y) and a.state != AWAY:
            out.append("THE REMNANT")
        drone = d.actor_at(x, y)
        if vis and drone:
            out.append(drone.name + (" (stunned)" if drone.stunned_until > self.time else
                                     " (hostile)" if drone.state == "hostile" else ""))
        if vis:
            for item in d.item_at(x, y):
                out.append(ITEMS[item.kind].name)
        box = d.container_at(x, y)
        if box:
            out.append(box.name + (" (searched)" if box.searched else ""))
        door = d.door_at(x, y)
        if door:
            lock = "" if not door.locked else {"lockdown": " - LOCKDOWN", "amber": " - AMBER",
                                                "red": " - RED", "keypad": " - KEYPAD"}[door.lock]
            if door.lock == "lockdown" and door.locked and not d.door_locks_on():
                lock = " - lock unpowered"
            out.append(f"{door.label} door{lock}")
        elif (x, y) in d.terminals:
            out.append(d.terminals[(x, y)].name.lower())
        else:
            out.append(T.name(d.tiles[x, y]))
        if d.duct[x, y] and p.in_vent:
            out.append("duct")
        return out
