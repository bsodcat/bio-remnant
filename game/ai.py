"""The Remnant, the director that steers it, and the custodian drones.

THE REMNANT has moods (entities.ROAM ... AWAY):

    ROAM         wander between rooms, often through the ducts; the director biases where
    INVESTIGATE  heard something: go there fast, look around, then search nearby
    HUNT         saw you: chase. Adjacent and you're not hidden = you're dead
    SEARCH       lost you: walk the last-known spot, check lockers, sniff around
    RETREAT      burned: bolt into the ducts and stay away for a while
    AWAY         on another deck; it follows you a while after you take a lift

It moves on world.Deck.alien_graph(), a two-layer tcod CustomGraph (deck + ducts), so the
pathfinder decides when dropping into a vent is the quicker way.

THE DIRECTOR keeps pressure on: `menace` builds while the Remnant is far from you and, once
high, its next roam target is picked near you. It never teleports onto you and it never
knows exactly where you are unless it sees or hears you.

CUSTODIANS patrol waypoints. If one sees you it turns hostile, follows, hits hard, and
talks loudly - which brings the Remnant.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
import tcod.los

from . import colors as C
from . import lore
from . import tiles as T
from .entities import AWAY, HUNT, INVESTIGATE, RETREAT, ROAM, SEARCH, Alien, Drone

if TYPE_CHECKING:
    from .engine import Engine

HEARING = {"Survivor": 0.85, "Hardened": 1.05, "Nightmare": 1.3}
SPOTTING = {"Survivor": 0.75, "Hardened": 1.0, "Nightmare": 1.35}
SPEED = {ROAM: 12, INVESTIGATE: 9, HUNT: 7, SEARCH: 11, RETREAT: 6}
MENACE_TRIGGER = {"Survivor": 70, "Hardened": 45, "Nightmare": 25}
FOLLOW_DELAY = {"Survivor": (700, 1200), "Hardened": (400, 800), "Nightmare": (200, 450)}
SIGHT_RANGE = 14
# a door you shut: blows to break it, one every BLOW_TICKS (10 ticks = 1 s): 12 / 9 / 6 seconds
DOOR_BLOWS = {"Survivor": 8, "Hardened": 6, "Nightmare": 4}
BLOW_TICKS = 15
DOOR_EARSHOT = 30
# burned: how long it stays away (ticks, 10 = 1 s), and how close you can get to its
# hiding vent before it slinks off to whichever vent is now farthest from you
RETREAT_TIME = (1400, 2000)
RETREAT_KEEP = 20


# ---------------------------------------------------------------------- shared helpers

def can_see(engine: "Engine", who, x: int, y: int, rng: int = SIGHT_RANGE) -> bool:
    """tcod: line of sight by Bresenham - every cell between must be transparent."""
    d = engine.deck
    if math.hypot(who.x - x, who.y - y) > rng:
        return False
    trans = T.TRANSPARENT
    for cx, cy in tcod.los.bresenham((who.x, who.y), (x, y)).tolist()[1:-1]:
        if not trans[d.tiles[cx, cy]]:
            return False
    return True


def random_floor(engine: "Engine", near: tuple[int, int] | None = None, r: int = 12):
    d, rng = engine.deck, engine.rng
    walk = T.WALKABLE[d.tiles]
    for _ in range(80):
        if near:
            x = near[0] + rng.randint(-r, r)
            y = near[1] + rng.randint(-r, r)
        else:
            x, y = rng.randrange(d.w), rng.randrange(d.h)
        if d.in_bounds(x, y) and walk[x, y]:
            door = d.door_at(x, y)
            if door and d.door_blocked(door):
                continue
            rid = int(d.room_id[x, y])
            if rid >= 0 and d.rooms[rid].lock != "none" and any(
                    d.door_blocked(d.doors[p]) for p in d.rooms[rid].doors):
                continue
            return (x, y)
    return None


def player_node(engine: "Engine") -> tuple[int, int, int]:
    p = engine.player
    return (1 if p.in_vent else 0, p.x, p.y)


# ---------------------------------------------------------------------- the Remnant

def arrive(engine: "Engine") -> None:
    """Drop into the player's deck through a vent well away from them."""
    a, p, d = engine.alien, engine.player, engine.deck
    vents = sorted(d.vents, key=lambda v: -math.hypot(v[0] - p.x, v[1] - p.y))
    far = [v for v in vents if math.hypot(v[0] - p.x, v[1] - p.y) > 25] or vents[:3]
    x, y = engine.rng.choice(far[: max(1, len(far) // 2)])
    a.x, a.y, a.layer = x, y, 1
    a.state, a.path, a.target, a.suspicion = ROAM, [], None, 0.0
    a.next_act = engine.time + 5
    a.menace = 20
    if engine.stats["seen"] == 0 and engine.deck_letter == "B" and not engine.flags.get("arrived_once"):
        engine.alert("Above you, something heavy slides through the ducts. The ceiling flexes.", C.MSG_SOUND)
    else:
        engine.alert("Somewhere on this deck, a vent grate clangs.", C.MSG_SOUND)
    engine.flags["arrived_once"] = True


def player_changed_deck(engine: "Engine", old: str) -> None:
    """The Remnant follows - in its own time."""
    a = engine.alien
    lo, hi = FOLLOW_DELAY[engine.difficulty]
    if engine.flags["armed_at"] is not None:
        lo, hi = lo // 3, hi // 3
    if a.state == AWAY and a.deck == engine.deck_letter:
        return
    a.state = AWAY
    a.deck = engine.deck_letter
    a.arrive_at = engine.time + engine.rng.randint(lo, hi)
    a.path, a.target = [], None


def enrage(engine: "Engine") -> None:
    a = engine.alien
    a.menace = 999
    if a.state == RETREAT:
        a.until = engine.time + 100


def scare(engine: "Engine") -> None:
    """Fire! It shrieks and bolts for the ducts."""
    a = engine.alien
    a.state, a.path, a.target = RETREAT, [], None
    a.until = engine.time + engine.rng.randint(*RETREAT_TIME)
    a.suspicion = 0
    a.next_act = engine.time + 3
    engine.alert("The Remnant SHRIEKS and recoils from the flames!", C.MSG_ALERT)


def hear(engine: "Engine", pos: tuple[int, int], loud: int, source: str) -> None:
    a = engine.alien
    if a.state in (HUNT, RETREAT, AWAY):
        if a.state == HUNT:
            a.last_known = pos
        return
    a.heard_at = engine.time
    if a.state == INVESTIGATE and a.target and loud < 6 and engine.rng.random() < 0.6:
        return
    a.state = INVESTIGATE
    a.target = (0, *pos)
    a.path = []
    a.linger = 0
    a.until = engine.time + 600
    a.search_spots = []


def set_hunt(engine: "Engine", a: Alien) -> None:
    p = engine.player
    if a.state != HUNT:
        engine.stats["seen"] += 1
        engine.alert("IT SEES YOU. RUN.", C.ALARM)
        engine.shake = 0.5
        engine.make_noise(a.x, a.y, 4, "remnant")
        a.linger = 1                                   # a beat of reaction time
    a.state = HUNT
    a.last_known = (p.x, p.y)
    a.until = engine.time + 60
    a.suspicion = 100


def perceive(engine: "Engine", a: Alien) -> bool:
    """Look for the player. Returns True if it can currently see them."""
    p = engine.player
    if not p.alive:
        return False
    if p.hidden_in:
        return False
    d = math.hypot(a.x - p.x, a.y - p.y)
    if p.in_vent and a.layer == 1:
        if d <= 5:
            set_hunt(engine, a)
            return True
        return False
    if p.in_vent != (a.layer == 1):
        return False
    if d > SIGHT_RANGE or not can_see(engine, a, p.x, p.y):
        return False
    vis = engine.compute_visibility()
    if d <= 2.5:
        vis = max(vis, 0.35 if p.crouched else 0.7)
    score = vis * max(0.0, 1.0 - d / (SIGHT_RANGE + 1)) * SPOTTING[engine.difficulty]
    if score <= 0.04:
        return False
    a.suspicion += score * 70
    if a.suspicion >= 100 or score > 0.55:
        set_hunt(engine, a)
        return True
    if a.suspicion > 35 and a.state not in (HUNT, INVESTIGATE):
        a.state, a.target, a.path, a.linger = INVESTIGATE, (0, p.x, p.y), [], 0
        a.until = engine.time + 400
        engine.alert("Something turns toward you...", C.MSG_SOUND)
    return False


def step_along(engine: "Engine", a: Alien) -> bool:
    """Move one node along a.path (repathing to a.target if needed). Returns False if stuck."""
    d = engine.deck
    if a.target is None:
        return False
    if not a.path or a.path[-1] != a.target:
        a.path = d.alien_path((a.layer, a.x, a.y), a.target)
        if not a.path:
            return False
    layer, x, y = a.path[0]
    if layer == 0:
        if d.actor_at(x, y):
            return False                               # wait for the drone to move
        door = d.door_at(x, y)
        if door and not door.is_open:
            if d.door_blocked(door):
                a.path = []
                return False
            if door.barred:
                batter(engine, a, door)
                return True
            d.set_door(door, True)                     # it shoulders doors open
            engine.make_noise(x, y, 5, "remnant")
            return True
    a.path.pop(0)
    if (layer != a.layer) and engine.visible[a.x, a.y]:
        engine.alert("It slithers " + ("up into a vent." if layer == 1 else "out of a vent!"), C.MSG_ALERT)
    elif layer != a.layer and math.hypot(x - engine.player.x, y - engine.player.y) < 12:
        engine.say("A vent grate clatters nearby - " + engine.direction(x, y) + ".", C.MSG_SOUND)
    a.layer, a.x, a.y = layer, x, y
    a.moved = True
    return True


def kill_check(engine: "Engine", a: Alien) -> bool:
    """Adjacent to the player. Hunting, that's the end; otherwise it notices you first (one
    beat to react), unless you're crouched in deep shadow and it brushes right past."""
    p = engine.player
    if a.layer != (1 if p.in_vent else 0):
        return False
    if max(abs(a.x - p.x), abs(a.y - p.y)) > 1:
        return False
    if p.hidden_in:
        if a.saw_hide:
            engine.kill("It watched you hide. It tore the locker open.")
            return True
        return False
    if a.state != HUNT:
        if p.crouched and not p.in_vent and engine.compute_visibility() < 0.1 and engine.rng.random() < 0.6:
            return False
        set_hunt(engine, a)
        return False
    engine.kill("The Remnant caught you." if not p.in_vent else "It caught you in the vents.")
    return True


def check_locker(engine: "Engine", a: Alien, locker: tuple[int, int]) -> bool:
    p = engine.player
    if p.hidden_in != locker:
        return False
    if p.holding_breath and p.breath > 0:
        engine.alert("It presses against the locker vents, breathing... and moves on.", C.MSG_SOUND)
        return False
    chance = {"Survivor": 0.45, "Hardened": 0.7, "Nightmare": 0.9}[engine.difficulty]
    if engine.rng.random() < chance:
        engine.kill("It heard you breathing inside the locker.")
        return True
    engine.alert("Claws scrape the locker door. It pauses... then leaves.", C.MSG_SOUND)
    return False


def plan_search(engine: "Engine", a: Alien, around: tuple[int, int], n: int) -> None:
    d = engine.deck
    spots = [(0, *around)]
    lockers = [(x, y) for x in range(around[0] - 6, around[0] + 7) for y in range(around[1] - 6, around[1] + 7)
               if d.in_bounds(x, y) and d.tiles[x, y] == T.LOCKER]
    engine.rng.shuffle(lockers)
    for lx, ly in lockers[:2 + (engine.difficulty == "Nightmare")]:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if d.walkable(lx + dx, ly + dy):
                spots.append((0, lx + dx, ly + dy, lx, ly))
                break
    for _ in range(n):
        f = random_floor(engine, around, 7)
        if f:
            spots.append((0, *f))
    a.search_spots = spots[1:]
    a.target = spots[0][:3]
    a.path = []


def batter(engine: "Engine", a: Alien, door) -> None:
    """One turn spent on a door you shut: a blow, or the one that brings it down."""
    p, d = engine.player, engine.deck
    near = math.hypot(door.x - p.x, door.y - p.y) <= DOOR_EARSHOT
    where = engine.direction(door.x, door.y) if near else ""
    if door.blows >= DOOR_BLOWS[engine.difficulty]:
        d.break_door(door)
        engine.sfx("door_open", door.x, door.y)
        engine.sfx("power_down", door.x, door.y)
        engine.make_noise(door.x, door.y, 12, "remnant")
        if near:
            engine.alert(f"Metal SHRIEKS - the door gives way, {where}!", C.MSG_ALERT)
        return
    door.blows += 1
    a.bashing = True
    if a.state != RETREAT:
        a.until = max(a.until, engine.time + 4 * BLOW_TICKS)    # it doesn't lose interest half way
    engine.sfx("door_close", door.x, door.y)
    engine.make_noise(door.x, door.y, 9, "remnant")
    if near:
        if door.blows == 1:
            engine.alert(f"Something SLAMS into a shut door, {where}!", C.MSG_ALERT)
        else:
            engine.say("BANG. The door buckles.", C.MSG_SOUND)


def alien_act(engine: "Engine", a: Alien) -> None:
    a.bashing = False
    _alien_turn(engine, a)
    if a.bashing:                                       # winding up for the next blow
        a.next_act = engine.time + BLOW_TICKS


def _alien_turn(engine: "Engine", a: Alien) -> None:
    p, rng = engine.player, engine.rng
    d = engine.deck
    if a.layer == 1 and d.vents_sealed() and d.vents:
        # the seals slam shut with it inside: it forces its way out of the nearest grate
        a.x, a.y = min(d.vents, key=lambda v: math.hypot(v[0] - a.x, v[1] - a.y))
        a.layer, a.path = 0, []
        engine.make_noise(a.x, a.y, 10, "remnant")
        if math.hypot(a.x - p.x, a.y - p.y) < 20:
            engine.alert("Metal SHRIEKS - something tears its way out of a sealed vent, "
                         + engine.direction(a.x, a.y) + "!", C.MSG_ALERT)
    seen = perceive(engine, a)
    if engine.dead:
        return
    if not seen and a.state != HUNT:
        a.suspicion = max(0.0, a.suspicion - 4)
    state = a.state
    if a.linger > 0:
        a.linger -= 1
        a.next_act = engine.time + 10
        kill_check(engine, a) if state == HUNT else None
        return

    if state == HUNT:
        if seen:
            a.until = engine.time + 60
        if kill_check(engine, a):
            return
        if p.hidden_in and not a.saw_hide:
            a.state = SEARCH
            plan_search(engine, a, a.last_known or (p.x, p.y), 2)
            a.until = engine.time + 500
        elif engine.time > a.until:
            a.state = SEARCH
            plan_search(engine, a, a.last_known or (a.x, a.y), 3)
            a.until = engine.time + 600
            engine.say("The hunting shriek trails off. It's searching.", C.MSG_SOUND)
        else:
            if seen:
                a.target = player_node(engine)
            elif p.hidden_in and a.saw_hide:
                a.target = (0, *(p.out_of or p.hidden_in))
            else:
                a.target = (0, *(a.last_known or (p.x, p.y)))
            if a.target != (a.layer, a.x, a.y):
                a.path = []
                step_along(engine, a)
            kill_check(engine, a)
        a.next_act = engine.time + SPEED[HUNT] - (1 if engine.difficulty == "Nightmare" else 0)
        return

    if state == RETREAT:
        if engine.time > a.until:
            a.state, a.target, a.menace = ROAM, None, 0
        else:
            if (a.target is None or a.target[0] != 1
                    or math.hypot(a.target[1] - p.x, a.target[2] - p.y) < RETREAT_KEEP):
                far = max(engine.deck.vents, key=lambda v: math.hypot(v[0] - p.x, v[1] - p.y))
                a.target = (1, *far)
            if (a.layer, a.x, a.y) != a.target:
                step_along(engine, a)
        a.next_act = engine.time + SPEED[RETREAT]
        return

    if state == INVESTIGATE:
        if a.target and (a.layer, a.x, a.y) == a.target or (a.target and a.layer == 0 and
                                                           math.hypot(a.x - a.target[1], a.y - a.target[2]) < 1.5):
            a.linger = rng.randint(3, 7)
            a.state = SEARCH
            plan_search(engine, a, (a.x, a.y), 2)
            a.until = engine.time + 500
        elif not step_along(engine, a):
            a.path = []
            if engine.time > a.until or rng.random() < 0.2:
                a.state, a.target = ROAM, None
        if kill_check(engine, a):
            return
        a.next_act = engine.time + SPEED[INVESTIGATE]
        return

    if state == SEARCH:
        here = (a.layer, a.x, a.y)
        if a.target is None or here == a.target[:3] or engine.time > a.until:
            if a.target and len(a.target) == 5 and here == a.target[:3]:
                if check_locker(engine, a, a.target[3:]):
                    return
                a.linger = 2
            if engine.time > a.until or not a.search_spots:
                a.state, a.target = ROAM, None
            else:
                nxt = a.search_spots.pop(0)
                a.target = nxt
                a.path = []
                a.linger = rng.randint(1, 3)
        else:
            if not step_along_target(engine, a):
                a.target = None
        kill_check(engine, a)
        a.next_act = engine.time + SPEED[SEARCH]
        return

    # ROAM
    if a.target is None or (a.layer, a.x, a.y) == a.target[:3]:
        if a.target is not None:
            a.linger = rng.randint(2, 8)
        a.target = roam_target(engine, a)
        a.path = []
    elif not step_along(engine, a):
        a.target = None
    kill_check(engine, a)
    a.next_act = engine.time + (10 if a.layer == 1 else SPEED[ROAM])


def step_along_target(engine: "Engine", a: Alien) -> bool:
    t = a.target
    a.target = t[:3]
    ok = step_along(engine, a)
    a.target = t
    if a.path and a.path[-1] != t[:3]:
        a.path = []
    return ok


def roam_target(engine: "Engine", a: Alien):
    """The director's hand: high menace pulls the roam toward the player's area."""
    p, d, rng = engine.player, engine.deck, engine.rng
    near_player = a.menace >= MENACE_TRIGGER[engine.difficulty]
    if near_player:
        a.menace = 0
        spot = random_floor(engine, (p.x, p.y), 9)
    else:
        spot = random_floor(engine)
    if spot is None:
        return None
    if rng.random() < 0.45 and d.vents and not d.vents_sealed():
        v = min(d.vents, key=lambda v: math.hypot(v[0] - spot[0], v[1] - spot[1]))
        return (1, *v)
    return (0, *spot)


def director(engine: "Engine") -> None:
    """Once a second: build menace while the Remnant is far from the player."""
    a, p = engine.alien, engine.player
    if a.state == AWAY or a.deck != engine.deck_letter:
        return
    d = math.hypot(a.x - p.x, a.y - p.y)
    if a.state == ROAM:
        if d > 30:
            a.menace += 3
        elif d > 16:
            a.menace += 1.5
        else:
            a.menace += 0.3
    if engine.flags["armed_at"] is not None and a.state == ROAM:
        a.menace += 4


# ---------------------------------------------------------------------- custodian drones

def drone_act(engine: "Engine", dr: Drone) -> None:
    p, d = engine.player, engine.deck
    if dr.stunned_until > engine.time:
        dr.next_act = dr.stunned_until
        return
    sees = (not p.hidden_in and not p.in_vent and p.alive
            and can_see(engine, dr, p.x, p.y, 9)
            and (engine.compute_visibility() > 0.22 or math.hypot(dr.x - p.x, dr.y - p.y) < 2.5))
    if sees:
        if dr.state != "hostile":
            # a fresh chase: pick a script, not the one the last custodian used
            last = getattr(engine, "last_script", -1)
            dr.script = engine.rng.choice([i for i in range(len(lore.CUSTODIAN_SCRIPTS)) if i != last])
            engine.last_script, dr.line = dr.script, 1
            engine.alert(f"{dr.name.upper()}: \"{lore.CUSTODIAN_SCRIPTS[dr.script][0]}\"", C.DRONE)
            engine.make_noise(dr.x, dr.y, 12, "drone")
            engine.sfx("custodian_alert", dr.x, dr.y)
            dr.spoke_at = engine.time
        dr.state, dr.last_seen, dr.lost = "hostile", (p.x, p.y), 0
    if dr.state == "hostile":
        if not sees:
            dr.lost += 1
            if dr.lost > 8:
                dr.state, dr.path = "patrol", []
        script = lore.CUSTODIAN_SCRIPTS[dr.script] if 0 <= dr.script < len(lore.CUSTODIAN_SCRIPTS) else []
        if dr.line < len(script) and engine.time - dr.spoke_at > 40:
            line, dr.line = script[dr.line], dr.line + 1
        elif engine.time - dr.spoke_at > 60:
            line = engine.rng.choice(lore.CUSTODIAN_BARKS)
        else:
            line = None
        if line and dr.state == "hostile":
            dr.spoke_at = engine.time
            engine.say(f"{dr.name}: \"{line}\"", C.DRONE)
            engine.make_noise(dr.x, dr.y, 10, "drone")
            engine.sfx("custodian_talk", dr.x, dr.y)
        if max(abs(dr.x - p.x), abs(dr.y - p.y)) == 1 and not p.hidden_in and not p.in_vent:
            engine.sfx("custodian_servo", dr.x, dr.y)
            engine.hurt(engine.rng.randint(11, 18), f"{dr.name} strikes you")
            dr.next_act = engine.time + 14
            return
        goal = (p.x, p.y) if sees else dr.last_seen
        if goal and (dr.x, dr.y) != goal:
            drone_step(engine, dr, goal)
        dr.next_act = engine.time + 12
        return
    # patrol
    if not dr.waypoints:
        dr.next_act = engine.time + 20
        return
    goal = dr.waypoints[dr.wp % len(dr.waypoints)]
    if (dr.x, dr.y) == goal or not drone_step(engine, dr, goal):
        dr.wp += 1
        dr.path = []
    dr.next_act = engine.time + 15


def drone_step(engine: "Engine", dr: Drone, goal: tuple[int, int]) -> bool:
    d, p = engine.deck, engine.player
    if not dr.path or dr.path[-1] != goal:
        dr.path = d.floor_path((dr.x, dr.y), goal, crouched=False)
        if not dr.path:
            return False
    x, y = dr.path[0]
    if (x, y) == (p.x, p.y) or d.actor_at(x, y):
        dr.path = []
        return True
    door = d.door_at(x, y)
    if door and not door.is_open:
        if d.door_blocked(door):
            dr.path = []
            return False
        d.set_door(door, True)
        return True
    dr.path.pop(0)
    dr.x, dr.y = x, y
    dr.moved = True
    return True


def act(engine: "Engine", actor) -> None:
    if isinstance(actor, Alien):
        alien_act(engine, actor)
    else:
        drone_act(engine, actor)
