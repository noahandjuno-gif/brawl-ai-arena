"""Controller used by both playoff workers and the published policy."""
from xiaolong_r1472_08549228.run72.opening import Opener
from xiaolong_r1472_08549228.run72.bounty_angles import adjust
from xiaolong_r1472_08549228.run72.carry import control

class Agent(Opener):
    def act(self,obs):
        orders=super().act(obs)
        if obs['mode']=='bounty' and self.data.get('bounty_angles'):
            return adjust(obs,orders,self.data['bounty_angles'])
        if obs['mode']=='brawlBall' and self.data.get('carry_flag') and obs['field']['ball'].get('overtime'):
            return control(obs,orders,self.data['carry_flag'])
        return orders
