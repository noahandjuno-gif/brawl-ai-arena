"""Reference coach, continuous aiming policy, and training parameter format."""
import json
import math
from pathlib import Path

import sim2d as e


STYLES = {
    "balanced": {},
    "pressure": {"range": .78, "risk": .28, "relay": .25, "reach": .85},
    "control": {"relay": .77, "risk": .9, "range": .91, "diversity": .7},
}
PILOT = {"relay": .48, "risk": .55, "range": .91}
COACH = {"map_weight": 1.7, "diversity": .65, "reach": .6}
FIELDS = {"pilot": PILOT, "coach": COACH}
BOUNDS = {"relay": (0,1.5), "risk": (0,1.5), "range": (.45,1.05),
          "map_weight": (0,5), "diversity": (0,2), "reach": (0,2)}


def baseline(style="balanced"):
    options=STYLES[style]
    return {"protocol":e.PROTOCOL,"balance":e.BALANCE,**{group:dict(values)|{k:v for k,v in options.items() if k in values}
                                     for group,values in FIELDS.items()}}


def load(path):
    result=baseline()
    if path is None: return result
    raw=json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw,dict) or raw.get("protocol")!=e.PROTOCOL:
        raise ValueError("2D 策略需要 protocol: 2。")
    for group,defaults in FIELDS.items():
        weights=raw.get(group,{})
        if not isinstance(weights,dict) or set(weights)-set(defaults):
            raise ValueError(group+" 有未知字段。")
        for key,value in weights.items():
            low,high=BOUNDS[key]
            if type(value) not in (int,float) or not low<=value<=high:
                raise ValueError(f"{group}.{key} 需要为 {low} 至 {high} 的数字。")
        result[group].update(weights)
    return result


def mutate(profile,rng):
    new={key:value.copy() if isinstance(value,dict) else value for key,value in profile.items()}
    group=rng.choice(list(FIELDS))
    for key in rng.sample(list(FIELDS[group]),rng.randint(1,2)):
        low,high=BOUNDS[key]
        value=new[group][key]+rng.gauss(0,(high-low)*.17)
        new[group][key]=round(max(low,min(high,value)),4)
    return new


def coach(state,side,weights):
    taken=state["picks"][side]
    info=e.MAPS[state["map"]]
    ban=e.draft_actor(state)[1]=="ban"
    wall_amount,_,water=info["density"]

    def rating(hero):
        kind=e.ROSTER[hero]["role"]
        hp,speed,reach,damage,*_=e.roster_stats(hero)
        value=info["effect"].get(hero,0)/35*weights["map_weight"]
        value+=hp*.00008+speed*.3+damage*.00027+reach*.22*weights["reach"]
        if kind=="Marksman": value-=3.5*(wall_amount+water*.3)
        if kind=="Tank": value+=1.7*wall_amount
        if not ban: value-=weights["diversity"]*sum(e.ROSTER[g]["role"]==kind for g in taken)
        return value

    return max(e.available(state),key=rating)


def waypoint(state,start,dst,hero=None):
    if e.can_move(state,start,dst,hero):
        return dst
    candidates=[]
    blocks=state["geometry"]["walls"]+([] if hero and "water_walk" in e.hero_mechs(hero) else state["geometry"].get("water",[]))
    for x,y,w,h in blocks:
        delta=e.RADIUS+.19
        for pos in ([x-delta,y-delta],[x+w+delta,y-delta],
                    [x-delta,y+h+delta],[x+w+delta,y+h+delta]):
            if e.distance(start,pos)>.28 and e.can_move(state,start,pos,hero):
                viable = e.can_move(state,pos,dst,hero)
                candidates.append((e.distance(start,pos)+e.distance(pos,dst)+(0 if viable else 3.2),pos))
    if candidates:
        return min(candidates,key=lambda row:row[0])[1]
    return dst


def gem_positions(state,side,weights):
    units={uid:u for uid,u in state["units"].items() if u["hp"]>0}
    ours=[(uid,u) for uid,u in units.items() if uid[0]==side]
    if not ours:
        return {}
    mine=state["geometry"]["mine"]
    objective=state["gem_state"]
    own_dir=-1 if side=="A" else 1
    if objective["leader"]==side:
        carrier_id,carrier=max(ours,key=lambda v:v[1]["gems"])
        home=[mine[0]+own_dir*(3.2+weights["relay"]*1.9),mine[1]]
        return {uid:home if uid==carrier_id else [home[0]-own_dir*1.9,home[1]+(-1 if uid[-1]=="0" else 1)*1.65]
                for uid,_ in ours}
    if objective["leader"]==e.other(side):
        opponents=[(uid,u) for uid,u in units.items() if uid[0]!=side and e.is_detected(state,uid,side)]
        if opponents:
            _,carrier=max(opponents,key=lambda v:v[1]["gems"])
            return {uid:[min(e.WIDTH-1,max(1,carrier["pos"][0]+own_dir*.9)),
                         min(e.HEIGHT-1,max(1,carrier["pos"][1]+(seat-1)*.75))]
                    for seat,(uid,_) in enumerate(ours)}
    pick=mine
    if objective["ground"]:
        pick=max(objective["ground"],key=lambda item:
                 item["count"]*2 + 1/(1+e.distance(item["pos"],mine)))["pos"]
    collector=min(ours,key=lambda v:e.distance(v[1]["pos"],pick)-.18*v[1]["gems"])[0]
    return {uid:pick if uid==collector else [mine[0]+own_dir*.9,mine[1]+(-1 if seat==0 else 1)*1.45]
            for seat,(uid,_) in enumerate(ours)}


def mode_destination(state,side,seat,uid,pos,weights):
    mode=state["mode"]
    own_dir=-1 if side=="A" else 1
    if mode=="heist":
        esafe=state["heist_state"]["safes"][e.other(side)]["pos"]
        osafe=state["heist_state"]["safes"][side]["pos"]
        if seat==2:
            return [osafe[0]-own_dir*3.5,osafe[1]]
        return [esafe[0]+own_dir*2.6,max(1.5,min(e.HEIGHT-1.5,esafe[1]+(seat-.5)*2.0))]
    if mode=="hotZone":
        sites=state["geometry"]["sites"]
        prog=state["hotzone_state"]["progress"][side]
        open_sites=[sites[i] for i,p in enumerate(prog) if p<100.0] or sites
        target=open_sites[seat%len(open_sites)]
        return [target[0]+own_dir*.5,target[1]+(seat-1)*.45]
    if mode=="bounty":
        bs=state["bounty_state"]["blue_star"]
        if bs["holder"] is None and seat==1:
            return list(bs["pos"])
        return [e.WIDTH/2+own_dir*2.2,3.0+seat*4.0]
    if mode=="knockout":
        g=state["knockout_state"]["gas"]+1.6
        tx=max(g,min(e.WIDTH-g,e.WIDTH/2+own_dir*1.8))
        ty=max(g,min(e.HEIGHT-g,3.2+seat*3.8))
        return [tx,ty]
    if mode=="brawlBall":
        ball=state["ball_state"]
        if ball["carrier"]==uid:
            return [e.WIDTH-1.0 if side=="A" else 1.0,e.HEIGHT/2]
        if seat==1 or ball["carrier"] is None:
            return list(ball["pos"])
        return [max(2.0,min(e.WIDTH-2.0,ball["pos"][0]-own_dir*2.0)),max(2.0,min(e.HEIGHT-2.0,ball["pos"][1]+(-2.0 if seat==0 else 2.0)))]
    sites=state["geometry"]["sites"]
    if not sites:
        return [e.WIDTH/2+own_dir*1.5,3.5+seat*3.5]
    relay=e.active_site(state)
    primary=sites[seat%len(sites)]
    hot=sites[relay] if 0<=relay<len(sites) else primary
    dest=hot if e.distance(pos,hot)<e.distance(pos,primary)*(1+weights["relay"])-.4 else primary
    return [dest[0]+(-.62 if side=="A" else .62),dest[1]+(seat-1)*.39]


def orders(state,side,weights):
    units=state["units"]
    # Respect true fog-of-war: only see detected enemies!
    enemy=[(uid,u) for uid,u in units.items() if uid[0]!=side and u["hp"]>0 and e.is_detected(state,uid,side)]
    is_gem=state["mode"]=="gemGrab"
    gem_plan=gem_positions(state,side,weights) if is_gem else {}
    result={}
    for seat,uid in enumerate(e.unit_ids(side)):
        unit=units[uid]
        if not unit["hp"]: continue
        pos=unit["pos"]
        hp,_,reach,_,_,_=e.roster_stats(unit["hero"])
        if is_gem:
            destination=gem_plan[uid]
        else:
            destination=mode_destination(state,side,seat,uid,pos,weights)
        if e.distance(pos,destination)<=.18: destination=pos
        # Move along the nearest clear route while tracking a visible enemy inside weapon range.
        opponents=[(id,target) for id,target in enemy if e.distance(pos,target["pos"])<=reach*1.02 and e.line_of_fire(state,pos,target["pos"],unit["hero"])]
        if opponents:
            target, rival=min(opponents,key=lambda pair:e.distance(pos,pair[1]["pos"])+.0016*pair[1]["hp"]-.52*pair[1].get("gems",0))
            if unit["hp"]<hp*.23*weights["risk"] and e.distance(pos,rival["pos"])<reach*.72:
                angle=math.atan2(pos[1]-rival["pos"][1],pos[0]-rival["pos"][0])
                opts=[[pos[0]+1.4*math.cos(angle+turn),pos[1]+1.4*math.sin(angle+turn)] for turn in (0,.7,-.7)]
                destination=next((v for v in opts if e.can_move(state,pos,v,unit["hero"])),pos)
            elif not is_gem and state["mode"]!="brawlBall" and e.distance(pos,rival["pos"]) < reach*weights["range"] and e.distance(pos,destination)<1.0:
                destination=pos
            action={"target":target,"fire":True}
        elif state["mode"]=="heist":
            esafe=state["heist_state"]["safes"][e.other(side)]["pos"]
            if e.distance(pos,esafe)<=reach*1.05 and e.line_of_fire(state,pos,esafe,unit["hero"]):
                action={"aim_at":esafe,"fire":True}
            elif enemy:
                target,rival=min(enemy,key=lambda pair:e.distance(pos,pair[1]["pos"]))
                action={"target":target,"fire":e.line_of_fire(state,pos,rival["pos"],unit["hero"]) and e.distance(pos,rival["pos"])<=reach+1.3}
            else:
                action={"fire":False}
        elif enemy:
            target,rival=min(enemy,key=lambda pair:e.distance(pos,pair[1]["pos"]))
            action={"target":target,"fire":e.line_of_fire(state,pos,rival["pos"],unit["hero"]) and e.distance(pos,rival["pos"])<=reach+1.3}
        else:
            action={"fire":False}
        result[uid]={"move_to":list(waypoint(state,pos,destination,unit["hero"])),**action}
    return result


def decision(state,side,profile):
    if not e.can_submit(state,side):
        raise ValueError("当前不能为该阵营提交。")
    packet={"revision":state["revision"]}
    if state["phase"]=="draft":
        packet["hero"]=coach(state,side,profile["coach"])
    else:
        packet["actions"]=orders(state,side,profile["pilot"])
    return packet


def run_match(map_id,seed,players,first=None,*,fast=False):
    state=e.make_match(map_id,seed,first)
    if fast: state["fast"]=True
    while state["phase"]=="draft":
        side,_=e.draft_actor(state)
        e.submit(state,side,decision(state,side,players[side]))
    while state["phase"]=="battle":
        for side in e.SIDES:
            e.submit(state,side,decision(state,side,players[side]))
    return state


def run_match_fast(map_id,seed,players):
    return run_match(map_id,seed,players,fast=True)
