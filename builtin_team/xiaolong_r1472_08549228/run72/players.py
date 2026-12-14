"""The arena sees only public callbacks. All control layers use player observations."""
import math,random,sys,json
from pathlib import Path
from functools import lru_cache
from math import dist
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parents[1]))
import sim2d as e
from xiaolong_r1472_08549228.run72 import tactics,search,objectives
from xiaolong_r1472_08549228.league51 import promoted as live, strategy as ranker, space, advanced, recovery
from xiaolong_r1472_08549228.league51.micro import STATS,MANUAL
from xiaolong_r1472_08549228.league51.candidate import model as prior
from xiaolong_r1472_08549228.league51.strategy import ROLES
MODES=('gemGrab','brawlBall','hotZone','heist','knockout','bounty')
SEASON=tuple(r['playable_map'] for r in e.ranked_rotation())
H=tuple(e.ROSTER)
NEUTRAL=(-1,0,0,0,0,0,0,0,0)
BASIC=(0,0,0,0,0,0,0)

@lru_cache(300)
def terrain(mid):
    return ranker.terrain(mid)

def draft_score(w,mid,h,allies,foes):
    mode=e.MAPS[mid]['mode']
    v=w.get(h,0)+1.16*w.get(mode+':'+h,0)
    v+=.34*sum(z*w.get(h+'@'+str(i),0) for i,z in enumerate(terrain(mid)))
    for b in allies:
        v+=.46*w.get('+'.join(sorted((h,b))),0)
        v+=.27*w.get('+'.join(sorted((ROLES[h],ROLES[b])))+mode,0)
    for b in foes:
        v+=.34*(w.get(h+'>'+ROLES[b],0)-w.get(b+'>'+ROLES[h],0)+w.get(h+'!'+b,0)-w.get(b+'!'+h,0))
    return v

def recommend(model,mid,bans,ours,enemy,action,top=5,allowed=None):
    mode=e.MAPS[mid]['mode']
    model=model.get('by_mode',{}).get(mode,model)
    params=model['bp'].get(mode,BASIC)
    if not any(params):return live.recommend_bp(mid,bans,ours,enemy,action,top)
    scale,deny,cover,sync,book,prior_weight,flex=params[:7]
    key=ranker.key(mid,action,bans,ours,enemy)
    preset=prior['book'].get(key)
    available=set(allowed if allowed is not None else H)-set(bans)-set(ours)-set(enemy)
    us,them=(enemy,ours) if action=='ban' else (ours,enemy)
    rows=[]
    walls,iron,grass,water,zones=terrain(mid)
    for h in H:
        if h not in available:continue
        role=ROLES[h]
        val=draft_score(model['w'],mid,h,us,them)
        val2=draft_score(prior['w'],mid,h,us,them)
        value=scale*val+prior_weight*val2+model['maps'].get(mid,{}).get(h,0)
        bonus,reason=ranker.counter(h,them)
        value+=deny*bonus
        if action=="pick":
            value+=flex*max(0,draft_score(model['w'],mid,h,them,us))
        close=role in ('tank','dive')
        value+=cover*((grass*.22 if close else 0)+(.18*(walls+iron) if role=="lob" else 0)-(.16*(walls+iron+grass) if role=='sniper' else 0))
        value-=sync*sum(ROLES[a]==role for a in us)
        if preset and h==preset[0]:value+=book
        rows.append(dict(hero=h,score=round(value,4),role=e.ROSTER[h]['roleCn'],name=e.ROSTER[h]['name'],
                         reasons=[f'对局模型 {val:+.2f}',f'地图修正 {model["maps"].get(mid,{}).get(h,0):+.2f}']+([reason] if reason else [])))
    rows.sort(key=lambda r:-r["score"])
    if len(params)>7:search.rerank(rows,us,them,action,mid,model,params[7],draft_score)
    return dict(map=mid,map_name=e.MAPS[mid]['name'],mode=e.MAPS[mid]['modeCn'],bans=list(bans),ours=list(ours),enemy=list(enemy),action=action,recommendations=rows[:top])

def play(obs,g):
    if not g or tuple(g)==NEUTRAL:return live.act(obs)
    mask,route,variant,lead,range_bias,retreat,focus,group,pressure=g
    if mask<0:
        orders=advanced.adjust(obs,variant) if variant else live.act(obs)
    else:
        orders=space.routed(obs,mask,route)
    f=obs['field'];side=obs['you'];tick=round(f['t']*5)+1
    state={'geometry':dict(obs['geometry'],walls=f["walls"],indestructible_walls=f["indestructible_walls"])}
    mates=[(k,u) for k,u in f['units'].items() if k[0]==side and u['hp']>0]
    foes=[(k,u) for k,u in f['units'].items() if k[0]!=side and u['hp']>0 and not u.get('cocoon_hp') and
          max(u.get('spawn_protection_until',0),u.get('fly_until',0),u.get('realm_until',0))<=tick]
    ball=f.get("ball",{});mode=obs['mode'];sign=1 if side=='A' else -1
    for uid,u in mates:
        if uid not in orders or uid==ball.get("carrier") or u.get("cocoon_hp") or u.get("realm_until",0)>tick:continue
        a=orders[uid];p=u['pos'];h=u['hero']
        hp,speed,reach,dmg,ps,_=STATS[h];hp=u['hp']/hp
        gap,foe,nearest=min(((dist(p,v['pos']),k,v) for k,v in foes),default=(100,None,None))
        # Choose a route only when the engine reports that the segment can be walked.
        if group and len(mates)>1 and gap>max(5,reach):
            q=min((v['pos'] for k,v in mates if k!=uid),key=lambda t:dist(t,p))
            if group>0 and dist(q,p)>group and (q[0]-p[0])*sign>-.7 and e.can_move(state,p,q,h):a['move_to']=q[:]
            if group<0 and dist(p,q)<-group:
                dest=[p[0]+sign*.7,p[1]+(.65 if p[1]>q[1] else -.65)]
                if e.can_move(state,p,dest,h):a["move_to"]=dest
        safe_target=False
        if pressure and mode=='heist':
            safe=f["safes"][e.other(side)];q=safe['pos'];d=dist(p,q)
            if safe['shield_until']<=tick:
                if d<=reach+.1 and e.line_of_fire(state,p,q,h) and not a.get('super') and h not in ('hank','angelo'):
                    safe_target=True;a.pop("target",None);a.update(fire=True,aim_at=q[:])
                if hp>.3 and d>reach*pressure and e.can_move(state,p,q,h):a['move_to']=q[:]
        if pressure and mode=='hotZone':
            z=min(state['geometry']['sites'],key=lambda q:dist(p,q))
            if hp>.23 and 2.7*pressure<dist(p,z)<6 and e.can_move(state,p,z,h):a['move_to']=list(z)
        if pressure and mode=="brawlBall" and ball.get("pos") and (ball.get('carrier') or '')[:1]!=side:
            q=ball['pos'];v=ball.get('vec',[0,0])
            q=[q[i]+v[i]*.16 for i in (0,1)]
            if dist(p,q)<pressure*10 and e.can_move(state,p,q,h):a['move_to']=q
        if not nearest or safe_target:continue
        if retreat and hp<retreat and gap>2.8 and not a.get('super'):
            gas=f.get("knockout",{}).get("gas",0)
            best=-100
            for dx,dy in ((-1,0),(-.7,1),(-.7,-1),(0,1),(0,-1)):
                q=[p[0]+sign*dx,p[1]+dy]
                if not gas+.45<q[0]<32.55-gas or not e.can_move(state,p,q,h):continue
                utility=min(dist(q,v['pos'])+2.8*(not e.line_of_fire(state,v['pos'],q,v['hero'])) for _,v in foes)
                utility+=.45*e.inside_cover(state,q)
                if utility>best:a["move_to"]=q;best=utility
            if gap>4 and nearest['hp']>dmg and h not in MANUAL:a['fire']=False
            continue
        if range_bias and .7<gap<reach+2 and hp>.44 and u['ammo'] and not u.get('gems'):
            q=nearest['pos'];bias=min(1,max(-1,reach*range_bias-gap))
            dest=[p[i]+bias*(p[i]-q[i])/gap for i in (0,1)]
            if e.can_move(state,p,dest,h):a['move_to']=dest
        if not (lead or focus) or h in MANUAL or a.get('super') or a.get('gadget') or not u['ammo'] or u['next_fire']>tick:continue
        choices=[]
        for k,v in foes:
            d=dist(p,v["pos"])
            if d>reach+.8:continue
            dt=min(.58,d/max(2,ps)*lead) if math.hypot(*v['vel'])<4.5 else 0
            q=[v["pos"][i]+dt*v['vel'][i] for i in (0,1)]
            if not (0<=q[0]<=33 and 0<=q[1]<=21) or dist(p,q)>reach+.16 or not e.line_of_fire(state,p,q,h):continue
            together=sum(dist(m['pos'],q)<STATS[m['hero']][2]+.2 for _,m in mates)
            uval=focus*(.5*together+1.7*(v["hp"]<=dmg)-min(2,v['hp']/5400))-d*.14
            choices.append((uval+.5*v.get("gems",0)+2*(k==ball.get('carrier')),q))
        if choices:a.pop('target',None);a.update(fire=True,aim_at=max(choices)[1])
    return recovery.recover(obs,orders)

class Agent:
    def __init__(self,model):
        self.data=model
    def draft(self,obs):
        a=obs['you'];m=obs['mode']
        if not any(self.data['bp'].get(m,BASIC)):return live.draft(obs)
        args=(obs['map'],obs['bans'],obs['picks'][a],obs['picks'][e.other(a)],obs['draft_action'])
        picks=recommend(self.data,*args,1,obs['available'])['recommendations']
        return picks[0]['hero'] if picks else obs['available'][0]
    def act(self,obs):
        g=self.data.get('by_map',{}).get(obs['map']) or self.data['act'].get(obs['mode'],NEUTRAL)
        actions=play(obs,g[:9])
        if len(g)>10 and g[9]:actions=tactics.adjust(obs,actions,g[9],g[10])
        return objectives.adjust(obs,actions,g[11]) if len(g)>11 and g[11] else actions
    def choose_loadout(self,obs):return live.choose_loadout(obs)
    def recommend_bp(self,map_id,bans,ours,enemy,action="pick",top_n=5):
        return recommend(self.data,map_id,bans,ours,enemy,action,top_n)
