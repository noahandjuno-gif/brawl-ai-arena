"""Small tree over the top legal candidates in a snake pick."""
from xiaolong_r1472_08549228.league51.strategy import ROLES

def rerank(rows,us,them,action,mid,model,depth,scorefn):
    if not depth or len(rows)<4:return
    if action!='pick' or len(them)>=3:return
    # 1-2-2-1, at most one more pick for our side before they answer.
    double=len(us)+len(them) in (1,3)
    w=model['w'];fine=model['maps'].get(mid,{})
    order=rows[:12]
    pool=[r['hero'] for r in order]
    ours={r['hero']:r['score'] for r in order}
    enemy={h:scorefn(w,mid,h,them,us)+fine.get(h,0) for h in pool}
    def interaction(h,g):
        return .34*(w.get(h+'!'+g,0)-w.get(g+'!'+h,0)+w.get(h+'>'+ROLES[g],0)-w.get(g+'>'+ROLES[h],0))
    best=max(enemy.values())
    for r in order:
        h=r['hero']
        responses=[g for g in pool if g!=h]
        denial=best-max(enemy[g]-interaction(h,g) for g in responses)
        if double:
            combos=sorted((ours[g]+.46*w.get('+'.join(sorted((h,g))),0)-.18*(ROLES[h]==ROLES[g]),g) for g in responses)
            denial=max(c-ours[pool[0]]+best-max(enemy[b]-interaction(h,b)-interaction(g,b)
                for b in responses if b!=g) for c,g in combos[-3:])
        r['score']=round(r['score']+depth*denial,4)
        r['reasons'].append(f'连选与应对 {depth*denial:+.2f}')
    rows.sort(key=lambda r:-r['score'])
