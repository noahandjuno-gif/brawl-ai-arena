"""Draft and equipment features shared by the fitter and inference."""
from functools import lru_cache
import sim2d as e

H=e.ROSTER
STAT={h:e.roster_stats(h) for h in H}
ROLE={h:r["role"] for h,r in H.items()}
MECH={h:set(e.hero_mechs(h)) for h in H}

@lru_cache(maxsize=256)
def terrain_features(mid):
    geo=e.map_geometry(mid)
    def area(key):
        return sum(w*h for x,y,w,h in geo.get(key,()))/(33*21)
    return (area("walls"),area("indestructible_walls"),area("cover"),area("water"),len(geo["sites"]))

@lru_cache(maxsize=24000)
def individual(mid,h):
    mode=e.MAPS[mid]["mode"]
    wall,iron,grass,water,sites=terrain_features(mid)
    traits=[("h/"+h,1.0),("m/"+mode+"/"+h,.77),("map/"+mid+"/"+h,.27)]
    for key,value in (("wall",(wall-.08)*7),("iron",iron*9),("grass",(grass-.12)*5),
                      ("water",water*7),("zones",max(0,sites-1)*.65)):
        if abs(value)>.02:
            traits.append((key+"/"+h,max(-1.3,min(1.3,value))*.67))
    return tuple(traits)

def synergy(a,b):
    return "pair/"+"/".join(sorted((a,b)))

def duel(a,b):
    return "duel/"+"/".join(sorted((a,b))),1 if a<b else -1

def equip_context(mid,allies,enemies):
    wall,iron,grass,water,_=terrain_features(mid)
    return tuple(label for flag,label in (
        (wall+iron>.13,"closed"),(grass>.16,"bush"),(water>.07,"water"),
        (sum(ROLE[h] in ("Assassin","Tank") for h in enemies)>=2,"dive"),
        (sum(STAT[h][2]>=8.5 for h in enemies)>=2,"range"),
        (any(ROLE[h]=="Support" for h in allies),"support")) if flag)

def equip_features(mode,h,cfg,context=()):
    r=H[h]
    a=cfg.get("star_power",r.get("default_star_power",0))
    b=cfg.get("gadget",r.get("default_gadget",0))
    yield "sp/"+h, .62*(1 if a else -1)
    yield "gd/"+h, .62*(1 if b else -1)
    yield "spm/"+mode+"/"+h, .33*(1 if a else -1)
    yield "gdm/"+mode+"/"+h, .33*(1 if b else -1)
    yield "spt/"+r["star_powers"][a]["type"],.35
    yield "gdt/"+r["gadgets"][b]["type"],.35
    for tag in context:
        yield "spc/"+tag+"/"+h,.22*(1 if a else -1)
        yield "gdc/"+tag+"/"+h,.22*(1 if b else -1)
        for gear in cfg["gears"]:
            yield "gearc/"+tag+"/"+gear,.22
    for gear in cfg["gears"]:
        yield "gear/"+gear,.6
        yield "gear/"+h+"/"+gear,.32
        yield "gear/"+mode+"/"+gear,.28
    if "buffie" in cfg:
        yield "buff/"+cfg["buffie"],.38
        yield "buff/"+h+"/"+cfg["buffie"],.38
        yield "buffm/"+mode+"/"+h+"/"+cfg["buffie"],1.0
        for tag in context:
            yield "buffctx/"+tag+"/"+h+"/"+cfg["buffie"],1.0

def strength(features,coef):
    return sum(v*coef.get(k,0.) for k,v in features)

def composition(mid,h,ours,enemy,coef):
    hp,spd,reach,dmg,_,_=STAT[h]
    role=ROLE[h]
    walls,iron,grass,water,sites=terrain_features(mid)
    lane=(walls+iron>.125)
    amt=sum(.42*coef.get(synergy(h,a),0) for a in ours)
    counter=0.
    labels=[]
    for opp in enemy:
        key,sign=duel(h,opp)
        counter+=.40*sign*coef.get(key,0)
        if ROLE[opp]=="Tank" or STAT[opp][0]>=10000:
            counter+=.30 if h in ("colette","lou","emz","griff","shelly","otis","8bit","frank","chester") else .05*(dmg/2000)
            labels.append("压制高血量前排")
        if ROLE[opp]=="Assassin":
            counter+=.23 if h in ("doug","shelly","gale","frank","lou","otis","chester","surge","bull","buster") else (-.09 if role=="Artillery" else 0)
            labels.append("应对近身突入")
        if STAT[opp][2]>=9:
            counter+=.18 if (reach>=9.3 or lane and ("over_wall" in MECH[h] or role=="Assassin")) else 0
            labels.append("争夺远程射线")
    if ours:
        amt-=.17*sum(ROLE[a]==role for a in ours)
        if all(STAT[a][2]<6 for a in ours):
            amt+=.16 if reach>=8 else -.18
        if all(STAT[a][0]<7000 for a in ours):
            amt+=.18 if hp>=8800 else 0
        if {"rey","ruby"}<=set(ours)|{h}:
            amt+=.24
    return amt,counter,labels

def draft_rows(mid,allies,rivals,available,coef,map_bias=None):
    mode=e.MAPS[mid]["mode"]
    wall,iron,grass,water,sites=terrain_features(mid)
    rows=[]
    for h in available:
        hp,speed,reach,damage,_,_=STAT[h]
        map_score=strength(individual(mid,h),coef)
        context=.004*min(40,max(-40,e.MAPS[mid]["effect"].get(h,0)))
        context+=.22*(water>.06 and "water_walk" in MECH[h])
        context+=.20*((wall+iron)>.12 and "over_wall" in MECH[h])
        context+=.13*(grass>.15 and ROLE[h] in ("Tank","Assassin"))
        context+=.12*(mode=="brawlBall")*(speed-2.3)
        sy,co,labels=composition(mid,h,allies,rivals,coef)
        reasons=[f"自博弈英雄、模式与地图评分 {map_score:+.2f}",f"阵容协同 {sy:+.2f}，对位 {co:+.2f}"]
        if context>.10:
            reasons.append("适应地图水域、掩体或官方地图评分")
        if labels:
            reasons.append("、".join(dict.fromkeys(labels)))
        residual=map_bias.get(h,0.) if map_bias else 0.
        if abs(residual)>.06:
            reasons.append(f"同图强阵容换边对抗修正 {residual:+.2f}")
        rows.append((map_score+context+sy+co+residual,h,reasons))
    return sorted(rows,reverse=True)

def select_loadout(obs,coef,adjustment=None):
    side=obs["you"]
    mid=obs["map"]
    mode=obs["mode"]
    wall,iron,grass,water,sites=terrain_features(mid)
    opponents=obs["picks"][e.other(side)]
    divers=sum(ROLE[h] in ("Tank","Assassin") for h in opponents)
    allies=obs["picks"][side]
    context=equip_context(mid,allies,opponents)
    adjustment=adjustment or {}
    def value(h,cfg):
        return sum(v*(coef.get(k,0.)+adjustment.get(k,0.)) for k,v in equip_features(mode,h,cfg,context))
    out={}
    for uid,u in obs["field"]["units"].items():
        if uid[0]!=side:
            continue
        h=u["hero"]
        hero=H[h]
        cfg={"star_power":0,"gadget":0,"gears":[]}
        for field,pool in (("star_power","star_powers"),("gadget","gadgets")):
            scores=[]
            for i,v in enumerate(hero[pool]):
                cfg[field]=i
                kind=v["type"]
                bias=.06*(kind=="range_passive" and wall+iron<.10)
                bias+=.13*(kind in ("low_hp_shield","band_aid","heal","shield") and mode in ("bounty","knockout","gemGrab"))
                bias+=.10*(kind in ("reload_passive","reload_boost","damage_passive") and mode=="heist")
                bias+=.075*divers*(kind in ("cc","slow_on_hit"))
                bias+=.07*(kind=="heal" and not any(ROLE[a]=="Support" for a in allies))
                bias+=.08*(kind=="wallbreak" and wall>.1)
                scores.append(value(h,cfg)+bias)
            cfg[field]=max(range(len(scores)),key=scores.__getitem__)
        best=[]
        for gear in hero["available_gears"]:
            cfg["gears"]=[gear]
            bias={"shield":.16 if STAT[h][0]<7000 else .09,
                  "damage":.13,"speed":grass*(1.3 if STAT[h][2]<6 else .7),
                  "vision":grass*(.9+divers*.22),"health":.09 if mode in ("knockout","bounty") else .05,
                  "gadget_cd":.035,"reload_speed":.24,"pet_power":.32,"super_charge":.23}.get(gear,.18)
            best.append((value(h,cfg)+bias,gear))
        cfg["gears"]=[g for _,g in sorted(best,reverse=True)[:2]]
        if hero.get("buffies"):
            scores=[]
            for slot in hero["buffies"]:
                cfg["buffie"]=slot
                bias=.10*(slot=="star")+.10*(slot=="hyper" and mode in ("heist","hotZone"))
                scores.append((value(h,cfg)+bias,slot))
            cfg["buffie"]=max(scores)[1]
        out[uid]=cfg
    return out


def matchup_features(mid,hero,allies,rivals):
    yield from individual(mid,hero)
    for ally in allies:
        yield synergy(hero,ally),.42
        yield "ally_role/"+hero+"/"+ROLE[ally],.23
    for rival in rivals:
        key,sign=duel(hero,rival)
        yield key,.40*sign
        yield "enemy_role/"+hero+"/"+ROLE[rival],.26
        if STAT[rival][2]>=9:
            yield "long_rival/"+hero,.23
        if STAT[rival][0]>=10000:
            yield "heavy_rival/"+hero,.23

def rank_position(mid,ours,enemy,available,action,first,model):
    coef=model["coef"]
    bias=model.get("map_bias",{}).get(mid,{})
    mode=e.MAPS[mid]["mode"]
    delta=model.get("draft_delta",{})
    scale=model.get("draft_scale",{}).get(mode,0.)
    def ranked(allies,rivals):
        base=draft_rows(mid,allies,rivals,available,coef,bias)
        if not scale or not delta:
            return base
        adjusted=[]
        for value,h,reason in base:
            change=scale*strength(matchup_features(mid,h,allies,rivals),delta)
            detail=[f"同阵容替换一人对照 {change:+.2f}"] if abs(change)>.06 else []
            adjusted.append((value+change,h,reason+detail))
        return sorted(adjusted,reverse=True)
    if action=="ban":
        rows=ranked(enemy,ours)
        return rows[1:]+rows[:1] if first and len(rows)>1 else rows
    rows=ranked(ours,enemy)
    power=model.get("search",{}).get(mode,0.)
    if not power or len(ours)>=3 or len(enemy)>=3:
        return rows
    # The next pick(s) in 1-2-2-1 determine whether to reserve a partner or deny a rival.
    order=("us","them","them","us","us","them") if first else ("them","us","us","them","them","us")
    i=len(ours)+len(enemy)
    future=order[i+1:i+3]
    if not future:
        return rows
    opp=ranked(enemy,ours)
    shortlist=list(dict.fromkeys([h for _,h,_ in rows[:8]]+[h for _,h,_ in opp[:8]]))
    base_self={h:s for s,h,_ in rows if h in shortlist}
    base_opp={h:s for s,h,_ in opp if h in shortlist}
    pair_bonus={}
    def delta(a,b,same):
        key=(a,b,same)
        if key not in pair_bonus:
            # Evaluate incremental role coverage and pair/counter effects; discard constant map strength.
            if same:
                v,_,_=composition(mid,a,[b],[],coef)
            else:
                _,v,_=composition(mid,a,[],[b],coef)
            pair_bonus[key]=v
        return pair_bonus[key]
    adjusted=[]
    for initial,h,reasons in rows[:8]:
        values=[]
        same=future[0]=="us"
        base=base_self if same else base_opp
        opts=sorted(((base[b]+delta(b,h,same),b) for b in shortlist if b!=h),reverse=True)[:4]
        for v,b in opts:
            val=v if same else -v
            if len(future)>1:
                next_self=future[1]=="us"
                tbl=base_self if next_self else base_opp
                reply=max((tbl[c]+delta(c,h,next_self)+delta(c,b,next_self==same)
                           for c in shortlist if c not in (b,h)),default=0.)
                val+=.57*(reply if next_self else -reply)
            values.append(val)
        check=(max(values) if same else min(values)) if values else 0.
        adjusted.append((initial+power*check,h,reasons+["按 1–2–2–1 估算后续选位"]))
    # Only shortlist members participate in the lookahead; keep the unsearched tail below them.
    adjusted.sort(reverse=True)
    floor=adjusted[-1][0]-.001
    tail=[(floor-(rows[8][0]-s),h,r) for s,h,r in rows[8:]] if len(rows)>8 else []
    return adjusted+tail



def mode_model(model,mode):
    key=model.get("coef_aliases",{}).get(mode,mode)
    coef=model.get("mode_coefs",{}).get(key)
    return model if coef is None else model|{"coef":coef}


def gear_adjustment(model,mode):
    overrides=model.get("mode_equip_delta",{})
    if mode in overrides:
        return overrides[mode]
    return model.get("equip_delta",{}) if mode in model.get("equip_modes",()) else {}
