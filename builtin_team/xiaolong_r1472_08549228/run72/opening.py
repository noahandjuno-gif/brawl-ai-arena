"""A first/second-seat ban policy layered over a frozen draft. Never read hidden bans."""
from xiaolong_r1472_08549228.run72.players import Agent as BaseAgent,recommend

def slot(mid,pro,first):
    return f"{mid}/{int(pro)}/{int(first)}"

def reorder(agent,mid,bans,ours,enemy,pro,first,code,top=5,allowed=None):
    result=recommend(agent.data,mid,bans,ours,enemy,'ban',max(top,8),allowed)
    rows=result['recommendations']
    if code and len(rows)>code:
        # Use the pick order the same policy expects after the visible bans.
        targets=recommend(agent.data,mid,bans,ours,enemy,'pick',8,allowed)['recommendations']
        if len(targets)>code:
            h=targets[code]['hero']
            i=next((j for j,r in enumerate(rows) if r['hero']==h),None)
            if i is None:
                full=recommend(agent.data,mid,bans,ours,enemy,'ban',200,allowed)['recommendations']
                rows[:]=full
                i=next(j for j,r in enumerate(rows) if r['hero']==h)
            r=rows.pop(i)
            if rows:r['score']=round(max(r['score'],rows[0]['score']+.001),4)
            r['reasons'].append(('暗禁' if pro else '明禁')+('先手' if first else '后手')+f'，保留前 {code} 个选人选项')
            rows.insert(0,r)
    result['recommendations']=rows[:top]
    return result

class Opener(BaseAgent):
    def code(self,mid,pro,first):
        return self.data.get('openings',{}).get(slot(mid,pro,first),0)
    def draft(self,obs):
        if obs['draft_action']=='ban' and self.data.get('openings'):
            pro=bool(obs.get('ranked_format',{}).get('ordered_picks'))
            first=obs['first']==obs['you']
            mid=obs['map'];code=self.code(mid,pro,first)
            if code:
                return reorder(self,mid,obs['bans'],[],[],pro,first,code,1,obs['available'])['recommendations'][0]['hero']
        return super().draft(obs)
    def recommend_bp(self,map_id,bans,ours,enemy,action='pick',top_n=5):
        # The CLI supplies no seat or tier, use the standard visible ban sequence.
        if action=='ban' and len(bans)<2 and not ours and not enemy:
            code=self.code(map_id,False,not bans)
            if code:return reorder(self,map_id,bans,ours,enemy,False,not bans,code,top_n)
        return super().recommend_bp(map_id,bans,ours,enemy,action,top_n)
