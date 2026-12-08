"""Continuous schematic 2D arena. Roster and map names identify reference data."""
import hashlib
import json
import math
import random
from pathlib import Path
from itertools import combinations

from engine import DRAFT_STEPS, SIDES, other, seed_for, unit_ids

PROTOCOL = 2
VIEWER = "2D观赛.html"
DEFAULT_MAP = "hard-rock-mine"
WIDTH, HEIGHT = 33, 21
DT, STEP_TICKS = .2, 1
TICK_LIMIT, LIMIT, GOAL = 450, 450, 24
GEM_GOAL, GEM_SPAWN_TICKS, GEM_SECOND_TICK, GEM_COUNTDOWN_TICKS, GEM_LIMIT = 10, 35, 20, 75, 1050
GEM_MAX_TOTAL, GEM_GROUND_CAP = 29, 10
BUSH_REVEAL_DIST, STEALTH_REVEAL_DIST, REVEAL_TICKS = 2.0, 4.0, 6
HEIST_SAFE_HP, HEIST_LIMIT = 80000, 750
HOTZONE_LIMIT, BOUNTY_GOAL, BOUNTY_LIMIT = 750, 20, 600
KNOCKOUT_ROUND_LIMIT, KNOCKOUT_GAS_START, KNOCKOUT_WIN_ROUNDS = 300, 120, 2
BALL_GOAL, BALL_LIMIT, BALL_OVERTIME = 2, 750, 600
DEFAULT_TOURNAMENT_MODE = "gemGrab"
RADIUS = .45
RUSH_SPEED = 10.0
CONTACT_GAP = .005
STEALTH_HEROES = {"leon", "sy", "alli"}
WALL_BREAKERS = {"colt", "brock", "shelly", "piper", "dynamike", "grom", "frank", "bull", "elprimo", "gene", "pearl"}

DATA = json.loads(Path(__file__).with_name("data2d.json").read_text(encoding="utf-8"))
MAPS = DATA["maps"]
ROSTER = DATA["heroes"]
BALANCE = DATA["calibration"]
REGEN_DELAY_TICKS = 15  # 3.0s out of combat before natural HP regeneration
SINGLE_AMMO_HEROES = {"carl", "charlie", "bea", "bonnie", "hank", "angelo"}
DOUBLE_AMMO_HEROES = {"lily", "lumi"}
CHARGE_HEROES = {"hank", "angelo"}  # charging blocks natural HP regen
HYPER_BASE_TICKS, HYPER_BUFFY_EXTRA_TICKS = 25, 7  # 5.0s + 1.4s Hyper Buffy = 6.4s
# Authentic mechanic calibrations:
# (effective_reload_sec, windup_ticks, root_on_windup, max_pspd, dmg_cap)
HERO_TUNING = {
    "frank":     (1.0,  3, True,  15.0, 2320),  # self-root hammer windup (scales faster at low HP)
    "hank":      (0.6, 12, False, 10.0, 4200),  # 2.4s full bubble charge -> 4200 dmg, 1 ammo, no regen while charging
    "angelo":    (0.8, 10, False, 14.0, 4000),  # 2.0s full bow charge -> 4000 dmg, 1 ammo, no regen while charging
    "bibi":      (1.2,  2, False, 12.0, 2600),  # delayed bat swing
    "ash":       (1.4,  2, False, 14.0, 2200),  # delayed broom swing
    "trunk":     (1.4,  2, False, 12.0, 2200),  # brief windup spin
    "amber":     (1.6,  0, False, 11.7, 2250),  # fuel bar burst cadence
    "nori":      (1.3,  1, False, 13.3, 1720),  # slash/rod charge cadence
    "ziggy":     (1.8,  3, False,  8.5, 2000),  # delayed ground lightning (dodgeable!)
    "moe":       (1.6,  0, False,  9.3, 2400),  # realistic stone + partial split average
    "spike":     (2.0,  0, False,  7.5, 2450),  # realistic cactus + partial spikes
    "nani":      (1.8,  0, False, 12.0, 2650),  # realistic partial orb convergence
}
# Fallback projectile speed and interval for this arena's single-shot model.
ROLE_TIMING = {
    "Tank": (12,.64), "Marksman": (19,.90), "Assassin": (15,.66),
    "Artillery": (12,.94), "Controller": (15,.65), "Damage Dealer": (16,.70),
    "Support": (15,.64),
}
MODE_SETTINGS = {
    "gemGrab": ([], "宝石争霸"),
    "brawlBall": ([], "乱斗足球"),
    "hotZone": ([(16.5,5.5),(16.5,15.5)], "热点争夺"),
    "heist": ([], "金库攻防"),
    "knockout": ([], "极限淘汰赛"),
    "bounty": ([], "赏金猎人"),
}
PUSH_MODES = {
    "brawlBall5V5", "brawlBallV2", "airHockey", "superHockey",
    "basketBrawl", "volleyBrawl", "presentPlunder", "paintBrawl",
}
ELIM_MODES = {
    "bounty", "knockout", "knockout5V5", "deathmatch", "deathmatch5v5",
    "killConfirmed", "tagTeam",
}


def mode_settings(info):
    mode = info["mode"]
    if mode in MODE_SETTINGS:
        return MODE_SETTINGS[mode]
    if mode in PUSH_MODES:
        return ([(11.5,10.5),(16.5,10.5),(21.5,10.5)], f"{info.get('modeCn', mode)} · 横向推进")
    if mode in ELIM_MODES:
        return ([(16.5,5.5),(16.5,15.5)], f"{info.get('modeCn', mode)} · 据点与击倒")
    return ([(16.5,5.5),(16.5,15.5)], f"{info.get('modeCn', mode)} · 控点")


def distance(a,b):
    return math.hypot(a[0]-b[0],a[1]-b[1])


def _merge_grid_rects(grid, tile_chars):
    """Merge contiguous grid cells matching tile_chars into minimal rectangles in 1:1 33x21 tile space."""
    H, W = len(grid), len(grid[0])
    tw = WIDTH / H
    th = HEIGHT / W
    used = [[False] * W for _ in range(H)]
    rects = []
    for r in range(H):
        for c in range(W):
            if used[r][c] or grid[r][c] not in tile_chars:
                continue
            c2 = c
            while c2 + 1 < W and not used[r][c2 + 1] and grid[r][c2 + 1] in tile_chars:
                c2 += 1
            r2 = r
            while r2 + 1 < H and all(not used[r2 + 1][cc] and grid[r2 + 1][cc] in tile_chars for cc in range(c, c2 + 1)):
                r2 += 1
            for rr in range(r, r2 + 1):
                for cc in range(c, c2 + 1):
                    used[rr][cc] = True
            # Exact 1:1 rotation (90 deg clockwise):
            # row r (0=top/Red/B -> H-1=bottom/Blue/A) -> x = WIDTH - (r2 + 1) * tw
            # col c (0=left -> W-1=right) -> y = c * th
            x = WIDTH - (r2 + 1) * tw
            y = c * th
            rw = (r2 - r + 1) * tw
            rh = (c2 - c + 1) * th
            rects.append([round(x, 3), round(y, 3), round(rw, 3), round(rh, 3)])
    return rects


def _grid_spawns(grid):
    H, W = len(grid), len(grid[0])
    tw = WIDTH / H
    th = HEIGHT / W
    sp = {"A": [], "B": []}
    for r in range(H):
        for c in range(W):
            ch = grid[r][c]
            if ch in ("1", "2"):
                x = round(WIDTH - (r + 0.5) * tw, 2)
                y = round((c + 0.5) * th, 2)
                sp["A" if ch == "1" else "B"].append([x, y])
    for side in ("A", "B"):
        sp[side].sort(key=lambda pt: pt[1])
        if len(sp[side]) >= 3:
            idxs = [0, len(sp[side]) // 2, len(sp[side]) - 1]
            sp[side] = [sp[side][i] for i in idxs]
        else:
            sp[side] = [[2.5 if side == "A" else WIDTH - 2.5, 5.5 + 5.0 * i] for i in range(3)]
    return sp


def _grid_hotzones(grid):
    H, W = len(grid), len(grid[0])
    tw, th = WIDTH / H, HEIGHT / W
    pts = []
    for r in range(H):
        for c in range(W):
            if grid[r][c] == "8":
                pts.append([round(WIDTH - (r + 0.5) * tw, 2), round((c + 0.5) * th, 2)])
    return pts


def map_geometry(map_id):
    info=MAPS[map_id]
    sites,label=mode_settings(info)
    mine=[WIDTH/2,HEIGHT/2] if info["mode"]=="gemGrab" else None
    grid=info.get("grid")
    if grid:
        walls=_merge_grid_rects(grid, {"X", "F"})
        water=_merge_grid_rects(grid, {"W"})
        cover=_merge_grid_rects(grid, {"G"})
        spawns=_grid_spawns(grid)
        if info["mode"]=="hotZone":
            hz_pts=_grid_hotzones(grid)
            if hz_pts:
                sites=hz_pts
        return {"walls":walls,"water":water,"cover":cover,"sites":sites,"mine":mine,
                "spawns":spawns,"real_grid":True,"variant":label,"lanes":info["lanes"]}
    seed=int.from_bytes(hashlib.blake2s(map_id.encode(),digest_size=4).digest(),"big")
    rng=random.Random(seed)
    objectives=[mine] if mine else list(sites)
    if info["mode"]=="heist":
        objectives.extend([[3.2,HEIGHT/2],[WIDTH-3.2,HEIGHT/2]])
    elif info["mode"] in ("brawlBall","bounty"):
        objectives.append([WIDTH/2,HEIGHT/2])
    lanes=info["lanes"]
    walls,cover,water=[],[],[]
    def fits(rect,others,clearance=0):
        x,y,w,h=rect
        if any(distance((x+w/2,y+h/2),site)<1.8+clearance for site in objectives):
            return False
        return not any(x < ox+ow+.32 and x+w+.32 > ox and y < oy+oh+.32 and y+h+.32 > oy
                       for ox,oy,ow,oh in others)
    def mirror(rect):
        x,y,w,h=rect
        return [round(WIDTH-x-w,2),round(HEIGHT-y-h,2),w,h]
    def add_pair(output,shape,others,clearance=0):
        peer=mirror(shape)
        if fits(shape,others,clearance) and fits(peer,[*others,shape],clearance):
            output.extend([shape,peer])
    average_water=sum(lane["water"] for lane in lanes)/3
    if average_water>=.13:
        river=[6.7,4.2,9.9,1.05+round(min(.6,average_water),2)]
        if fits(river,[]) and fits(mirror(river),[river]):
            water.extend([river,mirror(river)])
    else:
        for i,lane in enumerate(lanes):
            if lane["water"]>=.025:
                y=[2.6,6.3,10.15][i]
                spot=[round(6.3+rng.uniform(-.55,.55),2),y,round(1.6+lane["water"]*6,2),1.05]
                add_pair(water,spot,water)

    for i,lane in enumerate(lanes):
        centre=[2.55,6.55,10.65][i]
        slots=[4.4,7.15,9.65]
        rng.shuffle(slots)
        count=min(3,max(0,round(lane["wall"]*17)))
        for index,x in enumerate(slots[:count]):
            y=round(centre+([-1,0,1][index]*.65)+rng.uniform(-.18,.18),2)
            width=round(.78+min(.72,lane["wall"]*3.35),2)
            depth=round(.7+min(.6,lane["wall"]*2.65),2)
            add_pair(walls,[x,y,width,depth],[*water,*walls])
        if lane["grass"]>=.035:
            length=round(1.3+lane["grass"]*9.2,2)
            thickness=round(min(1.6,.58+lane["grass"]*3.5),2)
            for x,offset in ((3.65,.6),(8.1,-.8))[:(2 if lane["grass"]>.13 else 1)]:
                shape=[x,round(centre+offset,2),min(length,11.6-x),thickness]
                for patch in (shape,mirror(shape)):
                    if fits(patch,water):
                        cover.append(patch)
    return {"walls":walls,"water":water,"cover":cover,"sites":sites,"mine":mine,"real_grid":False,"variant":label,"lanes":lanes}


def make_match(map_id,seed,first=None):
    if map_id not in MAPS:
        raise ValueError("未知地图。")
    first=first or SIDES[seed%2]
    if first not in SIDES:
        raise ValueError("先手必须是 A 或 B。")
    state = {
        "protocol":PROTOCOL,"balance":BALANCE,"map":map_id,"map_name":MAPS[map_id]["name"],
        "map_image":MAPS[map_id].get("image"),
        "mode":MAPS[map_id]["mode"],"seed":seed,"first":first,"geometry":map_geometry(map_id),
        "revision":0,"phase":"draft","round":0,"tick":0,"bans":[],"picks":{s:[] for s in SIDES},
        "units":{},"bullets":[],"zones":[],"summons":[],"portals":[],"score":dict.fromkeys(SIDES,0),"kills":dict.fromkeys(SIDES,0),
        "pending":{},"draft":[],"turns":[],"winner":None,"reason":None,
    }
    if state["mode"]=="gemGrab":
        state["gem_state"]={"ground":[],"next_spawn":1,"spawned":0,"leader":None,"since":None}
    elif state["mode"]=="heist":
        state["heist_state"]={"safes":{
            "A":{"pos":[4.5,HEIGHT/2],"hp":HEIST_SAFE_HP,"max_hp":HEIST_SAFE_HP,"shield_until":0,"thresholds":[0.75,0.50,0.25]},
            "B":{"pos":[WIDTH-4.5,HEIGHT/2],"hp":HEIST_SAFE_HP,"max_hp":HEIST_SAFE_HP,"shield_until":0,"thresholds":[0.75,0.50,0.25]},
        }}
    elif state["mode"]=="hotZone":
        state["hotzone_state"]={"progress":{s:[0.0 for _ in state["geometry"]["sites"]] for s in SIDES}}
    elif state["mode"]=="bounty":
        state["bounty_state"]={"blue_star":{"pos":[WIDTH/2,HEIGHT/2],"holder":None}}
    elif state["mode"]=="knockout":
        state["knockout_state"]={"round_wins":{"A":0,"B":0},"round_tick":0,"gas":0.0}
    elif state["mode"]=="brawlBall":
        state["ball_state"]={"pos":[WIDTH/2,HEIGHT/2],"vec":[0.0,0.0],"carrier":None,"overtime":False}
    return state


def draft_actor(state):
    if state["phase"]!="draft": return None,None
    offset,kind=DRAFT_STEPS[len(state["draft"])]
    return state["first"] if not offset else other(state["first"]),kind


def available(state):
    taken=set(state["bans"]+state["picks"]["A"]+state["picks"]["B"])
    return [hero for hero in ROSTER if hero not in taken]


def spawn(uid, state=None):
    if state is not None:
        sp = state["geometry"].get("spawns")
        if sp and uid[0] in sp and int(uid[1]) < len(sp[uid[0]]):
            return list(sp[uid[0]][int(uid[1])])
    return [2.5 if uid[0]=="A" else WIDTH-2.5, 5.5+5.0*int(uid[1])]


def roster_stats(hero):
    profile=ROSTER[hero]
    stats=profile["stats"]
    class_speed,interval=ROLE_TIMING[profile["role"]]
    tuning=HERO_TUNING.get(hero)
    dmg=min(stats["damage_proxy"], tuning[4]) if tuning else stats["damage_proxy"]
    raw_pspd=stats["projectile_speed"] or class_speed
    pspd=min(raw_pspd, tuning[3]) if tuning else min(22.0, raw_pspd)
    return (stats["health"],stats["speed"],max(1.05,stats["range"]),dmg,
            max(5.0,pspd),interval)


def max_ammo(hero):
    if hero in ROSTER and "ammo_max" in ROSTER[hero]:
        return ROSTER[hero]["ammo_max"]
    if hero in ("max", "brock"): return 4
    if hero in SINGLE_AMMO_HEROES: return 1
    if hero in DOUBLE_AMMO_HEROES: return 2
    return 3


def hero_sp(hero):
    return ROSTER[hero].get("star_power", {}).get("type", "damage_passive")


def hero_gadget(hero):
    g = ROSTER[hero].get("gadget", {})
    return g.get("type", "tactical_boost"), float(g.get("cooldown", 15.0))


def add_charge(u, gain):
    u["super"] = min(100, round(u.get("super", 0) + gain, 2))
    u["hyper"] = min(100, round(u.get("hyper", 0) + gain * 0.42, 2))


def hero_windup(hero, hp, max_hp):
    tuning=HERO_TUNING.get(hero)
    if not tuning or tuning[1]<=0:
        return 0, False
    wt, root=tuning[1], tuning[2]
    if hero=="frank":
        ratio=hp/max(1,max_hp)
        wt=1 if ratio<0.40 else 2 if ratio<0.70 else 3
    return wt, root


def hero_mechs(hero):
    return set(ROSTER[hero].get("mechanics", ()))


def hero_super(hero):
    return ROSTER[hero].get("super_type", "burst")


def init_unit(uid, name, mode, state=None):
    gears = list(ROSTER[name].get("default_gears", ["damage", "shield"]))
    u = {"hero": name, "pos": spawn(uid, state), "vel": [0.0, 0.0], "hp": roster_stats(name)[0],
         "gears": gears, "gear_shield": 900 if "shield" in gears else 0, "band_aid_cd": 0,
         "ammo": max_ammo(name), "reload_tick": 0, "next_fire": 0, "revive": None,
         "super": 100 if "start_charged" in hero_mechs(name) else 0,
         "hyper": 0, "hyper_until": 0, "gadget_cd": 0, "boost_until": 0, "bea_charged": False,
         "surge_stage": 0, "freeze": 0, "last_freeze_tick": 0, "chester_stage": 1,
         "realm_until": 0, "cocoon_hp": 0, "cocoon_until": 0, "portal_cd": 0, "colette_return": None,
         "doug_revive_at": 0,
         "marks": {},
         "shield_until": 0, "slow_until": 0, "stun_until": 0, "mute_until": 0, "speed_until": 0,
         "poison_ticks": 0, "poison_dmg": 0,
         "reveal_until": 0, "stealth_until": 0,
         "root_until": 0, "last_combat_tick": 0, "pending_shot": None}
    if mode == "gemGrab":
        u["gems"] = 0
    elif mode == "bounty":
        u["bounty"] = 2
    return u


def apply_loadout(state, side, loadout_map):
    """Apply the supported gear selection and return machine-readable feedback."""
    if state["phase"] != "battle" or state["tick"] != 0:
        raise ValueError("强化装备只能在选人完成后、第一拍开始前设置。")
    if side not in SIDES:
        raise ValueError("需要有效阵营。")
    warnings = state.setdefault("loadout_warnings", {}).setdefault(side, [])
    if not isinstance(loadout_map, dict):
        warnings.append({"code": "invalid_loadout"})
        return warnings
    for uid, cfg in loadout_map.items():
        if uid not in unit_ids(side) or uid not in state["units"]:
            warnings.append({"code": "invalid_unit"})
            continue
        if not isinstance(cfg, dict):
            warnings.append({"unit": uid, "code": "invalid_unit_loadout"})
            continue
        if set(cfg) - {"gears"}:
            warnings.append({"unit": uid, "code": "unsupported_field"})
        if "gears" not in cfg:
            continue
        u = state["units"][uid]
        avail = set(ROSTER[u["hero"]].get("available_gears", ["damage", "shield", "speed", "health", "vision", "gadget_cd"]))
        raw_gears = cfg["gears"]
        if not isinstance(raw_gears, list):
            warnings.append({"unit": uid, "code": "invalid_gear_list"})
            continue
        chosen = []
        for gear in raw_gears:
            if isinstance(gear, str) and gear in avail and gear not in chosen and len(chosen) < 2:
                chosen.append(gear)
            else:
                warnings.append({"unit": uid, "code": "invalid_or_excess_gear"})
        if chosen:
            u["gears"] = chosen
            u["gear_shield"] = 900 if "shield" in chosen else 0
            state.setdefault("loadouts", {})[uid] = {"gears": chosen.copy()}
    state["initial"] = frame(state)
    return warnings


def reload_ticks(hero, gears=()):
    tuning=HERO_TUNING.get(hero)
    rel=tuning[0] if tuning else ROSTER[hero]["stats"]["reload"]
    if hero_sp(hero)=="reload_passive":
        rel*=0.88
    return max(3,math.ceil(rel/DT))


def draft_move(state,side,hero):
    actor,kind=draft_actor(state)
    if side!=actor: raise ValueError("当前不是该队教练的回合。")
    if not isinstance(hero,str) or hero not in available(state):
        raise ValueError("角色不存在，或已被禁用或选走。")
    state["draft"].append({"side":side,"action":kind,"hero":hero})
    (state["bans"] if kind=="ban" else state["picks"][side]).append(hero)
    state["revision"]+=1
    if len(state["draft"]) != len(DRAFT_STEPS): return
    for team in SIDES:
        for uid,name in zip(unit_ids(team),state["picks"][team]):
            state["units"][uid]=init_unit(uid,name,state["mode"],state)
    state["phase"],state["round"]="battle",1
    state["initial"]=frame(state)


def box_t(start,end,box,margin=0):
    """Entry fraction of a segment into a rectangle."""
    x,y,w,h=box
    lo,hi=0.,1.
    for a,b,low,high in ((start[0],end[0],x-margin,x+w+margin),(start[1],end[1],y-margin,y+h+margin)):
        delta=b-a
        if abs(delta)<1e-9:
            if not low<=a<=high: return None
            continue
        t1,t2=sorted(((low-a)/delta,(high-a)/delta))
        lo,hi=max(lo,t1),min(hi,t2)
        if lo>hi: return None
    return lo


def circle_t(start,end,center,radius=RADIUS):
    dx,dy=end[0]-start[0],end[1]-start[1]
    x,y=start[0]-center[0],start[1]-center[1]
    a=dx*dx+dy*dy
    c=x*x+y*y-radius*radius
    if c<=0: return 0.
    if a<1e-12: return None
    b=x*dx+y*dy
    disc=b*b-a*c
    if disc<0: return None
    t=(-b-math.sqrt(disc))/a
    return t if 0<=t<=1 else None


def wall_entry(state,start,end,margin=0,walk=False,ignore_water=False):
    geometry=state["geometry"]
    blocks=geometry["walls"]+([] if ignore_water else geometry.get("water",[])) if walk else geometry["walls"]
    entries=(box_t(start,end,box,margin) for box in blocks)
    return min((t for t in entries if t is not None),default=2.)


def can_move(state,start,end,hero=None):
    ignore_water=bool(hero and "water_walk" in hero_mechs(hero))
    return (RADIUS <= end[0] <= WIDTH-RADIUS and RADIUS <= end[1] <= HEIGHT-RADIUS
            and wall_entry(state,start,end,RADIUS,walk=True,ignore_water=ignore_water)>1)


def sweep_displacement(state, start, direction, length, *, ignore_water=False):
    """Travel along a segment until the first obstructed hitbox."""
    if length <= 0:
        return start[:], 0.0, ()
    end = [start[i] + direction[i] * length for i in range(2)]
    geometry = state["geometry"]
    blocks = list(geometry["walls"])
    if not ignore_water:
        blocks.extend(geometry.get("water", ()))
    blocks.extend(([-1, -1, 1, HEIGHT + 2], [WIDTH, -1, 1, HEIGHT + 2],
                   [-1, -1, WIDTH + 2, 1], [-1, HEIGHT, WIDTH + 2, 1]))
    fraction = 1.0
    normal_axes = set()
    for box in blocks:
        contact = box_t(start, end, box, RADIUS)
        if contact is None or contact > fraction + 1e-8:
            continue
        axes = set()
        for i in range(2):
            if abs(direction[i]) < 1e-9:
                continue
            face = box[i] - RADIUS if direction[i] > 0 else box[i] + box[i + 2] + RADIUS
            if abs(start[i] + direction[i] * length * contact - face) < 1e-6:
                axes.add(i)
        if not axes and contact == 0:
            # A center on an expanded boundary may move away or along the face.
            if any(abs(start[i] - face) < 1e-8 and direction[i] * sign >= 0
                   for i in range(2)
                   for face, sign in ((box[i] - RADIUS, -1), (box[i] + box[i + 2] + RADIUS, 1))):
                continue
            axes = set(range(2))
        if contact < fraction - 1e-8:
            normal_axes.clear()
        fraction = min(fraction, contact)
        normal_axes.update(axes)
    traveled = max(0.0, fraction * length - (CONTACT_GAP if normal_axes else 0.0))
    return [round(start[i] + direction[i] * traveled, 3) for i in range(2)], traveled, tuple(sorted(normal_axes))


def knockback(state, unit, direction, length):
    norm = math.hypot(*direction)
    if norm < 1e-9:
        return
    direction = [component / norm for component in direction]
    ignore_water = "water_walk" in hero_mechs(unit["hero"])
    unit["pos"], traveled, _ = sweep_displacement(state, unit["pos"], direction, length, ignore_water=ignore_water)
    if traveled > 0:
        unit.pop("rush", None)


def place_wall(state, rect):
    """Add a custom obstacle without overwriting an occupied or reserved tile."""
    if not isinstance(rect, (list, tuple)) or len(rect) != 4 or not all(
        type(value) in (int, float) and math.isfinite(value) for value in rect
    ):
        return False
    x, y, width, height = rect
    if width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > WIDTH or y + height > HEIGHT:
        return False
    geometry = state["geometry"]
    obstacles = geometry["walls"] + geometry.get("water", [])
    if any(x < a + w and x + width > a and y < b + h and y + height > b for a, b, w, h in obstacles):
        return False
    reserved = list(geometry.get("sites", ()))
    if geometry.get("mine") is not None:
        reserved.append(geometry["mine"])
    reserved.extend(spawn(uid, state) for side in SIDES for uid in unit_ids(side))
    reserved.extend(u["pos"] for u in state["units"].values() if u["hp"] > 0 or u.get("doug_revive_at"))
    reserved.extend(sm["pos"] for sm in state.get("summons", ()) if sm["hp"] > 0)
    reserved.extend(endpoint for portal in state.get("portals", ()) for endpoint in (portal["a"], portal["b"]))
    reserved.extend(safe["pos"] for safe in state.get("heist_state", {}).get("safes", {}).values())
    if state.get("ball_state"):
        reserved.append(state["ball_state"]["pos"])
    if state.get("bounty_state", {}).get("blue_star"):
        reserved.append(state["bounty_state"]["blue_star"]["pos"])
    if any(box_t(point, point, rect, RADIUS) is not None for point in reserved):
        return False
    geometry["walls"] = [*geometry["walls"], list(rect)]
    return True



def line_of_fire(state,start,end,hero=None):
    if hero and "over_wall" in hero_mechs(hero):
        return True
    return wall_entry(state,start,end)>1


def in_realm(u, tick):
    return u.get("realm_until",0)>tick


def is_detected(state,uid,observer_side):
    u=state["units"].get(uid)
    if not u or uid[0]==observer_side or u["hp"]<=0:
        return True
    tick=state["tick"]
    u_realm=in_realm(u,tick)
    observers=[o for oid,o in state["units"].items() if oid[0]==observer_side and o["hp"]>0 and in_realm(o,tick)==u_realm]
    if not observers:
        return False
    if u.get("stealth_until",0)>tick:
        return any(distance(u["pos"],o["pos"])<=STEALTH_REVEAL_DIST for o in observers)
    if inside_cover(state,u["pos"]):
        if u.get("reveal_until",0)>tick:
            return True
        return any(distance(u["pos"],o["pos"])<=(BUSH_REVEAL_DIST+(0.8 if hero_sp(o["hero"])=="range_passive" else 0.0)) for o in observers)
    return True


def visible(state,start,end,hero=None,target_uid=None,observer_side=None):
    if target_uid is not None and observer_side is not None:
        if not is_detected(state,target_uid,observer_side):
            return False
    return line_of_fire(state,start,end,hero)


def break_terrain(state,center,radius=2.2):
    cx,cy=center
    def keep(rect):
        x,y,w,h=rect
        nx=max(x,min(cx,x+w))
        ny=max(y,min(cy,y+h))
        return math.hypot(cx-nx,cy-ny)>radius
    state["geometry"]["walls"]=[r for r in state["geometry"]["walls"] if keep(r)]
    state["geometry"]["cover"]=[r for r in state["geometry"]["cover"] if keep(r)]


def advance(start,target,length):
    d=distance(start,target)
    if d<=length: return list(target)
    return [start[i]+(target[i]-start[i])*length/d for i in range(2)]


def inside_cover(state,pos):
    return any(x<=pos[0]<=x+w and y<=pos[1]<=y+h for x,y,w,h in state["geometry"]["cover"])


def clean_point(raw):
    if (not isinstance(raw,list) or len(raw)!=2 or
        any(type(n) not in (int,float) or not 0<=n<=limit for n,limit in zip(raw,(WIDTH,HEIGHT)))):
        raise ValueError("坐标需要是场内的 [x,y]。")
    return [round(float(n),3) for n in raw]


def validate_orders(state,side,orders):
    if not isinstance(orders,dict) or any(uid not in unit_ids(side) for uid in orders):
        raise ValueError("actions 必须是按本方 A0–A2 或 B0–B2 编号登记的对象。")
    result={}
    for uid,action in orders.items():
        if not isinstance(action,dict) or set(action)-{"move_to","aim_at","target","fire","gadget","hyper","super"}:
            raise ValueError(uid+" 指令只支持 move_to、aim_at、target、fire、gadget、hyper、super。")
        fresh={}
        for field in ("move_to","aim_at"):
            if field in action: fresh[field]=clean_point(action[field])
        if "aim_at" in action and "target" in action:
            raise ValueError(uid+" 只能选择定点瞄准或跟踪一个目标。")
        if "target" in action:
            if not isinstance(action["target"],str) or action["target"] not in unit_ids(other(side)):
                raise ValueError(uid+" 的跟踪目标必须是敌方单位编号。")
            fresh["target"]=action["target"]
        for bfield in ("fire","gadget","hyper"):
            if bfield in action and type(action[bfield]) is not bool:
                raise ValueError(uid+f" 的 {bfield} 需要 true 或 false。")
            fresh[bfield]=action.get(bfield,False)
        if "super" in action:
            if type(action["super"]) is not bool:
                raise ValueError(uid+" 的 super 需要 true 或 false。")
            fresh["super"]=action["super"]
        if fresh["fire"] and "aim_at" not in fresh and "target" not in fresh:
            raise ValueError(uid+" 开火需要 aim_at 或 target。")
        result[uid]=fresh
    return result


def separate_units(state,alive):
    pairs=list(combinations(alive.values(),2))
    for _ in range(3):
        for first,second in pairs:
            a,b=first["pos"],second["pos"]
            gap=distance(a,b)
            if gap>=2*RADIUS: continue
            dx,dy=((b[0]-a[0])/gap,(b[1]-a[1])/gap) if gap>1e-4 else (1.,0.)
            push=RADIUS-gap/2+.002
            left=[a[0]-dx*push,a[1]-dy*push]
            right=[b[0]+dx*push,b[1]+dy*push]
            if can_move(state,a,left,first["hero"]): first["pos"]=[round(c,3) for c in left]
            if can_move(state,b,right,second["hero"]): second["pos"]=[round(c,3) for c in right]


def finish_match(state,winner,reason):
    state.update(phase="finished",winner=winner,reason=reason)


def gem_drop_pos(state,index):
    mx,my=state["geometry"]["mine"]
    if index==0:
        return [round(mx,2),round(my,2)]
    side_bias=-.72 if index%2==1 else .72
    rng=random.Random(seed_for(state["seed"],"gem-drop",index))
    dy=rng.uniform(-.75,.75)
    return [round(mx+side_bias,2),round(my+dy,2)]


def settle_gems(state,alive):
    gems=state["gem_state"]
    tick=state["tick"]
    ground_total=sum(g["count"] for g in gems["ground"])
    if tick>=gems["next_spawn"]:
        if gems["spawned"]<GEM_MAX_TOTAL and ground_total<GEM_GROUND_CAP:
            pos=gem_drop_pos(state,gems["spawned"])
            gems["ground"].append({"pos":pos,"count":1,"ready":tick})
            gems["spawned"]+=1
            gems["next_spawn"]=(GEM_SECOND_TICK if gems["spawned"]==1 else tick+GEM_SPAWN_TICKS)
        else:
            gems["next_spawn"]=tick+5
    ground=[]
    for item in gems["ground"]:
        point=item["pos"]
        nearby=sorted((distance(u["pos"],point),uid) for uid,u in alive.items()
                      if u["hp"]>0 and distance(u["pos"],point)<=.95)
        contested=(len(nearby)>1 and nearby[0][1][0]!=nearby[1][1][0]
                   and abs(nearby[0][0]-nearby[1][0])<.025)
        if tick>=item["ready"] and nearby and not contested:
            alive[nearby[0][1]]["gems"]+=item["count"]
        else:
            ground.append(item)
    gems["ground"]=ground
    totals={side:sum(u["gems"] for uid,u in alive.items() if uid[0]==side and u["hp"]>0) for side in SIDES}
    state["score"]=totals
    leader=next((s for s in SIDES if totals[s]>=GEM_GOAL and totals[s]>totals[other(s)]),None)
    if leader!=gems["leader"]:
        gems.update(leader=leader,since=tick if leader else None)
    if leader and tick-gems["since"]>=GEM_COUNTDOWN_TICKS:
        finish_match(state,leader,"gem_countdown")
    elif tick>=GEM_LIMIT:
        winner=max(totals,key=totals.get) if totals["A"]!=totals["B"] else None
        finish_match(state,winner,"gem_time_limit" if winner else "draw")


def damage_safe(state, side, amount, tick):
    """Apply damage to Heist safe with authentic 75%/50%/25% brief invulnerability shields."""
    if state["mode"]!="heist" or amount<=0:
        return 0
    safe=state["heist_state"]["safes"][side]
    if safe["hp"]<=0 or tick<safe.get("shield_until",0):
        return 0
    old_hp=safe["hp"]
    new_hp=max(0,old_hp-round(amount))
    thresholds=safe.setdefault("thresholds",[0.75,0.50,0.25])
    if thresholds:
        thresh_hp=round(safe["max_hp"]*thresholds[0])
        if old_hp>thresh_hp and new_hp<=thresh_hp:
            new_hp=thresh_hp
            thresholds.pop(0)
            safe["shield_until"]=tick+12  # 2.4s invulnerability shield per 25% milestone
    safe["hp"]=new_hp
    return old_hp-new_hp


def settle_heist(state):
    safes=state["heist_state"]["safes"]
    state["score"]={s:round(safes[s]["hp"]/safes[s]["max_hp"]*100) for s in SIDES}
    dead=[s for s in SIDES if safes[s]["hp"]<=0]
    if dead:
        winner=None if len(dead)==2 else other(dead[0])
        finish_match(state,winner,"safe_destroyed" if winner else "draw")
    elif state["tick"]>=HEIST_LIMIT:
        winner=None if safes["A"]["hp"]==safes["B"]["hp"] else ("A" if safes["A"]["hp"]>safes["B"]["hp"] else "B")
        finish_match(state,winner,"safe_hp" if winner else "draw")


def settle_hotzone(state,alive):
    hz=state["hotzone_state"]
    sites=state["geometry"]["sites"]
    for i,pos in enumerate(sites):
        for s in SIDES:
            if hz["progress"][s][i]>=100.0: continue
            if any(uid[0]==s and distance(u["pos"],pos)<=2.8 for uid,u in alive.items()):
                hz["progress"][s][i]=min(100.0,round(hz["progress"][s][i]+.65,2))
    state["score"]={s:round(sum(hz["progress"][s])/max(1,len(sites))) for s in SIDES}
    done=[s for s in SIDES if all(p>=100.0 for p in hz["progress"][s])]
    if done:
        winner=None if len(done)==2 else done[0]
        finish_match(state,winner,"hotzone_complete" if winner else "draw")
    elif state["tick"]>=HOTZONE_LIMIT:
        a,b=sum(hz["progress"]["A"]),sum(hz["progress"]["B"])
        winner=None if abs(a-b)<1e-6 else ("A" if a>b else "B")
        finish_match(state,winner,"hotzone_progress" if winner else "draw")


def settle_bounty(state,alive):
    bs=state["bounty_state"]["blue_star"]
    if bs["holder"] is None:
        nearby=sorted((distance(u["pos"],bs["pos"]),uid) for uid,u in alive.items()
                      if distance(u["pos"],bs["pos"])<=.85 and not (uid==bs.get("kick_ignore") and state["tick"]<bs.get("kick_until",0)))
        if nearby:
            picker=nearby[0][1]
            bs["holder"]=picker[0]
            state["score"][picker[0]]+=1
    if max(state["score"].values())>=BOUNTY_GOAL or state["tick"]>=BOUNTY_LIMIT:
        a,b=state["score"]["A"],state["score"]["B"]
        if a!=b:
            finish_match(state,"A" if a>b else "B","bounty_stars")
        elif bs["holder"]:
            finish_match(state,bs["holder"],"blue_star_tiebreak")
        else:
            finish_match(state,None,"draw")


def reset_positions(state):
    state["bullets"]=[]
    state["zones"]=[]
    state["summons"]=[]
    state["portals"]=[]
    for uid,u in state["units"].items():
        u.pop("rush", None)
        u.update(pos=spawn(uid,state),vel=[0.0,0.0],hp=roster_stats(u["hero"])[0],ammo=max_ammo(u["hero"]),reload_tick=0,next_fire=0,
                 revive=None,shield_until=0,slow_until=0,stun_until=0,mute_until=0,speed_until=0,
                 poison_ticks=0,poison_dmg=0,reveal_until=0,stealth_until=0,
                 root_until=0,last_combat_tick=state["tick"],pending_shot=None,
                 hyper_until=0,boost_until=0,bea_charged=False,surge_stage=0,
                 freeze=0,last_freeze_tick=0,chester_stage=1,realm_until=0,cocoon_hp=0,cocoon_until=0,portal_cd=0,colette_return=None,doug_revive_at=0,marks={})
        if "start_charged" in hero_mechs(u["hero"]):
            u["super"]=100


def settle_knockout(state,alive):
    ko=state["knockout_state"]
    ko["round_tick"]+=1
    if ko["round_tick"]>=KNOCKOUT_GAS_START:
        ko["gas"]=min(9.5,round((ko["round_tick"]-KNOCKOUT_GAS_START)*.055,2))
        g=ko["gas"]
        if ko["round_tick"]%5==0:
            for uid,u in list(alive.items()):
                if u["pos"][0]<g or u["pos"][0]>WIDTH-g or u["pos"][1]<g or u["pos"][1]>HEIGHT-g:
                    u["hp"]=max(0,u["hp"]-1000)
                    if u["hp"]==0:
                        state["kills"][other(uid[0])]+=1
                        alive.pop(uid,None)
    alive_sides={s:sum(1 for uid in alive if uid[0]==s) for s in SIDES}
    round_over=alive_sides["A"]==0 or alive_sides["B"]==0 or ko["round_tick"]>=KNOCKOUT_ROUND_LIMIT
    if not round_over:
        return
    if alive_sides["A"]!=alive_sides["B"]:
        rw="A" if alive_sides["A"]>alive_sides["B"] else "B"
        ko["round_wins"][rw]+=1
    state["score"]=dict(ko["round_wins"])
    if max(ko["round_wins"].values())>=KNOCKOUT_WIN_ROUNDS or state["tick"]>=KNOCKOUT_ROUND_LIMIT*3:
        a,b=ko["round_wins"]["A"],ko["round_wins"]["B"]
        finish_match(state,None if a==b else ("A" if a>b else "B"),"knockout_rounds" if a!=b else "draw")
    else:
        ko["round_tick"]=0
        ko["gas"]=0.0
        reset_positions(state)


def settle_ball(state,alive):
    bs=state["ball_state"]
    if not bs["overtime"] and state["tick"]>=BALL_OVERTIME and state["score"]["A"]==state["score"]["B"]:
        bs["overtime"]=True
        state["geometry"]["walls"]=[]
        state["geometry"]["cover"]=[]
    if bs["carrier"] and bs["carrier"] not in alive:
        bs["carrier"]=None
    if bs["carrier"] is None:
        # Advance loose ball with real wall collision (margin=0.28) and normal-vector bounce
        b_rad = 0.28
        cur = bs["pos"][:]
        vx, vy = bs["vec"]
        rem_t = DT
        for _ in range(2):
            if abs(vx) < 0.05 and abs(vy) < 0.05 or rem_t <= 1e-4:
                break
            nxt = [max(b_rad, min(WIDTH - b_rad, cur[0] + vx * rem_t)),
                   max(b_rad, min(HEIGHT - b_rad, cur[1] + vy * rem_t))]
            wt = wall_entry(state, cur, nxt, margin=b_rad, walk=False)
            if wt <= 1.0:
                hit_t = max(0.0, wt - 0.02)
                cur = [cur[0] + (nxt[0] - cur[0]) * hit_t, cur[1] + (nxt[1] - cur[1]) * hit_t]
                # Determine wall normal (X-face vs Y-face) for authentic bounce
                hit_x = wall_entry(state, cur, [cur[0] + (0.35 if vx >= 0 else -0.35), cur[1]], margin=b_rad, walk=False) <= 1.0
                if hit_x:
                    vx = -vx * 0.70
                    vy = vy * 0.85
                else:
                    vy = -vy * 0.70
                    vx = vx * 0.85
                rem_t *= (1.0 - wt)
            else:
                cur = nxt
                break
        bs["pos"] = [round(cur[0], 3), round(cur[1], 3)]
        bs["vec"] = [round(vx * 0.84, 3), round(vy * 0.84, 3)]
        nearby=sorted((distance(u["pos"],bs["pos"]),uid) for uid,u in alive.items()
                      if distance(u["pos"],bs["pos"])<=.85 and not (uid==bs.get("kick_ignore") and state["tick"]<bs.get("kick_until",0)))
        if nearby:
            bs["carrier"]=nearby[0][1]
            bs["vec"]=[0.0,0.0]
    if bs["carrier"]:
        u=alive[bs["carrier"]]
        bs["pos"]=u["pos"][:]
        # Kicking / shooting requires explicit player fire+ammo (or Super) in combat_tick!
    # Check goals (7-tile wide goal centered at y=10.5)
    bx,by=bs["pos"]
    scored=None
    if bx>=WIDTH-1.6 and 7.0<=by<=14.0:
        scored="A"
    elif bx<=1.6 and 7.0<=by<=14.0:
        scored="B"
    if scored:
        state["score"][scored]+=1
        if state["score"][scored]>=BALL_GOAL or bs["overtime"]:
            finish_match(state,scored,"brawl_ball_goals")
            return
        bs["pos"]=[WIDTH/2,HEIGHT/2]
        bs["vec"]=[0.0,0.0]
        bs["carrier"]=None
        reset_positions(state)
    elif state["tick"]>=BALL_LIMIT:
        a,b=state["score"]["A"],state["score"]["B"]
        finish_match(state,None if a==b else ("A" if a>b else "B"),"brawl_ball_time" if a!=b else "draw")


def activate_hyper(u, tick):
    u["hyper"]=0
    # Base 5.0s + Hyper Buffy (+1.4s) = 6.4s (32 ticks)
    u["hyper_until"]=max(u.get("hyper_until",0), tick+HYPER_BASE_TICKS+HYPER_BUFFY_EXTRA_TICKS)
    u["last_combat_tick"]=tick


def activate_gadget(state, uid, u, aim, alive, hits, tick):
    gtype, base_cd = hero_gadget(u["hero"])
    cd_mult = 0.85 if "gadget_cd" in u.get("gears", ()) else 1.0  # Authentic Gadget Cooldown Gear (-15%)
    u["gadget_cd"] = tick + max(15, round(base_cd * cd_mult / DT))
    u["last_combat_tick"] = tick
    max_hp = roster_stats(u["hero"])[0]
    side = uid[0]
    if gtype == "dash":
        target_pos = advance(u["pos"], aim or u["pos"], 2.8)
        target_pos = [max(RADIUS, min(bound-RADIUS, c)) for c, bound in zip(target_pos, (WIDTH, HEIGHT))]
        if can_move(state, u["pos"], target_pos, u["hero"]):
            u["pos"] = [round(c, 3) for c in target_pos]
    elif gtype == "shield":
        u["shield_until"] = max(u.get("shield_until", 0), tick + 15)  # Authentic 3.0s shield (no fake heal!)
    elif gtype == "heal":
        u["hp"] = min(max_hp, u["hp"] + round(max_hp * 0.20))
        for oid, ally in alive.items():
            if oid[0] == side and oid != uid and distance(u["pos"], ally["pos"]) <= 3.5:
                ahp = roster_stats(ally["hero"])[0]
                ally["hp"] = min(ahp, ally["hp"] + round(ahp * 0.12))
    elif gtype == "cc":
        for eid, enemy in alive.items():
            if eid[0] != side and distance(u["pos"], enemy["pos"]) <= 3.6:
                direction = [enemy["pos"][i] - u["pos"][i] for i in range(2)]
                knockback(state, enemy, direction, 1.6)
                enemy["slow_until"] = max(enemy.get("slow_until", 0), tick + 10)
    elif gtype == "reload_boost":
        u["ammo"] = min(max_ammo(u["hero"]), u["ammo"] + 2)
    elif gtype == "tactical_boost":
        # Authentic offensive/range utility gadget (e.g. Shelly Clay Pigeons: 2.4s +15% dmg & +1.0 range)
        u["boost_until"] = max(u.get("boost_until", 0), tick + 12)
    elif gtype == "wallbreak":
        center = advance(u["pos"], aim or u["pos"], min(5.5, distance(u["pos"], aim or u["pos"])))
        break_terrain(state, center, 2.5)
        for eid, enemy in alive.items():
            if eid[0] != side and distance(center, enemy["pos"]) <= 2.8:
                hits[eid] = hits.get(eid, 0) + 1000


def add_zone(state, pos, radius, side, kind, until, dps=0, owner=None):
    state.setdefault("zones", []).append({
        "pos": [round(pos[0], 2), round(pos[1], 2)],
        "r": round(radius, 2),
        "side": side,
        "kind": kind,
        "until": until,
        "dps": round(dps),
        "owner": owner,
    })


def start_rush(unit, aim, length, damage, scale, *, rolling=False):
    d = distance(unit["pos"], aim)
    if d < .03 or length <= 0:
        return False
    unit["rush"] = {
        "direction": [(aim[i] - unit["pos"][i]) / d for i in range(2)],
        "remaining": length,
        "bounces": int(rolling),
        "contacted_targets": [],
        "rolling": rolling,
        "damage": damage,
        "scale": scale,
    }
    return True


def resolve_rush_landing(state, uid, unit, alive, hits, damage, scale, tick, *, grounded=True):
    if unit["hero"] in WALL_BREAKERS:
        break_terrain(state, unit["pos"], 2.0 * scale)
    for eid, enemy in alive.items():
        if eid[0] == uid[0] or in_realm(enemy, tick) != in_realm(unit, tick):
            continue
        if grounded and wall_entry(state, unit["pos"], enemy["pos"]) <= 1:
            continue
        if distance(unit["pos"], enemy["pos"]) <= 1.9 * scale:
            hits[eid] = hits.get(eid, 0) + round(damage * 1.15)
            if unit["hero"] == "kaze":
                enemy.setdefault("marks", {})["kaze"] = {"by": uid, "explode_at": tick + 10,
                                                        "dmg": round(2200 * scale)}
            elif unit["hero"] == "buzz":
                enemy["stun_until"] = max(enemy.get("stun_until", 0), tick + round(7 * scale))
                enemy["pending_shot"] = None


def tick_rush(state, uid, unit, alive, hits, tick):
    rush = unit["rush"]
    origin = unit["pos"][:]
    direction = rush["direction"]
    remaining = rush["remaining"]
    bounces = rush["bounces"]
    contacted = set(rush["contacted_targets"])
    ignore_water = rush["rolling"] or "water_walk" in hero_mechs(unit["hero"])
    budget = min(remaining, RUSH_SPEED * DT)
    while budget > 1e-6:
        start = unit["pos"]
        end, traveled, axes = sweep_displacement(state, start, direction, budget, ignore_water=ignore_water)
        unit["pos"] = end
        if rush["rolling"] and traveled > 0:
            for eid, enemy in alive.items():
                if eid[0] == uid[0] or eid in contacted or in_realm(enemy, tick) != in_realm(unit, tick):
                    continue
                contact = circle_t(start, end, enemy["pos"], radius=RADIUS + .6)
                if contact is None:
                    continue
                contact_pos = [start[i] + (end[i] - start[i]) * contact for i in range(2)]
                if wall_entry(state, contact_pos, enemy["pos"]) <= 1:
                    continue
                contacted.add(eid)
                hits[eid] = hits.get(eid, 0) + round(800 * rush["scale"])
                knockback(state, enemy, direction, 1.5)
        remaining -= traveled
        budget -= traveled
        if not axes:
            break
        if not bounces:
            remaining = 0
            break
        bounces -= 1
        direction = [(-direction[i] if i in axes else direction[i]) for i in range(2)]
    unit["vel"] = [round((unit["pos"][i] - origin[i]) / DT, 3) for i in range(2)]
    if remaining <= 1e-6:
        unit.pop("rush", None)
        if not rush["rolling"]:
            resolve_rush_landing(state, uid, unit, alive, hits, rush["damage"], rush["scale"], tick)
    else:
        unit["rush"] = dict(rush, direction=direction, remaining=remaining, bounces=bounces,
                            contacted_targets=sorted(contacted))


def activate_super(state,uid,u,aim,alive,hits,bullets,tick):
    stype=hero_super(u["hero"])
    max_hp,_,reach,damage,speed,_=roster_stats(u["hero"])
    # Hypercharge + Hyper Buffy boost super potency by +20%
    h_mult = 1.20 if u.get("hyper_until",0)>tick else 1.0
    damage = round(damage * h_mult)
    side=uid[0]
    u["super"]=0
    if u["hero"] in ("sy", "sandy"):
        impact=advance(u["pos"],aim,min(reach,distance(u["pos"],aim)))
        add_zone(state, impact, 4.2*h_mult, side, "stealth", tick+round(35*h_mult), 0, uid)
        return
    if u["hero"] in STEALTH_HEROES:
        u["stealth_until"]=max(u.get("stealth_until",0),tick+round(25*h_mult))
        return
    if u["hero"]=="barley":
        impact=advance(u["pos"],aim,min(reach*1.1,distance(u["pos"],aim)))
        add_zone(state, impact, 3.2*h_mult, side, "damage", tick+round(20*h_mult), round(1400*h_mult), uid)
        return
    if u["hero"]=="brock":
        impact=advance(u["pos"],aim,min(reach*1.1,distance(u["pos"],aim)))
        break_terrain(state, impact, 2.4*h_mult)
        add_zone(state, impact, 2.8*h_mult, side, "damage", tick+round(15*h_mult), round(1000*h_mult), uid)
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(impact,enemy["pos"])<=2.6*h_mult:
                hits[eid]=hits.get(eid,0)+round(damage*1.2)
        return
    if u["hero"]=="spike":
        impact=advance(u["pos"],aim,min(reach*1.05,distance(u["pos"],aim)))
        add_zone(state, impact, 3.0*h_mult, side, "slow_damage", tick+round(22*h_mult), round(800*h_mult), uid)
        return
    if u["hero"]=="lou":
        impact=advance(u["pos"],aim,min(reach*1.05,distance(u["pos"],aim)))
        add_zone(state, impact, 3.2*h_mult, side, "slow_damage", tick+round(30*h_mult), round(500*h_mult), uid)
        return
    if u["hero"]=="emz":
        add_zone(state, u["pos"], 3.4*h_mult, side, "slow_damage", tick+round(20*h_mult), round(750*h_mult), uid)
        return
    if u["hero"]=="pam":
        add_zone(state, u["pos"], 2.8*h_mult, side, "heal", tick+round(40*h_mult), round(960*h_mult), uid)
        return
    if u["hero"]=="8bit":
        add_zone(state, u["pos"], 3.2*h_mult, side, "damage_buff", tick+round(50*h_mult), 0, uid)
        return
    if u["hero"] in ("max","jaeyong"):
        for oid,ally in alive.items():
            if oid[0]==side and distance(u["pos"],ally["pos"])<=4.5*h_mult:
                ally["speed_until"]=max(ally.get("speed_until",0),tick+round(20*h_mult))
        return
    if u["hero"]=="frank":
        impact=advance(u["pos"],aim,min(reach*1.15,distance(u["pos"],aim)))
        break_terrain(state, impact, 2.4*h_mult)
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(impact,enemy["pos"])<=3.0*h_mult:
                hits[eid]=hits.get(eid,0)+round(damage*1.15)
                enemy["stun_until"]=max(enemy.get("stun_until",0),tick+round(10*h_mult))
                enemy["pending_shot"]=None
        return
    if u["hero"] in ("otis","gene","gale"):
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach*1.15,"reach":reach*1.15,
                            "speed":max(15,speed*1.2),"damage":round(damage*0.75),"side":side,"owner":uid,"hero":u["hero"],
                            "over_wall":False,"pierce":u["hero"]=="gale","bounces":0,"hit":[],"is_super":True,"hyper":h_mult>1.0,
                            "super_cc":u["hero"]})
        return
    if u["hero"]=="darryl":
        if start_rush(u, aim, 6.5, damage, h_mult, rolling=True):
            u["shield_until"] = max(u.get("shield_until", 0), tick + 7)
        return
    if u["hero"]=="stu":
        # Stu Super: short dash + flame trail damage zone along path
        start_pos=u["pos"][:]
        target_pos=advance(start_pos,aim,min(2.8*h_mult,max(2.0,distance(start_pos,aim))))
        target_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(target_pos,(WIDTH,HEIGHT))]
        if can_move(state,start_pos,target_pos,u["hero"]):
            u["pos"]=[round(c,3) for c in target_pos]
        mid=[(start_pos[0]+u["pos"][0])/2,(start_pos[1]+u["pos"][1])/2]
        add_zone(state, mid, 1.5*h_mult, side, "damage", tick+round(15*h_mult), round(600*h_mult), uid)
        return
    if u["hero"]=="shelly":
        # Shelly Super: 9-pellet wall-breaking fan with heavy knockback + slow
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            break_terrain(state,advance(u["pos"],aim,min(4.5,d)),2.2*h_mult)
            base_ang=math.atan2(direction[1],direction[0])
            per_p=round(640*h_mult)
            for pi in range(9):
                ang=base_ang+(pi-4)*(0.52/8.0)
                vec=[math.cos(ang),math.sin(ang)]
                bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":7.5,"reach":7.5,
                                "speed":14.0,"damage":per_p,"side":side,"owner":uid,"hero":"shelly",
                                "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":True,"hyper":h_mult>1.0,
                                "knockback":2.5,"super_slow":10})
        return
    if u["hero"]=="colette":
        # Colette Super: 2-phase real round-trip dash (tick 1: dash out 20% max HP; tick 2: return 20% max HP)
        d=distance(u["pos"],aim)
        if d>=.03:
            start_pos=u["pos"][:]
            far_pos=advance(start_pos,aim,7.5)
            far_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(far_pos,(WIDTH,HEIGHT))]
            wt_hit=wall_entry(state,start_pos,far_pos,RADIUS,walk=True,ignore_water=True)
            if wt_hit<=1.0:
                far_pos=[start_pos[i]+(far_pos[i]-start_pos[i])*max(0.0,wt_hit-0.05) for i in range(2)]
            for eid,enemy in alive.items():
                if eid[0]!=side and circle_t(start_pos,far_pos,enemy["pos"],radius=RADIUS+0.6) is not None:
                    hits[eid]=hits.get(eid,0)+round(roster_stats(enemy["hero"])[0]*0.20*h_mult)
            if state["mode"]=="heist":
                esafe=state["heist_state"]["safes"][other(side)]
                if circle_t(start_pos,far_pos,esafe["pos"],radius=1.1) is not None:
                    damage_safe(state, other(side), round(2000*h_mult), tick)
            # Physically move Colette to far_pos on outbound tick, schedule return tick!
            u["pos"]=[round(c,3) for c in far_pos]
            u["colette_return"]={"to":start_pos,"at":tick+2,"h_mult":h_mult}
        return
    if u["hero"]=="hank":
        # Hank Super: 6-way radial torpedoes (2640 dmg each) + heal 50% missing HP
        missing=max(0,max_hp-u["hp"])
        u["hp"]=min(max_hp,u["hp"]+round(missing*0.50))
        for k in range(6):
            ang=k*(math.pi/3.0)
            vec=[math.cos(ang),math.sin(ang)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":11.0,"reach":11.0,
                            "speed":14.0,"damage":round(2640*h_mult),"side":side,"owner":uid,"hero":"hank",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":True,"hyper":h_mult>1.0})
        return
    if u["hero"]=="gray":
        # Gray Super: bidirectional portal pair + instant teleport to destination
        start_pos=u["pos"][:]
        dest_pos=advance(start_pos,aim,min(7.0,distance(start_pos,aim)))
        dest_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(dest_pos,(WIDTH,HEIGHT))]
        if wall_entry(state,dest_pos,dest_pos,RADIUS,walk=True)>1:
            u["pos"]=[round(c,3) for c in dest_pos]
            u["portal_cd"]=tick+10
            state["portals"]=[p for p in state.get("portals",[]) if p.get("owner")!=uid]
            state.setdefault("portals",[]).append({
                "a":[round(start_pos[0],2),round(start_pos[1],2)],
                "b":[round(dest_pos[0],2),round(dest_pos[1],2)],
                "side":side,"owner":uid,"until":999999,"cd_until":tick+12,"locked":[uid],
            })
            u["portal_cd"]=tick+12
        return
    if u["hero"] in ("cordelius","charlie"):
        # Cordelius Shadow Realm / Charlie Cocoon projectile super
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":8.5,"reach":8.5,
                            "speed":16.0,"damage":round(800*h_mult) if u["hero"]=="charlie" else 0,
                            "side":side,"owner":uid,"hero":u["hero"],
                            "over_wall":u["hero"]=="cordelius","pierce":False,"bounces":0,"hit":[],
                            "is_super":True,"hyper":h_mult>1.0,"super_special":u["hero"]})
        return
    if u["hero"]=="tick":
        # Tick Super: chasing explosive Tick Head summon (4400 HP, 3.5 spd, 4000 AoE suicide blast)
        impact=advance(u["pos"],aim,min(3.5,distance(u["pos"],aim)))
        impact=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(impact,(WIDTH,HEIGHT))]
        state["summons"]=[sm for sm in state.get("summons",[]) if sm.get("owner")!=uid]
        state.setdefault("summons",[]).append({
            "kind":"tick_head","side":side,"owner":uid,"pos":impact,"hp":round(4400*h_mult),"max_hp":round(4400*h_mult),
            "speed":3.5,"range":1.5,"dmg":round(4000*h_mult),"cd":1,"next_atk":tick+1,"over_wall":False,
        })
        return
    if u["hero"]=="colt":
        # Colt Super: authentic 12-bullet wall-breaking piercing burst fired sequentially from muzzle
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            break_terrain(state,advance(u["pos"],aim,min(reach*.6,d)),1.8*h_mult)
            per_b=round(640*h_mult)
            for bi in range(12):
                bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach*1.3,"reach":reach*1.3,
                                "speed":max(18,speed*1.3),"damage":per_b,"side":side,"owner":uid,"hero":"colt",
                                "over_wall":False,"pierce":True,"bounces":0,"hit":[],"is_super":True,"hyper":h_mult>1.0,
                                "start_tick":tick+(bi//3),"break_wall":True})
        return
    if u["hero"]=="mortis":
        # Mortis Super: piercing over-wall bat swarm healing 125% of damage dealt!
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":9.5,"reach":9.5,
                            "speed":14.0,"damage":round(1800*h_mult),"side":side,"owner":uid,"hero":"mortis",
                            "over_wall":True,"pierce":True,"bounces":0,"hit":[],"is_super":True,"hyper":h_mult>1.0,
                            "lifesteal_ratio":1.25})
        return
    if u["hero"]=="surge":
        # Surge Super: short leap + AoE slam + upgrade stage (0->1->2->3)
        target_pos=advance(u["pos"],aim,min(2.6,distance(u["pos"],aim)))
        target_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(target_pos,(WIDTH,HEIGHT))]
        if wall_entry(state,target_pos,target_pos,RADIUS,walk=True)>1:
            u["pos"]=[round(c,3) for c in target_pos]
        u["surge_stage"]=min(3,u.get("surge_stage",0)+1)
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(u["pos"],enemy["pos"])<=2.4*h_mult:
                hits[eid]=hits.get(eid,0)+round(2000*h_mult)
        return
    if u["hero"]=="rey":
        # Rey Super: shield + lock-on multi-target sniper shots at up to 3 visible enemies
        u["shield_until"]=max(u.get("shield_until",0),tick+8)
        vis_enemies=[(distance(u["pos"],e["pos"]),eid,e) for eid,e in alive.items()
                     if eid[0]!=side and is_detected(state,eid,side) and distance(u["pos"],e["pos"])<=reach*1.2]
        vis_enemies.sort()
        for idx,(_,eid,e) in enumerate(vis_enemies[:3]):
            d=max(.03,distance(u["pos"],e["pos"]))
            vec=[(e["pos"][i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":reach*1.25,"reach":reach*1.25,
                            "speed":18.0,"damage":round(2000*h_mult),"side":side,"owner":uid,"hero":"rey",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":True,"hyper":h_mult>1.0,
                            "start_tick":tick+idx})
        return
    if u["hero"]=="ruby":
        # Ruby Super: anti-mobility root field (3.4 tiles, 3.6s) + orbiting %max-HP dmg (12%/s)
        impact=advance(u["pos"],aim,min(reach,distance(u["pos"],aim)))
        state.setdefault("zones",[]).append({
            "pos":[round(impact[0],2),round(impact[1],2)],"r":round(3.4*h_mult,2),"side":side,"kind":"root",
            "until":tick+round(18*h_mult),"dps":0,"max_hp_pct":0.12*h_mult,"owner":uid,
        })
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(impact,enemy["pos"])<=3.4*h_mult:
                hits[eid]=hits.get(eid,0)+round(roster_stats(enemy["hero"])[0]*0.12*h_mult)
                enemy["root_until"]=max(enemy.get("root_until",0),tick+8)
        return
    if u["hero"] in ("nita","jessie","penny","mrp","eve","sirius","juju","lola"):
        # Authentic persistent summons
        impact=advance(u["pos"],aim,min(reach*0.95,distance(u["pos"],aim)))
        impact=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(impact,(WIDTH,HEIGHT))]
        state["summons"]=[sm for sm in state.get("summons",[]) if sm.get("owner")!=uid]
        h=u["hero"]
        if h=="nita":
            sms=[{"kind":"bear","side":side,"owner":uid,"pos":impact,"hp":round(8000*h_mult),"max_hp":round(8000*h_mult),
                  "speed":2.4,"range":1.5,"dmg":round(800*h_mult),"cd":3,"next_atk":tick+2,"over_wall":False}]
        elif h=="jessie":
            sms=[{"kind":"turret","side":side,"owner":uid,"pos":impact,"hp":round(6600*h_mult),"max_hp":round(6600*h_mult),
                  "speed":0.0,"range":8.0,"dmg":round(520*h_mult),"cd":2,"next_atk":tick+2,"over_wall":False}]
        elif h=="penny":
            sms=[{"kind":"mortar","side":side,"owner":uid,"pos":impact,"hp":round(5600*h_mult),"max_hp":round(5600*h_mult),
                  "speed":0.0,"range":11.0,"dmg":round(2400*h_mult),"cd":12,"next_atk":tick+5,"over_wall":True}]
        elif h=="mrp":
            sms=[{"kind":"porter","side":side,"owner":uid,"pos":impact,"hp":round(3000*h_mult),"max_hp":round(3000*h_mult),
                  "speed":2.3,"range":4.5,"dmg":round(760*h_mult),"cd":5,"next_atk":tick+2,"over_wall":False}]
        elif h=="eve":
            sms=[{"kind":"hatchling","side":side,"owner":uid,"pos":[max(RADIUS,min(WIDTH-RADIUS,impact[0]+off)),impact[1]],
                  "hp":round(2200*h_mult),"max_hp":round(2200*h_mult),
                  "speed":3.0,"range":1.4,"dmg":round(900*h_mult),"cd":4,"next_atk":tick+2,"over_wall":False} for off in (-0.5,0.5)]
        elif h=="sirius":
            sms=[{"kind":"shadow","side":side,"owner":uid,"pos":impact,"hp":round(5000*h_mult),"max_hp":round(5000*h_mult),
                  "speed":2.5,"range":5.0,"dmg":round(1100*h_mult),"cd":5,"next_atk":tick+2,"over_wall":False}]
        elif h=="juju":
            sms=[{"kind":"doll","side":side,"owner":uid,"pos":impact,"hp":round(6400*h_mult),"max_hp":round(6400*h_mult),
                  "speed":2.3,"range":4.5,"dmg":round(1200*h_mult),"cd":5,"next_atk":tick+2,"over_wall":False}]
        else:  # lola ego
            sms=[{"kind":"ego","side":side,"owner":uid,"pos":impact,"hp":round(4800*h_mult),"max_hp":round(4800*h_mult),
                  "speed":2.2,"range":7.5,"dmg":round(1400*h_mult),"cd":5,"next_atk":tick+2,"over_wall":False}]
        state.setdefault("summons",[]).extend(sms)
        return
    if u["hero"]=="doug":
        # Doug Super: hot-dog revive mark on self or lowest-HP nearby ally (5.0s)
        cands=[(ally["hp"]/max(1,roster_stats(ally["hero"])[0]),oid,ally) for oid,ally in alive.items()
               if oid[0]==side and distance(u["pos"],ally["pos"])<=4.8*h_mult]
        if cands:
            _,oid,ally=min(cands)
            ally.setdefault("marks",{})["doug"]={"by":uid,"until":tick+round(25*h_mult)}
        return
    if u["hero"] in ("belle","vince","cosmo"):
        # Mark-applying projectile super
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach*1.25,"reach":reach*1.25,
                            "speed":max(16,speed*1.25),"damage":round(damage*0.85),"side":side,"owner":uid,"hero":u["hero"],
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":True,"hyper":h_mult>1.0,
                            "apply_mark":u["hero"]})
        return
    if stype=="heal":
        for oid,ally in alive.items():
            if oid[0]==side and distance(u["pos"],ally["pos"])<=4.8*h_mult:
                ahp=roster_stats(ally["hero"])[0]
                ally["hp"]=min(ahp,ally["hp"]+round(ahp*.34*h_mult))
        return
    if stype=="shield":
        for oid,ally in alive.items():
            if oid[0]==side and distance(u["pos"],ally["pos"])<=3.2*h_mult:
                ally["shield_until"]=max(ally.get("shield_until",0),tick+round(18*h_mult))
        return
    if stype=="dash":
        if not start_rush(u, aim, min(4.6*h_mult, distance(u["pos"], aim)), damage, h_mult):
            resolve_rush_landing(state, uid, u, alive, hits, damage, h_mult, tick)
        return
    if stype=="leap":
        target_pos=advance(u["pos"],aim,min(4.6*h_mult,distance(u["pos"],aim)))
        target_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(target_pos,(WIDTH,HEIGHT))]
        if wall_entry(state,target_pos,target_pos,RADIUS,walk=True,ignore_water="water_walk" in hero_mechs(u["hero"]))>1:
            u["pos"]=[round(c,3) for c in target_pos]
        resolve_rush_landing(state, uid, u, alive, hits, damage, h_mult, tick, grounded=False)
        return
    if stype=="pierce_beam":
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            if u["hero"] in WALL_BREAKERS:
                break_terrain(state,advance(u["pos"],aim,min(reach*.6,d)),1.8*h_mult)
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach*1.35,"reach":reach*1.35,
                            "speed":max(18,speed*1.35),"damage":round(damage*1.6),"side":side,"owner":uid,"hero":u["hero"],
                            "over_wall":True,"pierce":True,"bounces":0,"hit":[],"is_super":True,"hyper":h_mult>1.0})
        return
    # burst / summon: AoE strike at aim within reach
    impact=advance(u["pos"],aim,min(reach*1.1,distance(u["pos"],aim)))
    if u["hero"] in WALL_BREAKERS:
        break_terrain(state,impact,2.2*h_mult)
    if state["mode"]=="heist":
        esafe=state["heist_state"]["safes"][other(side)]
        if distance(impact,esafe["pos"])<=2.4*h_mult:
            damage_safe(state, other(side), round(damage*1.5), tick)
    for eid,enemy in alive.items():
        if eid[0]!=side and distance(impact,enemy["pos"])<=2.1*h_mult:
            hits[eid]=hits.get(eid,0)+round(damage*(1.35 if stype=="summon" else 1.5))


def _spawn_shot(state, uid, u, aim, alive, bullets, tick, hits=None, full_ammo_shot=False):
    _,_,reach,damage,speed,_=roster_stats(u["hero"])
    sp=hero_sp(u["hero"])
    # Bea supercharged bee sting (4400 dmg after landing a normal shot)
    bea_super_shot=False
    if u["hero"]=="bea" and u.get("bea_charged"):
        damage=4400
        u["bea_charged"]=False
        bea_super_shot=True
    # Star Power authentic effects (from real build data, zero fake role defaults!)
    if sp=="range_passive":
        reach+=0.60
    elif sp=="damage_passive":
        damage=round(damage*1.10)
    elif sp=="attack_heal":
        # Barley Medical Use: heals 480 HP per attack cast
        mhp_u=roster_stats(u["hero"])[0]
        u["hp"]=min(mhp_u,u["hp"]+480)
    # Damage Gear: +15% damage when below 50% HP
    if "damage" in u.get("gears",()) and u["hp"]<roster_stats(u["hero"])[0]*0.50:
        damage=round(damage*1.15)
    if u["hero"]=="surge" and u.get("surge_stage",0)>=2:
        reach+=2.0  # Surge Stage 2+ bonus range
    if u["hero"]=="my" and abs(u.get("vel",[0,0])[0])<0.05 and abs(u.get("vel",[0,0])[1])<0.05:
        reach+=2.0  # Mandy Focus bonus range when stationary
    if u.get("boost_until",0)>tick:
        damage=round(damage*1.15)
        reach+=1.0  # Tactical boost gadget (e.g. Clay Pigeons)
    # 8-Bit damage_buff turret aura (+35% damage while inside friendly damage_buff zone)
    if any(z["kind"]=="damage_buff" and z["side"]==uid[0] and distance(u["pos"],z["pos"])<=z["r"] for z in state.get("zones",[])):
        damage=round(damage*1.35)
    is_hyper=u.get("hyper_until",0)>tick
    if is_hyper:
        damage=round(damage*1.20)
    mechs=hero_mechs(u["hero"])
    # True self-centered circular AOE heroes (Hank 4.5 bubble, Jacky 3.3 quake, Doug 3.3 splash)
    if u["hero"] in ("hank","jacky","doug") and hits is not None:
        side=uid[0]
        if u["hero"]=="doug":
            for oid,ally in alive.items():
                if oid[0]==side and oid!=uid and distance(u["pos"],ally["pos"])<=reach:
                    ahp=roster_stats(ally["hero"])[0]
                    ally["hp"]=min(ahp,ally["hp"]+round(damage*.60))
        hit_any=False
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(u["pos"],enemy["pos"])<=reach:
                edmg=damage
                if "belle" in enemy.get("marks",{}): edmg*=1.35
                if enemy.get("shield_until",0)>tick: edmg*=.55
                if enemy.get("hyper_until",0)>tick: edmg*=.80
                if "rt" in enemy.get("marks",{}) and enemy["marks"]["rt"].get("by","")[:1]==side:
                    enemy["marks"].pop("rt",None)
                    edmg+=1400
                hits[eid]=hits.get(eid,0)+round(edmg)
                if inside_cover(state,enemy["pos"]):
                    enemy["reveal_until"]=max(enemy.get("reveal_until",0),tick+REVEAL_TICKS)
                hit_any=True
        if hit_any:
            add_charge(u, 26)
        return
    # Mortis authentic shovel dash: dashes forward along aim, damaging all enemies in path
    if u["hero"]=="mortis" and hits is not None:
        d=distance(u["pos"],aim)
        if d>=.03:
            start_pos=u["pos"][:]
            dash_end=advance(start_pos,aim,min(reach,2.7))
            dash_end=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(dash_end,(WIDTH,HEIGHT))]
            wt_hit=wall_entry(state,start_pos,dash_end,RADIUS,walk=True)
            if wt_hit<=1.0:
                dash_end=[start_pos[i]+(dash_end[i]-start_pos[i])*max(0.0,wt_hit-0.05) for i in range(2)]
            u["pos"]=[round(c,3) for c in dash_end]
            hit_any=False
            for eid,enemy in alive.items():
                if eid[0]!=uid[0] and circle_t(start_pos,dash_end,enemy["pos"],radius=RADIUS+0.55) is not None:
                    edmg=damage*(1.35 if "belle" in enemy.get("marks",{}) else 1.0)
                    if enemy.get("shield_until",0)>tick: edmg*=.55
                    if enemy.get("hyper_until",0)>tick: edmg*=.80
                    hits[eid]=hits.get(eid,0)+round(edmg)
                    hit_any=True
            if hit_any:
                add_charge(u, 22)
        return
    d=distance(u["pos"],aim)
    if d<.03: return
    direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
    if "ally_heal" in mechs:
        # Directional ally heal: ally MUST be in front along aim ray (dot>=0.75, perp<=1.2)
        partner_only = {"ruby": "rey", "rey": "ruby"}.get(u["hero"])
        damaged=[]
        for oid,o in alive.items():
            if oid[0]!=uid[0] or oid==uid or o["hp"]>=roster_stats(o["hero"])[0]: continue
            if partner_only is not None and o["hero"]!=partner_only: continue
            dx,dy=o["pos"][0]-u["pos"][0],o["pos"][1]-u["pos"][1]
            od=math.hypot(dx,dy)
            if od<.01 or od>reach: continue
            proj=dx*direction[0]+dy*direction[1]
            perp=abs(dx*direction[1]-dy*direction[0])
            if proj/od>=0.75 and perp<=1.2:
                # Non-thrower healers (e.g. Ruby/Rey/Byron) CANNOT heal through walls!
                if "over_wall" in mechs or line_of_fire(state,u["pos"],o["pos"]):
                    damaged.append((o["hp"]/roster_stats(o["hero"])[0],oid,o))
        if damaged:
            _,oid,ally=min(damaged)
            ahp=roster_stats(ally["hero"])[0]
            ally["hp"]=min(ahp,ally["hp"]+round(damage*.45))
    # Colt authentic 6-bullet burst fired sequentially from muzzle (never behind!)
    if u["hero"]=="colt":
        per_bullet=round(720*(damage/max(1,roster_stats("colt")[3])))
        for bi in range(6):
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach,"reach":reach,"speed":speed,
                            "damage":per_bullet,"side":uid[0],"owner":uid,"hero":"colt",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "bea_super_shot":False,"aoe_r":0.0,"spawn_zone":None,"knockback":0.0,"charge_gain":6,
                            "start_tick":tick+(bi//2)})
        return
    # Stu 2-shot burst where a single hit fully charges Super (100%)
    if u["hero"]=="stu":
        per_b=round(damage*0.5)
        for bi in range(2):
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach,"reach":reach,"speed":speed,
                            "damage":per_b,"side":uid[0],"owner":uid,"hero":"stu",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "bea_super_shot":False,"aoe_r":0.0,"spawn_zone":None,"knockback":0.0,"charge_gain":100,
                            "start_tick":tick+bi})
        return
    # Authentic multi-pellet fan shots (Shelly 5, Bull 5, Crow 3, Leon 4)
    fan_cfg={"shelly":(5,0.42,600,6),"bull":(5,0.48,880,6),"crow":(3,0.30,640,9),"leon":(4,0.22,960,7)}.get(u["hero"])
    if fan_cfg is not None:
        n_pel,spread,base_p,cg=fan_cfg
        scale=damage/max(1,roster_stats(u["hero"])[3])
        per_p=round(base_p*scale)
        base_ang=math.atan2(direction[1],direction[0])
        for pi in range(n_pel):
            ang=base_ang+(pi-(n_pel-1)/2.0)*(spread/max(1,n_pel-1))
            vec=[math.cos(ang),math.sin(ang)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":reach,"reach":reach,"speed":speed,
                            "damage":per_p,"side":uid[0],"owner":uid,"hero":u["hero"],
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "bea_super_shot":False,"aoe_r":0.0,"spawn_zone":None,"knockback":0.0,"charge_gain":cg})
        return
    # Juju terrain-affinity basic attack: grass -> +2.5 range, water -> slow, ground -> +20% dmg
    juju_slow=False
    if u["hero"]=="juju":
        if inside_cover(state,u["pos"]):
            reach+=2.5
        elif any(x<=u["pos"][0]<=x+w and y<=u["pos"][1]<=y+h for x,y,w,h in state["geometry"].get("water",[])):
            juju_slow=True
        else:
            damage=round(damage*1.20)
    # Tick authentic 3-mine cluster spread around target point (mines linger 2.0s on ground & detonate when stepped on!)
    if u["hero"]=="tick":
        target_pt=advance(u["pos"],aim,min(reach,d))
        for mi in range(3):
            ang=mi*(2*math.pi/3.0)
            pt=[max(RADIUS,min(WIDTH-RADIUS,target_pt[0]+math.cos(ang)*1.1)),
                max(RADIUS,min(HEIGHT-RADIUS,target_pt[1]+math.sin(ang)*1.1))]
            md=max(.03,distance(u["pos"],pt))
            mvec=[(pt[i]-u["pos"][i])/md for i in range(2)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":mvec,"left":md,"reach":reach,"speed":speed,
                            "damage":round(damage*0.46),"side":uid[0],"owner":uid,"hero":"tick",
                            "over_wall":True,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "aoe_r":0.0,"spawn_zone":("mine",1.2,10,round(damage*0.46)),"charge_gain":10})
        return
    # Chester authentic 1-2-3-4 bell cycle
    if u["hero"]=="chester":
        n_bells=u.get("chester_stage",1)
        u["chester_stage"]=(n_bells%4)+1
        base_ang=math.atan2(direction[1],direction[0])
        per_b=round(1280*(damage/max(1,roster_stats("chester")[3])))
        for bi in range(n_bells):
            ang=base_ang+(0.0 if n_bells==1 else (bi-(n_bells-1)/2.0)*(0.36/max(1,n_bells-1)))
            vec=[math.cos(ang),math.sin(ang)]
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":vec,"left":reach,"reach":reach,"speed":speed,
                            "damage":per_b,"side":uid[0],"owner":uid,"hero":"chester",
                            "over_wall":False,"pierce":False,"bounces":0,"hit":[],"is_super":False,"hyper":is_hyper,
                            "charge_gain":10})
        return
    # Ground-zone & true AOE splash metadata for throwers/zone-creators
    aoe_r=0.0
    spawn_zone=None
    h=u["hero"]
    if h=="barley":
        aoe_r=1.6; spawn_zone=("damage",1.6,10,1100)
    elif h=="berry":
        aoe_r=1.6; spawn_zone=("heal_damage",1.6,20,850)
    elif h=="brock":
        aoe_r=1.2; spawn_zone=("damage",1.2,10,600)
    elif h in ("dynamike","grom","sprout","larrylawrie","juju","willow","ziggy"):
        aoe_r=1.5
    elif h=="surge" and u.get("surge_stage",0)>=3:
        aoe_r=1.6  # Surge Stage 3 split splash
    flight_dist=min(reach,d) if (aoe_r>0 and "over_wall" in mechs) else reach
    bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":flight_dist,"reach":reach,"speed":speed,
                    "damage":damage,"side":uid[0],"owner":uid,"hero":h,
                    "over_wall":"over_wall" in mechs,"pierce":"pierce" in mechs,
                    "bounces":1 if "bounce" in mechs else 0,"hit":[],"is_super":False,"hyper":is_hyper,
                    "bea_super_shot":bea_super_shot,"aoe_r":aoe_r,"spawn_zone":spawn_zone,
                    "knockback":1.8 if (h=="bibi" and full_ammo_shot) else 0.0,
                    "chain_left":2 if h=="jessie" else 0,
                    "penny_splash":h=="penny",
                    "super_slow":8 if juju_slow else 0})


def combat_tick(state,actions):
    tick=state["tick"]+1
    state["tick"]=tick
    for uid,u in state["units"].items():
        if u["revive"] is not None and u["revive"]<=tick:
            u.update(hp=roster_stats(u["hero"])[0],pos=spawn(uid,state),vel=[0.0,0.0],ammo=max_ammo(u["hero"]),revive=None,
                     gear_shield=900 if "shield" in u.get("gears",()) else 0,band_aid_cd=0,
                     shield_until=0,slow_until=0,stun_until=0,mute_until=0,speed_until=0,
                     poison_ticks=0,poison_dmg=0,reveal_until=0,stealth_until=0,
                     root_until=0,last_combat_tick=tick,pending_shot=None,
                     hyper_until=0,boost_until=0,bea_charged=False,surge_stage=0,
                     freeze=0,last_freeze_tick=0,chester_stage=1,realm_until=0,cocoon_hp=0,cocoon_until=0,portal_cd=0,colette_return=None,doug_revive_at=0,marks={})
            if "start_charged" in hero_mechs(u["hero"]):
                u["super"]=100
    # Complete Doug 2.0s delayed full-HP revives & exclude reviving units from active combat
    for uid,u in state["units"].items():
        if u.get("doug_revive_at",0)>0 and tick>=u["doug_revive_at"]:
            u["doug_revive_at"]=0
            u["hp"]=roster_stats(u["hero"])[0]
            u["shield_until"]=max(u.get("shield_until",0),tick+5)
            u["last_combat_tick"]=tick
    alive={uid:u for uid,u in state["units"].items() if u["hp"]>0 and u.get("doug_revive_at",0)==0}
    hits = {}
    rushing = set()
    for uid,u in alive.items():
        mechs=hero_mechs(u["hero"])
        if "auto_charge" in mechs:
            add_charge(u, 1.6)
        if "near_charge" in mechs and any(oid[0]!=uid[0] and distance(u["pos"],o["pos"])<=4.5 for oid,o in alive.items()):
            add_charge(u, 2.5)
        # Hank/Angelo cannot naturally heal while charging a shot
        if u.get("pending_shot") is not None and u["hero"] in CHARGE_HEROES:
            u["last_combat_tick"]=tick
        # Leon Invisiheal Star Power: heals 1000 HP/s ONLY while invisible!
        if hero_sp(u["hero"])=="stealth_heal" and u.get("stealth_until",0)>tick and tick%5==0:
            mhp=roster_stats(u["hero"])[0]
            u["hp"]=min(mhp,u["hp"]+1000)
        # Expire Charlie cocoon if timer elapsed
        if u.get("cocoon_hp",0)>0 and tick>=u.get("cocoon_until",0):
            u["cocoon_hp"]=0
            u["cocoon_until"]=0
        # Inside Charlie cocoon: block natural HP regen and ammo reload!
        if u.get("cocoon_hp",0)>0:
            u.pop("rush", None)
            u["last_combat_tick"]=tick
            u["reload_tick"]=max(u.get("reload_tick",0),tick+1)
            u["vel"]=[0.0,0.0]
            u["pending_shot"]=None
            continue
        # Lou freeze meter decays (-15/s) after 3.0s (15 ticks) without taking freeze
        if u.get("freeze",0)>0 and tick-u.get("last_freeze_tick",0)>=15 and tick%5==0:
            u["freeze"]=max(0,u["freeze"]-15)
        if u.get("stun_until",0)>tick:
            u.pop("rush", None)
            u["vel"]=[0.0,0.0]
            u["pending_shot"]=None
            continue
        if u.get("root_until",0)>tick:
            u.pop("rush", None)
            u["vel"]=[0.0,0.0]
            continue
        if "rush" in u:
            rushing.add(uid)
            tick_rush(state, uid, u, alive, hits, tick)
            continue
        dest=actions.get(uid,{}).get("move_to")
        if dest is None:
            u["vel"]=[0.0,0.0]
            continue
        origin=u["pos"]
        spd_mult=(.72 if u.get("slow_until",0)>tick else 1.0)
        sp_t=hero_sp(u["hero"])
        if sp_t=="speed_passive": spd_mult*=1.13
        elif sp_t=="stealth_speed" and u.get("stealth_until",0)>tick: spd_mult*=1.30  # Leon Smoke Trails ONLY while invisible!
        if "speed" in u.get("gears",()) and inside_cover(state,u["pos"]): spd_mult*=1.15  # Authentic Speed Gear in bushes!
        if u.get("speed_until",0)>tick: spd_mult*=1.30
        if u["hero"]=="surge" and u.get("surge_stage",0)>=1: spd_mult*=1.20
        if u["hero"]=="cordelius" and in_realm(u,tick): spd_mult*=1.20
        if u.get("hyper_until",0)>tick: spd_mult*=1.24
        speed=roster_stats(u["hero"])[1]*spd_mult
        dest=[max(RADIUS,min(bound-RADIUS,d)) for d,bound in zip(dest,(WIDTH,HEIGHT))]
        next_pos=advance(origin,dest,speed*DT)
        if not can_move(state,origin,next_pos,u["hero"]):
            options=([next_pos[0],origin[1]],[origin[0],next_pos[1]])
            next_pos=min((p for p in options if can_move(state,origin,p,u["hero"])),key=lambda pos:distance(pos,dest),default=origin)
        u["vel"]=[round((next_pos[0]-origin[0])/DT,3),round((next_pos[1]-origin[1])/DT,3)]
        u["pos"]=[round(c,3) for c in next_pos]

    # Evaluate the recovery bonus after resolving this tick's movement.
    for u in alive.values():
        elapsed = tick - u.get("last_combat_tick", 0)
        if u.get("cocoon_hp", 0) > 0 or elapsed < REGEN_DELAY_TICKS or (elapsed - REGEN_DELAY_TICKS) % 5:
            continue
        max_hp = roster_stats(u["hero"])[0]
        gears = u.get("gears", ())
        if u["hp"] < max_hp:
            rate = 0.195 if "health" in gears and not any(u["vel"]) else 0.13
            u["hp"] = min(max_hp, u["hp"] + round(max_hp * rate))
        elif "shield" in gears and u.get("gear_shield", 0) < 900:
            u["gear_shield"] = min(900, u.get("gear_shield", 0) + 90)

    separate_units(state,alive)
    # Process Gray bidirectional portals (allies ONLY, portal built-in CD + must leave & re-step to trigger)
    active_portals=[pt for pt in state.get("portals",[]) if pt["until"]>tick]
    for pt in active_portals:
        locked=set(pt.get("locked",()))
        for uid,u in alive.items():
            if uid[0]!=pt["side"] or u.get("cocoon_hp",0)>0: continue
            on_a=distance(u["pos"],pt["a"])<=0.9
            on_b=distance(u["pos"],pt["b"])<=0.9
            if not on_a and not on_b:
                locked.discard(uid)
                continue
            # Must step off and re-enter after teleport, and wait for portal built-in CD
            if uid in locked or tick<pt.get("cd_until",0) or tick<u.get("portal_cd",0):
                continue
            if on_a:
                u["pos"]=list(pt["b"])
            else:
                u["pos"]=list(pt["a"])
            pt["cd_until"]=tick+12  # 2.4s built-in portal CD
            u["portal_cd"]=tick+12
            locked.add(uid)
        pt["locked"]=sorted(locked)
    state["portals"]=active_portals
    # Settle active Ground Zones (damage, slow_damage, heal_damage, heal, stealth, damage_buff, root, mine)
    next_zones=[]
    for z in state.get("zones",[]):
        zk,zr,zpos,zside,zdps=z["kind"],z["r"],z["pos"],z["side"],z["dps"]
        if zk=="mine":
            # Tick lingering mine: triggers immediately if non-realm enemy steps on it, or explodes on expiry
            stepped=[eid for eid,enemy in alive.items() if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr]
            if stepped or tick>=z["until"]:
                for eid,enemy in alive.items():
                    if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr+0.25:
                        hits[eid]=hits.get(eid,0)+zdps
                if state["mode"]=="heist":
                    esafe=state["heist_state"]["safes"][other(zside)]
                    if distance(esafe["pos"],zpos)<=zr+0.85:
                        damage_safe(state,other(zside),zdps,tick)
            else:
                next_zones.append(z)
            continue
        if z["until"]<=tick:
            continue
        next_zones.append(z)
        if zk=="stealth":
            for oid,ally in alive.items():
                if oid[0]==zside and not in_realm(ally,tick) and distance(ally["pos"],zpos)<=zr:
                    ally["stealth_until"]=max(ally.get("stealth_until",0),tick+3)
        elif zk=="root":
            for eid,enemy in alive.items():
                if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr:
                    enemy["root_until"]=max(enemy.get("root_until",0),tick+3)
                    if tick%5==0 and z.get("max_hp_pct",0)>0:
                        edmg=roster_stats(enemy["hero"])[0]*z["max_hp_pct"]
                        if enemy.get("shield_until",0)>tick: edmg*=.55
                        if enemy.get("hyper_until",0)>tick: edmg*=.80
                        hits[eid]=hits.get(eid,0)+round(edmg)
        if tick%5==0 and zdps>0:
            if zk in ("damage","slow_damage","heal_damage"):
                for eid,enemy in alive.items():
                    if eid[0]!=zside and not in_realm(enemy,tick) and distance(enemy["pos"],zpos)<=zr:
                        edmg=zdps*(1.35 if "belle" in enemy.get("marks",{}) else 1.0)
                        if enemy.get("shield_until",0)>tick: edmg*=.55
                        if enemy.get("hyper_until",0)>tick: edmg*=.80
                        hits[eid]=hits.get(eid,0)+round(edmg)
                        if zk=="slow_damage":
                            enemy["slow_until"]=max(enemy.get("slow_until",0),tick+7)
                            # Lou ice zone builds freeze meter (+25/s -> 100 stuns for 1.4s!)
                            if z.get("owner") and state["units"].get(z["owner"],{}).get("hero")=="lou":
                                enemy["freeze"]=enemy.get("freeze",0)+25
                                enemy["last_freeze_tick"]=tick
                                if enemy["freeze"]>=100:
                                    enemy["freeze"]=0
                                    enemy["stun_until"]=max(enemy.get("stun_until",0),tick+7)
                                    enemy["pending_shot"]=None
                        if inside_cover(state,enemy["pos"]):
                            enemy["reveal_until"]=max(enemy.get("reveal_until",0),tick+REVEAL_TICKS)
                if state["mode"]=="heist":
                    esafe=state["heist_state"]["safes"][other(zside)]
                    if distance(esafe["pos"],zpos)<=zr+0.85:
                        damage_safe(state, other(zside), round(zdps*0.5), tick)
            if zk in ("heal","heal_damage"):
                for oid,ally in alive.items():
                    if oid[0]==zside and not in_realm(ally,tick) and distance(ally["pos"],zpos)<=zr:
                        ahp=roster_stats(ally["hero"])[0]
                        ally["hp"]=min(ahp,ally["hp"]+zdps)
    state["zones"]=next_zones
    bullets=state["bullets"]
    # Step persistent summons (Nita bear, Jessie turret, Penny mortar)
    active_summons=[sm for sm in state.get("summons",[]) if sm["hp"]>0]
    for sm in active_summons:
        sside=sm["side"]
        enemies=[(eid,e) for eid,e in alive.items() if eid[0]!=sside and is_detected(state,eid,sside)]
        target_pt=None
        target_eid=None
        if enemies:
            target_eid,te=min(enemies,key=lambda p:distance(sm["pos"],p[1]["pos"]))
            target_pt=te["pos"]
        elif state["mode"]=="heist":
            target_pt=state["heist_state"]["safes"][other(sside)]["pos"]
        if target_pt is not None:
            dist_t=distance(sm["pos"],target_pt)
            if sm["speed"]>0 and dist_t>sm["range"]*0.85:
                nxt=advance(sm["pos"],target_pt,sm["speed"]*DT)
                nxt=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(nxt,(WIDTH,HEIGHT))]
                if can_move(state,sm["pos"],nxt):
                    sm["pos"]=[round(c,3) for c in nxt]
                dist_t=distance(sm["pos"],target_pt)
            if dist_t<=sm["range"] and tick>=sm["next_atk"]:
                sm["next_atk"]=tick+sm["cd"]
                owner_u=state["units"].get(sm.get("owner"))
                pet_dmg=sm["dmg"]
                if sm["kind"]=="tick_head":
                    # Tick Head suicide AoE explosion + wall break!
                    break_terrain(state,sm["pos"],2.0)
                    for eid,enemy in alive.items():
                        if eid[0]!=sside and distance(sm["pos"],enemy["pos"])<=2.4:
                            hits[eid]=hits.get(eid,0)+pet_dmg
                    if state["mode"]=="heist":
                        esafe=state["heist_state"]["safes"][other(sside)]
                        if distance(sm["pos"],esafe["pos"])<=2.6:
                            damage_safe(state,other(sside),pet_dmg,tick)
                    sm["hp"]=0
                elif sm["kind"] in ("bear","hatchling"):
                    if target_eid:
                        hits[target_eid]=hits.get(target_eid,0)+pet_dmg
                        # Nita Bear With Me: bear hit heals Nita 800 HP
                        if sm["kind"]=="bear" and owner_u and owner_u["hp"]>0 and hero_sp(owner_u["hero"])=="pet_lifesteal":
                            omhp=roster_stats(owner_u["hero"])[0]
                            owner_u["hp"]=min(omhp,owner_u["hp"]+800)
                    elif state["mode"]=="heist":
                        damage_safe(state,other(sside),pet_dmg,tick)
                else:
                    d=max(.03,dist_t)
                    vec=[(target_pt[i]-sm["pos"][i])/d for i in range(2)]
                    bullets.append({"pos":sm["pos"][:],"origin":sm["pos"][:],"vec":vec,"left":min(sm["range"],dist_t+.5),
                                    "reach":sm["range"],"speed":14.0 if sm["kind"]=="turret" else 8.0,
                                    "damage":pet_dmg,"side":sside,"owner":sm["owner"],"hero":sm["kind"],
                                    "over_wall":sm["over_wall"],"pierce":False,"bounces":0,"hit":[],
                                    "is_super":True,"hyper":False,"aoe_r":1.4 if sm["kind"]=="mortar" else 0.0})
    state["summons"]=active_summons
    for uid,u in alive.items():
        # Expire timed marks & trigger Kaze delayed explosion mark
        umarks=u.get("marks")
        if umarks:
            for mk in list(umarks.keys()):
                mv=umarks[mk]
                if mk=="kaze" and tick>=mv.get("explode_at",999999):
                    hits[uid]=hits.get(uid,0)+mv.get("dmg",2200)
                    umarks.pop(mk,None)
                elif "until" in mv and tick>=mv["until"]:
                    umarks.pop(mk,None)
        if u.get("poison_ticks",0)>0 and tick%5==0:
            hits[uid]=hits.get(uid,0)+u.get("poison_dmg",0)
            u["poison_ticks"]-=1
        # Execute Colette Super return dash (Phase 2 of round-trip)
        cret=u.get("colette_return")
        if cret is not None and tick>=cret["at"]:
            u["colette_return"]=None
            cur_p=u["pos"][:]
            ret_p=cret["to"]
            hm=cret["h_mult"]
            for eid,enemy in alive.items():
                if eid[0]!=uid[0] and circle_t(cur_p,ret_p,enemy["pos"],radius=RADIUS+0.6) is not None:
                    hits[eid]=hits.get(eid,0)+round(roster_stats(enemy["hero"])[0]*0.20*hm)
            if state["mode"]=="heist":
                esafe=state["heist_state"]["safes"][other(uid[0])]
                if circle_t(cur_p,ret_p,esafe["pos"],radius=1.1) is not None:
                    damage_safe(state,other(uid[0]),round(2000*hm),tick)
            u["pos"]=[round(c,3) for c in ret_p]
        cap_ammo=max_ammo(u["hero"])
        if u.get("cocoon_hp",0)<=0 and u["ammo"]<cap_ammo and u["reload_tick"]<=tick:
            u["ammo"]+=1
            u["reload_tick"]=tick+reload_ticks(u["hero"], u.get("gears",()))
        if uid in rushing:
            continue
        # Release any windup/charged pending shot whose timer has elapsed
        ps=u.get("pending_shot")
        if ps is not None and tick>=ps["fire_tick"]:
            u["pending_shot"]=None
            _spawn_shot(state,uid,u,ps["aim"],alive,bullets,tick,hits=hits,full_ammo_shot=ps.get("full_ammo",False))
        # Stunned or cocooned units cannot act, cast gadgets, supers, or fire
        if u.get("cocoon_hp",0)>0 or u.get("stun_until",0)>tick:
            continue
        # Muted units (Otis Super) cannot use Gadgets, Hypercharge, Supers, or fire!
        if u.get("mute_until",0)>tick:
            continue
        order=actions.get(uid,{})
        target=order.get("target")
        # Vision anti-cheat: target tracking ONLY works if target is actually visible to uid's side!
        aim=alive[target]["pos"] if (target in alive and is_detected(state,target,uid[0])) else order.get("aim_at")
        # Explicit Hypercharge activation (disabled inside Cordelius Shadow Realm!)
        if order.get("hyper") and u.get("hyper",0)>=100 and u.get("hyper_until",0)<=tick and not in_realm(u,tick):
            activate_hyper(u, tick)
        # Explicit Gadget activation (disabled inside Cordelius Shadow Realm!)
        if order.get("gadget") and tick>=u.get("gadget_cd",0) and not in_realm(u,tick):
            activate_gadget(state, uid, u, aim or order.get("move_to") or u["pos"], alive, hits, tick)
        # Brawl Ball authentic kicking: carrier must explicitly fire with ammo (>=1) or full Super
        if state["mode"]=="brawlBall" and state["ball_state"].get("carrier")==uid:
            if order.get("fire") and aim is not None and distance(u["pos"],aim)>=.03:
                d=distance(u["pos"],aim)
                if u.get("super",0)>=100:
                    # Super kick: consumes Super (not ammo), faster & breaks walls along path
                    u["super"]=0
                    u["last_combat_tick"]=tick
                    break_terrain(state,advance(u["pos"],aim,min(4.5,d)),1.8)
                    state["ball_state"]["vec"]=[(aim[0]-u["pos"][0])/d*16.0,(aim[1]-u["pos"][1])/d*16.0]
                    state["ball_state"]["carrier"]=None
                    state["ball_state"]["kick_ignore"]=uid
                    state["ball_state"]["kick_until"]=tick+3
                elif u["ammo"]>=1 and tick>=u["next_fire"]:
                    # Normal kick: consumes 1 ammo!
                    if u["ammo"]==cap_ammo: u["reload_tick"]=tick+reload_ticks(u["hero"], u.get("gears",()))
                    u["ammo"]-=1
                    u["next_fire"]=tick+3
                    u["last_combat_tick"]=tick
                    state["ball_state"]["vec"]=[(aim[0]-u["pos"][0])/d*12.5,(aim[1]-u["pos"][1])/d*12.5]
                    state["ball_state"]["carrier"]=None
                    state["ball_state"]["kick_ignore"]=uid
                    state["ball_state"]["kick_until"]=tick+3
            continue
        if u.get("super",0)>=100 and u.get("pending_shot") is None and not in_realm(u,tick):
            stype=hero_super(u["hero"])
            max_hp=roster_stats(u["hero"])[0]
            super_aim=aim or u["pos"]
            if "super" in order:
                # Explicit AI/player control over Super timing
                should_super=bool(order["super"]) and (stype in ("heal","shield") or u["hero"] in STEALTH_HEROES or u["hero"] in ("sy","sandy","8bit","pam","max","jaeyong","emz","rey","surge") or aim is not None)
            else:
                # Legacy auto-super fallback for bots that don't pass explicit "super"
                should_super=False
                if u["hero"] in STEALTH_HEROES or u["hero"] in ("sy","sandy","8bit","pam","max","jaeyong","emz","rey"):
                    should_super=True
                elif stype in ("heal","shield") and (u["hp"]<max_hp*.78 or any(oid[0]==uid[0] and o["hp"]<roster_stats(o["hero"])[0]*.78 for oid,o in alive.items())):
                    should_super=True
                elif stype not in ("heal","shield") and order.get("fire") and aim is not None:
                    should_super=True
                    super_aim=aim
            if should_super:
                u["last_combat_tick"]=tick
                activate_super(state,uid,u,super_aim,alive,hits,bullets,tick)
                if "rush" in u:
                    continue
        if not order.get("fire") or tick<u["next_fire"] or not u["ammo"] or u.get("pending_shot") is not None:
            continue
        if aim is None or distance(u["pos"],aim)<.03: continue
        u["last_combat_tick"]=tick
        if inside_cover(state,u["pos"]):
            u["reveal_until"]=max(u.get("reveal_until",0),tick+REVEAL_TICKS)
        if u.get("stealth_until",0)>tick and u["hero"]!="alli":
            u["stealth_until"]=0
        max_hp,_,_,_,_,interval=roster_stats(u["hero"])
        wt,should_root=hero_windup(u["hero"],u["hp"],max_hp)
        was_full=(u["ammo"]==cap_ammo)
        if was_full: u["reload_tick"]=tick+reload_ticks(u["hero"], u.get("gears",()))
        u["ammo"]-=1
        u["next_fire"]=tick+max(wt+1,math.ceil(interval/DT))
        if wt>0:
            u["pending_shot"]={"fire_tick":tick+wt,"aim":list(aim),"full_ammo":was_full}
            if should_root:
                u["root_until"]=max(u.get("root_until",0),tick+wt)
        else:
            _spawn_shot(state,uid,u,aim,alive,bullets,tick,hits=hits,full_ammo_shot=was_full)
    remaining=[]
    for b in bullets:
        st_tick=b.get("start_tick",0)
        if st_tick>tick:
            # Waiting for staggered burst release from muzzle (never behind caster)
            owner_u=alive.get(b.get("owner"))
            if owner_u:
                b["pos"]=owner_u["pos"][:]
                b["origin"]=owner_u["pos"][:]
                remaining.append(b)
            continue
        length=min(b["left"],b["speed"]*DT)
        a=b["pos"]
        z=[a[i]+b["vec"][i]*length for i in range(2)]
        first=2. if (b.get("over_wall") or b.get("break_wall")) else wall_entry(state,a,z)
        if b.get("break_wall") and wall_entry(state,a,z)<=1.0:
            break_terrain(state,z,1.2)
        already=set(b.get("hit",()))
        target=None
        hit_safe=None
        if state["mode"]=="heist":
            esafe=state["heist_state"]["safes"][other(b["side"])]
            when=circle_t(a,z,esafe["pos"],radius=.85)
            if when is not None and when<first:
                first,hit_safe=when,other(b["side"])
        hit_radius=RADIUS+(0.15 if b.get("hyper") else 0.0)
        b_owner=alive.get(b.get("owner"))
        b_realm=in_realm(b_owner,tick) if b_owner else False
        hit_summon=None
        for uid,u in alive.items():
            if uid in already: continue
            # Lobbed Tick mines fly overhead and only arm on landing!
            if b.get("spawn_zone") and b["spawn_zone"][0]=="mine": continue
            # Charlie cocoon: ONLY allies of the cocooned unit can shoot the cocoon to break them free!
            if u.get("cocoon_hp",0)>0:
                if uid[0]!=b["side"]: continue
            elif uid[0]==b["side"]:
                continue
            # Shadow Realm isolation: bullets only collide with units in the same realm!
            if in_realm(u,tick)!=b_realm: continue
            # Cosmo magnet mark expands friendly projectile hit radius (+0.35 tiles)
            u_rad=hit_radius+(0.35 if "cosmo" in u.get("marks",{}) else 0.0)
            when=circle_t(a,z,u["pos"],radius=u_rad)
            if when is not None and when<first:
                first,target,hit_safe,hit_summon=when,uid,None,None
        for sm in state.get("summons",[]):
            if sm["side"]==b["side"] or sm["hp"]<=0: continue
            when=circle_t(a,z,sm["pos"],radius=hit_radius)
            if when is not None and when<first:
                first,target,hit_safe,hit_summon=when,None,None,sm
        if hit_summon is not None:
            sdmg=2000 if (b.get("hero")=="colette" and not b.get("is_super")) else round(b["damage"])
            hit_summon["hp"]=max(0,hit_summon["hp"]-sdmg)
        elif hit_safe:
            sdmg=2000 if (b.get("hero")=="colette" and not b.get("is_super")) else round(b["damage"])
            dealt_safe=damage_safe(state, hit_safe, sdmg, tick)
            owner=alive.get(b.get("owner"))
            if owner and not b.get("is_super") and dealt_safe>0:
                add_charge(owner, b.get("charge_gain", 18))
        elif target:
            t_unit=alive[target]
            # Colette basic attack deals 37% of target's CURRENT HP (min 1000)
            if b.get("hero")=="colette" and not b.get("is_super"):
                dmg=max(1000.0, t_unit["hp"]*0.37)
            else:
                dmg=b["damage"]
            bmechs=hero_mechs(b["hero"]) if b.get("hero") in ROSTER else set()
            reach=max(1.0,b.get("reach",6.0))
            traveled=distance(b.get("origin",a),t_unit["pos"])
            if "long_range_scale" in bmechs:
                # Piper max-range 3400, Draco tip-crit 2800
                dmg*=max(.50,min(1.47,.50+.97*(traveled/reach)))
                if b.get("hero")=="piper": dmg=min(dmg,3400*(1.2 if b.get("hyper") else 1.0))
                elif b.get("hero")=="draco": dmg=min(dmg,2800*(1.2 if b.get("hyper") else 1.0))
            elif "close_range_scale" in bmechs:
                dmg*=max(.68,min(1.45,1.45-.77*(traveled/reach)))
            t_marks=t_unit.setdefault("marks",{})
            # Belle vulnerability mark: +35% all incoming damage
            if "belle" in t_marks:
                dmg*=1.35
            # Vince moth mark: Vince basic attacks deal +40% dmg, restore +1 ammo & slow
            owner=alive.get(b.get("owner"))
            if "vince" in t_marks and b.get("hero")=="vince" and not b.get("is_super"):
                dmg*=1.40
                t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+6)
                if owner:
                    owner["ammo"]=min(max_ammo("vince"),owner["ammo"]+1)
            # R-T mark detonation: next hit from any ally pops mark for +1400 bonus dmg
            rt_pop=0
            if "rt" in t_marks and t_marks["rt"].get("by","")[:1]==b["side"]:
                t_marks.pop("rt",None)
                rt_pop=1400
            # Rey charge mark: repeated Rey hit deals +400..1400 based on fill progress
            rey_pop=0
            if b.get("hero")=="rey" and not b.get("is_super"):
                if "rey" in t_marks:
                    prog=min(1.0,max(0.0,(tick-t_marks["rey"].get("since",tick))/15.0))
                    rey_pop=round(400+1000*prog)
                t_marks["rey"]={"by":b.get("owner"),"since":tick,"until":tick+30}
            if t_unit.get("shield_until",0)>tick:
                dmg*=.55
            if t_unit.get("hyper_until",0)>tick:
                dmg*=.80
            # Authentic low-HP shield Star Power (e.g. Bull Tough Guy <40% HP -> 30% DR)
            if hero_sp(t_unit["hero"])=="low_hp_shield":
                tmhp=roster_stats(t_unit["hero"])[0]
                if t_unit["hp"]<tmhp*.40:
                    dmg*=.70
            damage=round(dmg)+rt_pop+rey_pop
            hits[target]=hits.get(target,0)+damage
            # Vision Gear: reveals damaged enemy in bushes for 2.0s (10 ticks)!
            if owner and "vision" in owner.get("gears",()):
                t_unit["reveal_until"]=max(t_unit.get("reveal_until",0),tick+10)
            # Apply new marks from this hit (R-T basic, Belle/Vince/Cosmo supers)
            if b.get("hero")=="rt" and not b.get("is_super") and rt_pop==0:
                t_marks["rt"]={"by":b.get("owner"),"until":tick+25}
            am=b.get("apply_mark")
            if am=="belle":
                # Belle can only have one active mark at a time
                for _oid,_ou in state["units"].items():
                    if _ou.get("marks",{}).get("belle",{}).get("by")==b.get("owner"):
                        _ou["marks"].pop("belle",None)
                t_marks["belle"]={"by":b.get("owner")}
            elif am=="vince":
                t_marks["vince"]={"by":b.get("owner"),"until":tick+40}
            elif am=="cosmo":
                t_marks["cosmo"]={"by":b.get("owner"),"until":tick+30}
            if inside_cover(state,t_unit["pos"]):
                t_unit["reveal_until"]=max(t_unit.get("reveal_until",0),tick+REVEAL_TICKS)
            if owner:
                if not b.get("is_super"):
                    add_charge(owner, b.get("charge_gain", 26))
                    if owner["hero"]=="bea" and not b.get("bea_super_shot"):
                        owner["bea_charged"]=True
                if "lifesteal" in bmechs or b.get("lifesteal_ratio",0)>0:
                    ohp=roster_stats(owner["hero"])[0]
                    ratio=b.get("lifesteal_ratio",0.25)
                    owner["hp"]=min(ohp,owner["hp"]+round(damage*ratio))
                if hero_sp(owner["hero"])=="slow_on_hit":
                    t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+5)
                if hero_sp(owner["hero"])=="pet_lifesteal":
                    # Nita Bear With Me: Nita hit heals active bear 800 HP
                    for sm in state.get("summons",[]):
                        if sm.get("owner")==b.get("owner") and sm["hp"]>0:
                            sm["hp"]=min(sm["max_hp"],sm["hp"]+800)
            # Apply super CC (Otis mute, Gene pull, Gale knockback), Cordelius Shadow Realm, Charlie Cocoon, Shelly slow, Lou freeze, Jessie bounce, Penny splash
            if b.get("super_slow",0)>0:
                t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+b["super_slow"])
            sp_spec=b.get("super_special")
            if sp_spec=="cordelius" and owner:
                owner["realm_until"]=tick+40  # Authentic 8.0s Shadow Realm
                t_unit["realm_until"]=tick+40
            elif sp_spec=="charlie":
                t_unit["cocoon_hp"]=4400
                t_unit["cocoon_until"]=tick+25
                t_unit["pending_shot"]=None
                # Charlie Cocoon drops carried gems!
                if state["mode"]=="gemGrab" and t_unit.get("gems",0)>0:
                    ng=t_unit["gems"]
                    t_unit["gems"]=0
                    for gi in range(ng):
                        ang=(2*math.pi*gi/max(1,ng))
                        gx=max(RADIUS,min(WIDTH-RADIUS,t_unit["pos"][0]+math.cos(ang)*0.5))
                        gy=max(RADIUS,min(HEIGHT-RADIUS,t_unit["pos"][1]+math.sin(ang)*0.5))
                        state["gem_state"]["ground"].append({"pos":[round(gx,2),round(gy,2)],"count":1,"ready":tick+2})
            if b.get("hero")=="lou" and not b.get("is_super"):
                t_unit["freeze"]=t_unit.get("freeze",0)+28
                t_unit["last_freeze_tick"]=tick
                if t_unit["freeze"]>=100:
                    t_unit["freeze"]=0
                    t_unit["stun_until"]=max(t_unit.get("stun_until",0),tick+7)
                    t_unit["pending_shot"]=None
            # Jessie electric orb chain bounce to nearest other enemy within 4.5 tiles
            if b.get("chain_left",0)>0:
                seen_hit=set(b.get("hit",()))|{target}
                nxt_e=[(distance(t_unit["pos"],oe["pos"]),oid,oe) for oid,oe in alive.items()
                       if oid[0]!=b["side"] and oid not in seen_hit and in_realm(oe,tick)==b_realm and distance(t_unit["pos"],oe["pos"])<=4.5]
                if nxt_e:
                    _,nid,ne=min(nxt_e)
                    nd=max(.03,distance(t_unit["pos"],ne["pos"]))
                    nvec=[(ne["pos"][i]-t_unit["pos"][i])/nd for i in range(2)]
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":nvec,"left":4.8,"reach":4.8,
                                      "speed":b["speed"],"damage":round(b["damage"]*0.75),"side":b["side"],"owner":b.get("owner"),
                                      "hero":"jessie","over_wall":False,"pierce":False,"bounces":0,"hit":list(seen_hit),
                                      "is_super":False,"hyper":b.get("hyper",False),"chain_left":b["chain_left"]-1})
            # Penny coin bag splash behind hit target (3.5-tile rear cone)
            if b.get("penny_splash"):
                base_ang=math.atan2(b["vec"][1],b["vec"][0])
                for sp_i in (-1,0,1):
                    ang=base_ang+sp_i*0.24
                    svec=[math.cos(ang),math.sin(ang)]
                    remaining.append({"pos":t_unit["pos"][:],"origin":t_unit["pos"][:],"vec":svec,"left":3.5,"reach":3.5,
                                      "speed":14.0,"damage":1400,"side":b["side"],"owner":b.get("owner"),
                                      "hero":"penny","over_wall":False,"pierce":True,"bounces":0,"hit":[target],
                                      "is_super":False,"hyper":b.get("hyper",False)})
            scc=b.get("super_cc")
            if scc=="otis":
                t_unit["mute_until"]=max(t_unit.get("mute_until",0),tick+15)
                t_unit["poison_ticks"]=max(t_unit.get("poison_ticks",0),3)
                t_unit["poison_dmg"]=max(t_unit.get("poison_dmg",0),450)
            elif scc=="gene" and owner:
                pull_pos=advance(owner["pos"],t_unit["pos"],1.2)
                pull_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(pull_pos,(WIDTH,HEIGHT))]
                t_unit["pos"]=[round(c,3) for c in pull_pos]
                t_unit["stun_until"]=max(t_unit.get("stun_until",0),tick+3)
                t_unit["pending_shot"]=None
            elif scc=="gale" or b.get("knockback",0)>0:
                kb=3.0 if scc=="gale" else b["knockback"]
                knockback(state, t_unit, b["vec"], kb)
                if scc=="gale":
                    t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+8)
            if b.get("spawn_zone"):
                zk,zr,zdur,zdps=b["spawn_zone"]
                add_zone(state,t_unit["pos"],zr,b["side"],zk,tick+zdur,zdps,b.get("owner"))
            if b.get("aoe_r",0)>0:
                for eid,other_e in alive.items():
                    if eid[0]!=b["side"] and eid!=target and distance(t_unit["pos"],other_e["pos"])<=b["aoe_r"]:
                        hits[eid]=hits.get(eid,0)+round(damage*0.85)
            if "poison" in bmechs:
                t_unit["poison_ticks"]=3
                t_unit["poison_dmg"]=max(80,round(damage*.14))
            if b.get("hyper"):
                # Hyper Buffy: shots inflict extra burn DoT
                t_unit["poison_ticks"]=max(t_unit.get("poison_ticks",0),2)
                t_unit["poison_dmg"]=max(t_unit.get("poison_dmg",0),250)
            if "slow" in bmechs:
                t_unit["slow_until"]=max(t_unit.get("slow_until",0),tick+8)
            if b.get("pierce") and b["left"]>length and 0<=z[0]<=WIDTH and 0<=z[1]<=HEIGHT:
                b["hit"].append(target)
                b.update(pos=z,left=b["left"]-length)
                remaining.append(b)
        elif first<=1 and b.get("bounces",0)>0 and b["left"]>length:
            # Reflect along the wall normal and continue
            hit_pos=[a[0]+b["vec"][0]*length*max(0,first-.02),a[1]+b["vec"][1]*length*max(0,first-.02)]
            vx,vy=b["vec"]
            flip_x=wall_entry(state,hit_pos,[hit_pos[0]+vx*.25,hit_pos[1]])<=1
            b["vec"]=[-vx,vy] if flip_x else [vx,-vy]
            b["bounces"]-=1
            b.update(pos=hit_pos,left=b["left"]-length*first)
            remaining.append(b)
        elif first>1 and b["left"]>length and 0<=z[0]<=WIDTH and 0<=z[1]<=HEIGHT:
            b.update(pos=z,left=b["left"]-length)
            remaining.append(b)
        else:
            # Thrower / AOE / zone-creating projectile landed at end of flight
            land_pos=z if first>1 else [a[0]+b["vec"][0]*length*max(0,first-.02),a[1]+b["vec"][1]*length*max(0,first-.02)]
            if b.get("spawn_zone"):
                zk,zr,zdur,zdps=b["spawn_zone"]
                add_zone(state,land_pos,zr,b["side"],zk,tick+zdur,zdps,b.get("owner"))
            if b.get("aoe_r",0)>0:
                hit_any=False
                for eid,enemy in alive.items():
                    if eid[0]!=b["side"] and distance(land_pos,enemy["pos"])<=b["aoe_r"]:
                        hits[eid]=hits.get(eid,0)+round(b["damage"])
                        hit_any=True
                if hit_any and alive.get(b.get("owner")) and not b.get("is_super"):
                    add_charge(alive[b["owner"]], 22)
    state["bullets"]=remaining
    for uid,damage in hits.items():
        u=alive[uid]
        # Charlie cocoon absorbs incoming damage until broken!
        if u.get("cocoon_hp",0)>0:
            u["cocoon_hp"]=max(0,u["cocoon_hp"]-damage)
            if u["cocoon_hp"]==0:
                u["cocoon_until"]=0
            continue
        u["last_combat_tick"]=tick
        if "tank_charge" in hero_mechs(u["hero"]):
            add_charge(u, min(25,damage/roster_stats(u["hero"])[0]*45))
        # Shield Gear absorbs incoming damage before HP!
        if u.get("gear_shield",0)>0:
            absorbed=min(u["gear_shield"],damage)
            u["gear_shield"]-=absorbed
            damage-=absorbed
        u["hp"]=max(0,u["hp"]-damage)
        # Shelly Band-Aid Star Power: heals 2000 HP when dropping below 40% HP (15s CD)
        if u["hp"]>0 and hero_sp(u["hero"])=="band_aid" and tick>=u.get("band_aid_cd",0):
            umhp=roster_stats(u["hero"])[0]
            if u["hp"]<umhp*0.40:
                u["hp"]=min(umhp,u["hp"]+2000)
                u["band_aid_cd"]=tick+75
        if u["hp"]==0:
            u.pop("rush", None)
            # Doug hot-dog revive mark: 2.0s (10 ticks) delayed revive in place at 100% FULL HP!
            # Keeps gems/bounty & awards no kill, but drops Brawl Ball if carrying.
            dm=u.get("marks",{}).pop("doug",None)
            if dm and tick<dm.get("until",0):
                u["doug_revive_at"]=tick+10
                u["vel"]=[0.0,0.0]
                u["pending_shot"]=None
                u["root_until"]=0
                if state["mode"]=="brawlBall" and state["ball_state"].get("carrier")==uid:
                    state["ball_state"]["carrier"]=None
                continue
            u["marks"]={}
            u["pending_shot"]=None
            u["root_until"]=0
            killer_side=other(uid[0])
            state["kills"][killer_side]+=1
            u["revive"]=None if state["mode"]=="knockout" else tick+20
            if state["mode"]=="gemGrab" and u["gems"]:
                n_gems=u["gems"]
                u["gems"]=0
                for gi in range(n_gems):
                    ang=(2*math.pi*gi/max(1,n_gems))+(tick%7)*.3
                    rad=0.0 if n_gems==1 else min(.65,.28+.05*gi)
                    gx=max(RADIUS,min(WIDTH-RADIUS,u["pos"][0]+math.cos(ang)*rad))
                    gy=max(RADIUS,min(HEIGHT-RADIUS,u["pos"][1]+math.sin(ang)*rad))
                    state["gem_state"]["ground"].append({"pos":[round(gx,2),round(gy,2)],"count":1,"ready":tick+2})
            elif state["mode"]=="bounty":
                stars=u.get("bounty",2)
                state["score"][killer_side]+=stars
                u["bounty"]=2
                # Credit nearest alive killer on killer_side with +1 bounty up to 7
                killers=[o for oid,o in alive.items() if oid[0]==killer_side and o["hp"]>0]
                if killers:
                    k=min(killers,key=lambda o:distance(o["pos"],u["pos"]))
                    k["bounty"]=min(7,k.get("bounty",2)+1)
            elif state["mode"] in ELIM_MODES and state["mode"]!="knockout":
                state["score"][killer_side]+=2

    alive_after={uid:u for uid,u in state["units"].items() if u["hp"]>0}
    if state["mode"]=="gemGrab":
        settle_gems(state,alive_after)
        return
    if state["mode"]=="heist":
        settle_heist(state)
        return
    if state["mode"]=="hotZone":
        settle_hotzone(state,alive_after)
        return
    if state["mode"]=="bounty":
        settle_bounty(state,alive_after)
        return
    if state["mode"]=="knockout":
        settle_knockout(state,alive_after)
        return
    if state["mode"]=="brawlBall":
        settle_ball(state,alive_after)
        return

    # Award control on whole seconds. A seeded relay rotates the double-value site.
    if tick%5==0:
        for index,pos in enumerate(state["geometry"]["sites"]):
            counts={s:sum(uid[0]==s and u["hp"]>0 and distance(u["pos"],pos)<=1.25 for uid,u in alive_after.items()) for s in SIDES}
            if counts["A"]!=counts["B"]:
                state["score"][max(counts,key=counts.get)]+=1+(index==active_site(state))
    if max(state["score"].values())>=GOAL or tick>=TICK_LIMIT:
        outcomes={s:(state["score"][s],state["kills"][s]) for s in SIDES}
        state["winner"]=None if outcomes["A"]==outcomes["B"] else max(outcomes,key=outcomes.get)
        state["reason"]="points" if outcomes["A"][0]!=outcomes["B"][0] else "knockouts" if state["winner"] else "draw"
        state["phase"]="finished"


def active_site(state):
    if state["mode"] in ("gemGrab","heist","hotZone","bounty","knockout","brawlBall") or not state["geometry"]["sites"]:
        return -1
    period=state["tick"]//50
    return seed_for(state["seed"],"2d-relay",period)%len(state["geometry"]["sites"])


def frame(state, viewer_side=None):
    gems=state.get("gem_state")
    extra={}
    if gems is not None:
        leader=gems["leader"]
        extra["gems"]={"ground":[[round(g["pos"][0],2),round(g["pos"][1],2),g["count"]] for g in gems["ground"]],
                       "spawned":gems.get("spawned",0),"max_total":GEM_MAX_TOTAL,
                       "leader":leader,
                       "remaining":round(max(0,GEM_COUNTDOWN_TICKS-(state["tick"]-gems["since"]))*DT,1) if leader else None}
    if state.get("heist_state"):
        extra["safes"]={s:dict(v) for s,v in state["heist_state"]["safes"].items()}
    if state.get("hotzone_state"):
        extra["hotzone"]={s:list(v) for s,v in state["hotzone_state"]["progress"].items()}
    if state.get("bounty_state"):
        extra["bounty"]={"blue_star":dict(state["bounty_state"]["blue_star"])}
    if state.get("knockout_state"):
        extra["knockout"]=dict(state["knockout_state"])
    if state.get("ball_state"):
        extra["ball"]=dict(state["ball_state"])
    units_out={}
    hidden_count=0
    for k,u in state["units"].items():
        if viewer_side is not None and k[0]!=viewer_side and u["hp"]>0 and not is_detected(state,k,viewer_side):
            hidden_count+=1
            continue
        entry=dict(u)
        if viewer_side is None and u["hp"]>0:
            entry["hidden_for"]=[s for s in SIDES if s!=k[0] and not is_detected(state,k,s)]
        units_out[k]=entry
    if viewer_side is not None:
        extra["hidden_enemies"]=hidden_count
    return {"t":round(state["tick"]*DT,1),"score":dict(state["score"]),"kills":dict(state["kills"]),
            "active_site":active_site(state),**extra,
            "walls":state["geometry"]["walls"],"cover":state["geometry"]["cover"],
            "zones":state.get("zones",[]),
            "summons":[dict(sm) for sm in state.get("summons",[]) if sm["hp"]>0],
            "portals":state.get("portals",[]),
            "units":units_out,
            "bullets":[[round(b["pos"][0],2),round(b["pos"][1],2),b["side"],round(b["vec"][0],3),round(b["vec"][1],3),round(b["speed"],2),round(b["left"],2)] for b in state["bullets"]]}


def submit(state,side,packet):
    if state.get("balance")!=BALANCE: raise ValueError("该场使用旧定标，请用 live-new 新开局。")
    if side not in SIDES or not isinstance(packet,dict): raise ValueError("需要阵营和 JSON 对象。")
    if type(packet.get("revision")) is not int or packet["revision"]!=state["revision"]:
        raise ValueError("局面版本已变化，请重新读取 state。")
    if state["phase"]=="draft":
        draft_move(state,side,packet.get("hero"))
        return
    if state["phase"]!="battle": raise ValueError("比赛已结束。")
    if side in state["pending"]: raise ValueError("本方已提交，等待对手。")
    state["pending"][side]=validate_orders(state,side,packet.get("actions"))
    if len(state["pending"])<2: return
    orders=state["pending"]["A"]|state["pending"]["B"]
    frames=[]
    for _ in range(STEP_TICKS):
        combat_tick(state,orders)
        if not state.get("fast") or state["phase"]=="finished":
            frames.append(frame(state))
        if state["phase"]=="finished": break
    if not state.get("fast"):
        state["turns"].append({"round":state["round"],"actions":orders,"frames":frames})
    state["revision"]+=1
    state["pending"]={}
    if state["phase"]=="battle": state["round"]+=1


def finish_summary(state):
    return {"map":state["map"],"balance":state.get("balance"),"seed":state["seed"],"first":state["first"],"winner":state["winner"],
            "reason":state["reason"],"mode":state["mode"],"rounds":state["round"],"seconds":round(state["tick"]*DT,1),
            "score":state["score"],"kills":state["kills"],"draft":state["draft"],
            "league_points":{s:3 if state["winner"]==s else 0 for s in SIDES}}


def can_submit(state,side):
    return draft_actor(state)[0]==side if state["phase"]=="draft" else state["phase"]=="battle" and side not in state["pending"]


def mode_time_limit_ticks(mode):
    if mode=="gemGrab": return GEM_LIMIT
    if mode=="heist": return HEIST_LIMIT
    if mode=="hotZone": return HOTZONE_LIMIT
    if mode=="brawlBall": return BALL_LIMIT
    if mode=="bounty": return BOUNTY_LIMIT
    if mode=="knockout": return KNOCKOUT_ROUND_LIMIT*3
    return TICK_LIMIT


def observation(state,side):
    actor,kind=draft_actor(state)
    is_gem=state["mode"]=="gemGrab"
    return {"protocol":PROTOCOL,"balance":state.get("balance"),"map":state["map"],"map_name":state["map_name"],"map_image":state.get("map_image"),"geometry":state["geometry"],
            "revision":state["revision"],"phase":state["phase"],"round":state["round"],"you":side,
            "first":state["first"],"mode":state["mode"],"goal":GEM_GOAL if is_gem else GOAL,"world":[WIDTH,HEIGHT],
            "seconds_per_submission":DT*STEP_TICKS,"time_limit":round(DT*mode_time_limit_ticks(state["mode"]),1),
            "role":"coach" if actor else "player" if state["phase"]=="battle" else None,
            "coach_turn":actor,"draft_action":kind,"can_submit":can_submit(state,side),
            "bans":state["bans"],"picks":state["picks"],"draft":state["draft"],"available":available(state) if actor else [],
            "loadout_warnings":state.get("loadout_warnings", {}).get(side, []),
            "field":frame(state, viewer_side=side),"own_order_received":side in state["pending"],
            **({"result":finish_summary(state)} if state["phase"]=="finished" else {})}


def rules_data():
    return {"protocol":PROTOCOL,"world":[WIDTH,HEIGHT],"data_date":DATA["snapshot"],
            "model":"2D 战术沙盘。英雄使用参考面板及模拟技能。支持草丛视野、墙体和六种独立模式结算。",
            "balance":BALANCE,
            "maps":MAPS,"roster":ROSTER,"model_timing":{k:dict(zip(
                ("fallback_projectile_speed","shot_interval"),v)) for k,v in ROLE_TIMING.items()},
            "physics_tick_seconds":DT,"seconds_per_submission":DT*STEP_TICKS,"default_mode":DEFAULT_TOURNAMENT_MODE,"goal":GEM_GOAL,
            "duration":DT*GEM_LIMIT,"draft":"先后各一禁，随后 1–2–2–1 选人。",
            "vision":{"bush_reveal_dist":BUSH_REVEAL_DIST,"stealth_reveal_dist":STEALTH_REVEAL_DIST,
                      "reveal_seconds":round(REVEAL_TICKS*DT,1),
                      "rule":"草丛隐藏敌方单位，近身 2 格或草内攻击/受伤显形；技能隐身近身 4 格显形。选手 observation() 仅返回可见敌人。"},
            "loadout":{"selectable_fields":["gears"],"max_gears":2,
                       "fixed_fields":["star_power","gadget"],
                       "warning_field":"loadout_warnings",
                       "rule":"自动对战的教练可在开战前选强化装备。未支持的字段和无效装备会出现在本方警告中。健康装备仅在这一拍实际未移动时增强自然回复。"},
            "buffies":"当前使用统一极限威能规则，未提供独立芭菲配置。",
            "hypercharge":{"activation":"explicit","duration_seconds":round(DT*(HYPER_BASE_TICKS+HYPER_BUFFY_EXTRA_TICKS),1)},
            "movement":{"rush_tiles_per_second":RUSH_SPEED,"collision":"冲刺每拍检测墙和边界，并按位移类型处理水域。击退止于首个阻挡处。自定义墙体通过 place_wall 验证占位。"},
            "coach_packet":{"revision":0,"hero":"piper"},
            "player_packet":{"revision":8,"actions":{"A0":{"move_to":[7.5,4.2],"target":"B2","fire":True,"gadget":False,"hyper":False,"super":False}}},
            "actions":"move_to 为连续目的地。定点射击用 aim_at [x,y]，跟踪射击用 target；两者选其一。gadget、hyper 和 super 可独立提交。旧策略省略 super 时沿用自动大招。",
            "gem_grab":{"goal":GEM_GOAL,"spawn_seconds":DT*GEM_SPAWN_TICKS,"second_gem_seconds":DT*GEM_SECOND_TICK,
                        "max_total":GEM_MAX_TOTAL,"ground_pause_cap":GEM_GROUND_CAP,
                        "countdown_seconds":DT*GEM_COUNTDOWN_TICKS,"time_limit":DT*GEM_LIMIT,
                        "rule":"首矿开场出，第二矿约 4 秒出，后续每 7 秒交替偏向出矿；地上未捡满 10 颗停矿，全场上限 29 颗。持有至少 10 颗且领先触发 15 秒倒计时。"},
            "score":"宝石争霸、金库攻防、热点争夺、赏金猎人、极限淘汰赛、乱斗足球均按独立规则结算。胜 3 分，负或平 0 分。"}


def narrate(state,index):
    if not 0<=index<=len(state["turns"]): raise ValueError("回放段落不存在。")
    current=state["turns"][index-1]["frames"][-1] if index else frame(state)
    print(state["map_name"],"｜",state["geometry"]["variant"],"｜",current["t"],"秒")
    print("A",current["score"]["A"],":",current["score"]["B"],"B", "（持有宝石）" if current.get("gems") else "")
    if current.get("gems",{}).get("leader"):
        print("宝石倒计时",current["gems"]["leader"],current["gems"]["remaining"],"秒")
    for uid,u in current["units"].items():
        print(uid,ROSTER[u["hero"]]["name"],u["pos"],u["hp"],"HP",u["ammo"],"弹")
    if state["phase"]=="finished": print("比赛结果",state["winner"] or "平局")
