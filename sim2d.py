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
WIDTH, HEIGHT = 24, 14
DT, STEP_TICKS = .2, 2
TICK_LIMIT, LIMIT, GOAL = 450, 225, 24
GEM_GOAL, GEM_SPAWN_TICKS, GEM_SECOND_TICK, GEM_COUNTDOWN_TICKS, GEM_LIMIT = 10, 35, 20, 75, 1050
GEM_MAX_TOTAL, GEM_GROUND_CAP = 29, 10
BUSH_REVEAL_DIST, STEALTH_REVEAL_DIST, REVEAL_TICKS = 2.0, 4.0, 6
HEIST_SAFE_HP, HEIST_LIMIT = 80000, 750
HOTZONE_LIMIT, BOUNTY_GOAL, BOUNTY_LIMIT = 750, 20, 600
KNOCKOUT_ROUND_LIMIT, KNOCKOUT_GAS_START, KNOCKOUT_WIN_ROUNDS = 300, 120, 2
BALL_GOAL, BALL_LIMIT, BALL_OVERTIME = 2, 750, 600
DEFAULT_TOURNAMENT_MODE = "gemGrab"
RADIUS = .38
STEALTH_HEROES = {"leon", "sandy", "alli"}
WALL_BREAKERS = {"colt", "brock", "shelly", "piper", "dynamike", "grom", "frank", "bull", "elprimo", "gene", "pearl"}

DATA = json.loads(Path(__file__).with_name("data2d.json").read_text(encoding="utf-8"))
MAPS = DATA["maps"]
ROSTER = DATA["heroes"]
BALANCE = DATA["calibration"] + "-v4"
# Fallback projectile speed and interval for this arena's single-shot model.
ROLE_TIMING = {
    "Tank": (12,.64), "Marksman": (19,.90), "Assassin": (15,.66),
    "Artillery": (12,.94), "Controller": (15,.65), "Damage Dealer": (16,.70),
    "Support": (15,.64),
}
MODE_SETTINGS = {
    "gemGrab": ([], "宝石争霸"),
    "brawlBall": ([], "乱斗足球"),
    "hotZone": ([(12,3.5),(12,10.5)], "热点争夺"),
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
        return ([(8.6,7),(12,7),(15.4,7)], f"{info.get('modeCn', mode)} · 横向推进")
    if mode in ELIM_MODES:
        return ([(12,4),(12,10)], f"{info.get('modeCn', mode)} · 据点与击倒")
    return ([(12,3.5),(12,10.5)], f"{info.get('modeCn', mode)} · 控点")


def distance(a,b):
    return math.hypot(a[0]-b[0],a[1]-b[1])


def _merge_grid_rects(grid, tile_chars):
    """Merge contiguous grid cells matching tile_chars into minimal rectangles in 24x14 space."""
    H, W = len(grid), len(grid[0])
    # Standard 3v3 Brawlify PNGs (21x33) have a 1-tile outer border around the playable grid.
    pad = 1 if (W <= 21 and H == 33) else 0
    tw = WIDTH / (H + 2 * pad)
    th = HEIGHT / (W + 2 * pad)
    used = [[False] * W for _ in range(H)]
    rects = []
    for r in range(H):
        for c in range(W):
            if used[r][c] or grid[r][c] not in tile_chars:
                continue
            # Expand horizontally along c
            c2 = c
            while c2 + 1 < W and not used[r][c2 + 1] and grid[r][c2 + 1] in tile_chars:
                c2 += 1
            # Expand vertically along r
            r2 = r
            while r2 + 1 < H and all(not used[r2 + 1][cc] and grid[r2 + 1][cc] in tile_chars for cc in range(c, c2 + 1)):
                r2 += 1
            for rr in range(r, r2 + 1):
                for cc in range(c, c2 + 1):
                    used[rr][cc] = True
            # Rotate 90 deg clockwise to match 2D观赛.html PNG orientation:
            # row r (0=top/Red/B -> H-1=bottom/Blue/A) maps to x = WIDTH - (r + pad + 1) * tw
            # col c (0=left -> W-1=right) maps to y = (c + pad) * th
            x = WIDTH - (r2 + 1 + pad) * tw
            y = (c + pad) * th
            rw = (r2 - r + 1) * tw
            rh = (c2 - c + 1) * th
            rects.append([round(x, 3), round(y, 3), round(rw, 3), round(rh, 3)])
    return rects


def _grid_spawns(grid):
    H, W = len(grid), len(grid[0])
    pad = 1 if (W <= 21 and H == 33) else 0
    tw = WIDTH / (H + 2 * pad)
    th = HEIGHT / (W + 2 * pad)
    sp = {"A": [], "B": []}
    for r in range(H):
        for c in range(W):
            ch = grid[r][c]
            if ch in ("1", "2"):
                x = round(WIDTH - (r + 0.5 + pad) * tw, 2)
                y = round((c + 0.5 + pad) * th, 2)
                sp["A" if ch == "1" else "B"].append([x, y])
    for side in ("A", "B"):
        sp[side].sort(key=lambda pt: pt[1])
        if len(sp[side]) >= 3:
            idxs = [0, len(sp[side]) // 2, len(sp[side]) - 1]
            sp[side] = [sp[side][i] for i in idxs]
        else:
            sp[side] = [[2.1 if side == "A" else WIDTH - 2.1, 3.0 + 4.0 * i] for i in range(3)]
    return sp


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
        "units":{},"bullets":[],"score":dict.fromkeys(SIDES,0),"kills":dict.fromkeys(SIDES,0),
        "pending":{},"draft":[],"turns":[],"winner":None,"reason":None,
    }
    if state["mode"]=="gemGrab":
        state["gem_state"]={"ground":[],"next_spawn":1,"spawned":0,"leader":None,"since":None}
    elif state["mode"]=="heist":
        state["heist_state"]={"safes":{
            "A":{"pos":[3.2,HEIGHT/2],"hp":HEIST_SAFE_HP,"max_hp":HEIST_SAFE_HP},
            "B":{"pos":[WIDTH-3.2,HEIGHT/2],"hp":HEIST_SAFE_HP,"max_hp":HEIST_SAFE_HP},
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
    return [2.1 if uid[0]=="A" else WIDTH-2.1, 3.0+4.0*int(uid[1])]


def roster_stats(hero):
    profile=ROSTER[hero]
    stats=profile["stats"]
    class_speed,interval=ROLE_TIMING[profile["role"]]
    return (stats["health"],stats["speed"],max(1.05,stats["range"]),stats["damage_proxy"],
            max(5,stats["projectile_speed"] or class_speed),interval)


def hero_mechs(hero):
    return set(ROSTER[hero].get("mechanics", ()))


def hero_super(hero):
    return ROSTER[hero].get("super_type", "burst")


def init_unit(uid, name, mode, state=None):
    u = {"hero": name, "pos": spawn(uid, state), "vel": [0.0, 0.0], "hp": roster_stats(name)[0],
         "ammo": 3, "reload_tick": 0, "next_fire": 0, "revive": None,
         "super": 100 if "start_charged" in hero_mechs(name) else 0,
         "shield_until": 0, "slow_until": 0, "poison_ticks": 0, "poison_dmg": 0,
         "reveal_until": 0, "stealth_until": 0}
    if mode == "gemGrab":
        u["gems"] = 0
    elif mode == "bounty":
        u["bounty"] = 2
    return u


def reload_ticks(hero):
    # Rapid-fire and contact archetypes share this arena's three-ammo abstraction.
    return max(3,math.ceil(ROSTER[hero]["stats"]["reload"]/DT))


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



def line_of_fire(state,start,end,hero=None):
    if hero and "over_wall" in hero_mechs(hero):
        return True
    return wall_entry(state,start,end)>1


def is_detected(state,uid,observer_side):
    u=state["units"].get(uid)
    if not u or uid[0]==observer_side or u["hp"]<=0:
        return True
    tick=state["tick"]
    observers=[o for oid,o in state["units"].items() if oid[0]==observer_side and o["hp"]>0]
    if u.get("stealth_until",0)>tick:
        return any(distance(u["pos"],o["pos"])<=STEALTH_REVEAL_DIST for o in observers)
    if inside_cover(state,u["pos"]):
        if u.get("reveal_until",0)>tick:
            return True
        return any(distance(u["pos"],o["pos"])<=BUSH_REVEAL_DIST for o in observers)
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
        if not isinstance(action,dict) or set(action)-{"move_to","aim_at","target","fire"}:
            raise ValueError(uid+" 指令只支持 move_to、aim_at、target、fire。")
        fresh={}
        for field in ("move_to","aim_at"):
            if field in action: fresh[field]=clean_point(action[field])
        if "aim_at" in action and "target" in action:
            raise ValueError(uid+" 只能选择定点瞄准或跟踪一个目标。")
        if "target" in action:
            if not isinstance(action["target"],str) or action["target"] not in unit_ids(other(side)):
                raise ValueError(uid+" 的跟踪目标必须是敌方单位编号。")
            fresh["target"]=action["target"]
        if "fire" in action and type(action["fire"]) is not bool:
            raise ValueError(uid+" 的 fire 需要 true 或 false。")
        fresh["fire"]=action.get("fire",False)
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
                      if u["hp"]>0 and distance(u["pos"],point)<=.77)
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
            if any(uid[0]==s and distance(u["pos"],pos)<=2.1 for uid,u in alive.items()):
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
        nearby=sorted((distance(u["pos"],bs["pos"]),uid) for uid,u in alive.items() if distance(u["pos"],bs["pos"])<=.85)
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
    for uid,u in state["units"].items():
        u.update(pos=spawn(uid,state),vel=[0.0,0.0],hp=roster_stats(u["hero"])[0],ammo=3,reload_tick=0,next_fire=0,
                 revive=None,shield_until=0,slow_until=0,poison_ticks=0,poison_dmg=0,reveal_until=0,stealth_until=0)
        if "start_charged" in hero_mechs(u["hero"]):
            u["super"]=100


def settle_knockout(state,alive):
    ko=state["knockout_state"]
    ko["round_tick"]+=1
    if ko["round_tick"]>=KNOCKOUT_GAS_START:
        ko["gas"]=min(6.0,round((ko["round_tick"]-KNOCKOUT_GAS_START)*.035,2))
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
        # Advance loose ball
        nx=max(RADIUS,min(WIDTH-RADIUS,bs["pos"][0]+bs["vec"][0]*DT))
        ny=max(RADIUS,min(HEIGHT-RADIUS,bs["pos"][1]+bs["vec"][1]*DT))
        if wall_entry(state,bs["pos"],[nx,ny])<=1:
            bs["vec"]=[bs["vec"][0]*-.5,bs["vec"][1]*-.5]
        else:
            bs["pos"]=[round(nx,3),round(ny,3)]
            bs["vec"]=[bs["vec"][0]*.84,bs["vec"][1]*.84]
        nearby=sorted((distance(u["pos"],bs["pos"]),uid) for uid,u in alive.items() if distance(u["pos"],bs["pos"])<=.85)
        if nearby:
            bs["carrier"]=nearby[0][1]
            bs["vec"]=[0.0,0.0]
    if bs["carrier"]:
        u=alive[bs["carrier"]]
        side=bs["carrier"][0]
        bs["pos"]=u["pos"][:]
        goal_pos=[WIDTH-.4,HEIGHT/2] if side=="A" else [.4,HEIGHT/2]
        if distance(u["pos"],goal_pos)<=4.5 and line_of_fire(state,u["pos"],goal_pos):
            d=max(.01,distance(u["pos"],goal_pos))
            bs["vec"]=[(goal_pos[0]-u["pos"][0])/d*11.0,(goal_pos[1]-u["pos"][1])/d*11.0]
            bs["carrier"]=None
    # Check goals
    bx,by=bs["pos"]
    scored=None
    if bx>=WIDTH-1.2 and 4.5<=by<=9.5:
        scored="A"
    elif bx<=1.2 and 4.5<=by<=9.5:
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


def activate_super(state,uid,u,aim,alive,hits,bullets,tick):
    stype=hero_super(u["hero"])
    max_hp,_,reach,damage,speed,_=roster_stats(u["hero"])
    side=uid[0]
    u["super"]=0
    if u["hero"] in STEALTH_HEROES:
        if u["hero"]=="sandy":
            for oid,ally in alive.items():
                if oid[0]==side and distance(u["pos"],ally["pos"])<=4.8:
                    ally["stealth_until"]=max(ally.get("stealth_until",0),tick+28)
        else:
            u["stealth_until"]=max(u.get("stealth_until",0),tick+25)
        return
    if stype=="heal":
        for oid,ally in alive.items():
            if oid[0]==side and distance(u["pos"],ally["pos"])<=4.8:
                ahp=roster_stats(ally["hero"])[0]
                ally["hp"]=min(ahp,ally["hp"]+round(ahp*.34))
        return
    if stype=="shield":
        for oid,ally in alive.items():
            if oid[0]==side and distance(u["pos"],ally["pos"])<=3.2:
                ally["shield_until"]=max(ally.get("shield_until",0),tick+18)
        return
    if stype in ("leap","dash"):
        target_pos=advance(u["pos"],aim,min(4.6,distance(u["pos"],aim)))
        target_pos=[max(RADIUS,min(bound-RADIUS,c)) for c,bound in zip(target_pos,(WIDTH,HEIGHT))]
        if stype=="leap":
            if wall_entry(state,target_pos,target_pos,RADIUS,walk=True,ignore_water="water_walk" in hero_mechs(u["hero"]))>1:
                u["pos"]=[round(c,3) for c in target_pos]
        elif can_move(state,u["pos"],target_pos,u["hero"]):
            u["pos"]=[round(c,3) for c in target_pos]
        if u["hero"] in WALL_BREAKERS:
            break_terrain(state,u["pos"],2.0)
        for eid,enemy in alive.items():
            if eid[0]!=side and distance(u["pos"],enemy["pos"])<=1.9:
                hits[eid]=hits.get(eid,0)+round(damage*1.15)
        return
    if stype=="pierce_beam":
        d=distance(u["pos"],aim)
        if d>=.03:
            direction=[(aim[i]-u["pos"][i])/d for i in range(2)]
            if u["hero"] in WALL_BREAKERS:
                break_terrain(state,advance(u["pos"],aim,min(reach*.6,d)),1.8)
            bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach*1.35,"reach":reach*1.35,
                            "speed":max(18,speed*1.35),"damage":round(damage*1.6),"side":side,"owner":uid,"hero":u["hero"],
                            "over_wall":True,"pierce":True,"bounces":0,"hit":[],"is_super":True})
        return
    # burst / summon: AoE strike at aim within reach
    impact=advance(u["pos"],aim,min(reach*1.1,distance(u["pos"],aim)))
    if u["hero"] in WALL_BREAKERS:
        break_terrain(state,impact,2.2)
    if state["mode"]=="heist":
        esafe=state["heist_state"]["safes"][other(side)]
        if distance(impact,esafe["pos"])<=2.4:
            esafe["hp"]=max(0,esafe["hp"]-round(damage*1.5))
    for eid,enemy in alive.items():
        if eid[0]!=side and distance(impact,enemy["pos"])<=2.1:
            hits[eid]=hits.get(eid,0)+round(damage*(1.35 if stype=="summon" else 1.5))


def combat_tick(state,actions):
    tick=state["tick"]+1
    state["tick"]=tick
    for uid,u in state["units"].items():
        if u["revive"] is not None and u["revive"]<=tick:
            u.update(hp=roster_stats(u["hero"])[0],pos=spawn(uid,state),vel=[0.0,0.0],ammo=3,revive=None,
                     shield_until=0,slow_until=0,poison_ticks=0,poison_dmg=0,reveal_until=0,stealth_until=0)
            if "start_charged" in hero_mechs(u["hero"]):
                u["super"]=100
    alive={uid:u for uid,u in state["units"].items() if u["hp"]>0}
    for uid,u in alive.items():
        mechs=hero_mechs(u["hero"])
        if "auto_charge" in mechs:
            u["super"]=min(100,u.get("super",0)+1.6)
        if "near_charge" in mechs and any(oid[0]!=uid[0] and distance(u["pos"],o["pos"])<=4.5 for oid,o in alive.items()):
            u["super"]=min(100,u.get("super",0)+2.5)
        dest=actions.get(uid,{}).get("move_to")
        if dest is None:
            u["vel"]=[0.0,0.0]
            continue
        origin=u["pos"]
        speed=roster_stats(u["hero"])[1]*(.72 if u.get("slow_until",0)>tick else 1.0)
        dest=[max(RADIUS,min(bound-RADIUS,d)) for d,bound in zip(dest,(WIDTH,HEIGHT))]
        next_pos=advance(origin,dest,speed*DT)
        if not can_move(state,origin,next_pos,u["hero"]):
            options=([next_pos[0],origin[1]],[origin[0],next_pos[1]])
            next_pos=min((p for p in options if can_move(state,origin,p,u["hero"])),key=lambda pos:distance(pos,dest),default=origin)
        u["vel"]=[round((next_pos[0]-origin[0])/DT,3),round((next_pos[1]-origin[1])/DT,3)]
        u["pos"]=[round(c,3) for c in next_pos]

    separate_units(state,alive)
    hits={}
    bullets=state["bullets"]
    for uid,u in alive.items():
        if u.get("poison_ticks",0)>0 and tick%5==0:
            hits[uid]=hits.get(uid,0)+u.get("poison_dmg",0)
            u["poison_ticks"]-=1
        if u["ammo"]<3 and u["reload_tick"]<=tick:
            u["ammo"]+=1
            u["reload_tick"]=tick+reload_ticks(u["hero"])
        order=actions.get(uid,{})
        target=order.get("target")
        aim=alive[target]["pos"] if target in alive else order.get("aim_at")
        if u.get("super",0)>=100:
            stype=hero_super(u["hero"])
            max_hp=roster_stats(u["hero"])[0]
            if u["hero"] in STEALTH_HEROES:
                activate_super(state,uid,u,aim or u["pos"],alive,hits,bullets,tick)
            elif stype in ("heal","shield") and (u["hp"]<max_hp*.78 or any(oid[0]==uid[0] and o["hp"]<roster_stats(o["hero"])[0]*.78 for oid,o in alive.items())):
                activate_super(state,uid,u,aim or u["pos"],alive,hits,bullets,tick)
            elif stype not in ("heal","shield") and order.get("fire") and aim is not None:
                activate_super(state,uid,u,aim,alive,hits,bullets,tick)
        if not order.get("fire") or tick<u["next_fire"] or not u["ammo"]:
            continue
        if aim is None or distance(u["pos"],aim)<.03: continue
        if inside_cover(state,u["pos"]):
            u["reveal_until"]=max(u.get("reveal_until",0),tick+REVEAL_TICKS)
        if u.get("stealth_until",0)>tick and u["hero"]!="alli":
            u["stealth_until"]=0
        _,_,reach,damage,speed,interval=roster_stats(u["hero"])
        mechs=hero_mechs(u["hero"])
        if "ally_heal" in mechs:
            damaged=[(o["hp"]/roster_stats(o["hero"])[0],oid,o) for oid,o in alive.items()
                     if oid[0]==uid[0] and oid!=uid and o["hp"]<roster_stats(o["hero"])[0] and distance(u["pos"],o["pos"])<=reach]
            if damaged:
                _,oid,ally=min(damaged)
                ahp=roster_stats(ally["hero"])[0]
                ally["hp"]=min(ahp,ally["hp"]+round(damage*.45))
        direction=[(aim[i]-u["pos"][i])/distance(u["pos"],aim) for i in range(2)]
        bullets.append({"pos":u["pos"][:],"origin":u["pos"][:],"vec":direction,"left":reach,"reach":reach,"speed":speed,
                        "damage":damage,"side":uid[0],"owner":uid,"hero":u["hero"],
                        "over_wall":"over_wall" in mechs,"pierce":"pierce" in mechs,
                        "bounces":1 if "bounce" in mechs else 0,"hit":[],"is_super":False})
        if u["ammo"]==3: u["reload_tick"]=tick+reload_ticks(u["hero"])
        u["ammo"]-=1
        u["next_fire"]=tick+math.ceil(interval/DT)
    remaining=[]
    for b in bullets:
        length=min(b["left"],b["speed"]*DT)
        a=b["pos"]
        z=[a[i]+b["vec"][i]*length for i in range(2)]
        first=2. if b.get("over_wall") else wall_entry(state,a,z)
        already=set(b.get("hit",()))
        target=None
        hit_safe=None
        if state["mode"]=="heist":
            esafe=state["heist_state"]["safes"][other(b["side"])]
            when=circle_t(a,z,esafe["pos"],radius=.85)
            if when is not None and when<first:
                first,hit_safe=when,other(b["side"])
        for uid,u in alive.items():
            if uid[0]==b["side"] or uid in already: continue
            when=circle_t(a,z,u["pos"])
            if when is not None and when<first:
                first,target,hit_safe=when,uid,None
        if hit_safe:
            esafe=state["heist_state"]["safes"][hit_safe]
            esafe["hp"]=max(0,esafe["hp"]-round(b["damage"]))
            owner=alive.get(b.get("owner"))
            if owner and not b.get("is_super"):
                owner["super"]=min(100,owner.get("super",0)+18)
        elif target:
            dmg=b["damage"]
            bmechs=hero_mechs(b["hero"]) if b.get("hero") in ROSTER else set()
            reach=max(1.0,b.get("reach",6.0))
            traveled=distance(b.get("origin",a),alive[target]["pos"])
            if "long_range_scale" in bmechs:
                dmg*=max(.55,min(1.25,.55+.65*(traveled/reach)))
            elif "close_range_scale" in bmechs:
                dmg*=max(.75,min(1.22,1.22-.42*(traveled/reach)))
            if alive[target].get("shield_until",0)>tick:
                dmg*=.62
            damage=round(dmg)
            hits[target]=hits.get(target,0)+damage
            if inside_cover(state,alive[target]["pos"]):
                alive[target]["reveal_until"]=max(alive[target].get("reveal_until",0),tick+REVEAL_TICKS)
            owner=alive.get(b.get("owner"))
            if owner:
                if not b.get("is_super"):
                    owner["super"]=min(100,owner.get("super",0)+26)
                if "lifesteal" in bmechs:
                    ohp=roster_stats(owner["hero"])[0]
                    owner["hp"]=min(ohp,owner["hp"]+round(damage*.25))
            if "poison" in bmechs:
                alive[target]["poison_ticks"]=3
                alive[target]["poison_dmg"]=max(80,round(damage*.14))
            if "slow" in bmechs:
                alive[target]["slow_until"]=max(alive[target].get("slow_until",0),tick+8)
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
    state["bullets"]=remaining
    for uid,damage in hits.items():
        u=alive[uid]
        if "tank_charge" in hero_mechs(u["hero"]):
            u["super"]=min(100,u.get("super",0)+min(25,damage/roster_stats(u["hero"])[0]*45))
        u["hp"]=max(0,u["hp"]-damage)
        if u["hp"]==0:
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


def observation(state,side):
    actor,kind=draft_actor(state)
    is_gem=state["mode"]=="gemGrab"
    return {"protocol":PROTOCOL,"balance":state.get("balance"),"map":state["map"],"map_name":state["map_name"],"map_image":state.get("map_image"),"geometry":state["geometry"],
            "revision":state["revision"],"phase":state["phase"],"round":state["round"],"you":side,
            "first":state["first"],"mode":state["mode"],"goal":GEM_GOAL if is_gem else GOAL,"world":[WIDTH,HEIGHT],
            "seconds_per_submission":DT*STEP_TICKS,"time_limit":DT*(GEM_LIMIT if is_gem else TICK_LIMIT),
            "role":"coach" if actor else "player" if state["phase"]=="battle" else None,
            "coach_turn":actor,"draft_action":kind,"can_submit":can_submit(state,side),
            "bans":state["bans"],"picks":state["picks"],"draft":state["draft"],"available":available(state) if actor else [],
            "field":frame(state, viewer_side=side),"own_order_received":side in state["pending"],
            **({"result":finish_summary(state)} if state["phase"]=="finished" else {})}


def rules_data():
    return {"protocol":PROTOCOL,"world":[WIDTH,HEIGHT],"data_date":DATA["snapshot"],
            "model":"逐英雄 11 级数值、手册特性与超级技能；支持草丛藏身与技能隐身视野遮蔽、可破坏墙体及六大核心模式独立规则。",
            "balance":BALANCE,
            "maps":MAPS,"roster":ROSTER,"model_timing":{k:dict(zip(
                ("fallback_projectile_speed","shot_interval"),v)) for k,v in ROLE_TIMING.items()},
            "physics_tick_seconds":DT,"seconds_per_submission":DT*STEP_TICKS,"default_mode":DEFAULT_TOURNAMENT_MODE,"goal":GEM_GOAL,
            "duration":DT*GEM_LIMIT,"draft":"先后各一禁，随后 1–2–2–1 选人。",
            "vision":{"bush_reveal_dist":BUSH_REVEAL_DIST,"stealth_reveal_dist":STEALTH_REVEAL_DIST,
                      "reveal_seconds":round(REVEAL_TICKS*DT,1),
                      "rule":"草丛隐藏敌方单位，近身 2 格或草内攻击/受伤显形；技能隐身近身 4 格显形。选手 observation() 仅返回可见敌人。"},
            "coach_packet":{"revision":0,"hero":"piper"},
            "player_packet":{"revision":8,"actions":{"A0":{"move_to":[7.5,4.2],"target":"B2","fire":True}}},
            "actions":"move_to 为连续目的地。定点射击用 aim_at [x,y]，跟踪射击用 target；两者选其一。缺省时不对应移动或开火。",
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
