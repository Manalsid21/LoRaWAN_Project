from abc import ABC,abstractmethod
from collections import defaultdict
import numpy as np
import mesa
from .messaging import Message

class Agent(mesa.Agent,ABC):
    def __init__(self,model,agent_id,bus):
        super().__init__(model);self.agent_id=agent_id;self.bus=bus;self.state={}
    def update_state(self,observation,previous_action=None):
        self.state={**self.state,**observation,'previous_action':previous_action}
    @abstractmethod
    def step(self):pass

class UtilityFunction:
    def __init__(self,game):self.game=game
    def evaluate(self,i,resource,count):return self.game.utility(i,resource,count)

class UtilityAgent(Agent):
    def __init__(self,model,agent_id,bus,utility):super().__init__(model,agent_id,bus);self.utility=utility
    def decide(self,i,current,counts):return self.utility.game.best_response(i,current,counts)
    def step(self):return self.state

class EndDeviceAgent(UtilityAgent):
    def __init__(self,model,device_id,bus,game,kb,application):
        super().__init__(model,device_id,bus,UtilityFunction(game));self.device_id=device_id;self.kb=kb;self.application=application
        self.rule=kb.query(application,int(game.min_sfs[device_id]));self.observations=0
        bus.register('application/'+application+'/device/'+str(device_id)+'/event/up',self.on_measurement)
        bus.register('device/'+str(device_id)+'/decide',self.on_decide)
    def on_measurement(self,topic,message):
        self.update_state({'observation':message['value']},self.state.get('allocation',-1));self.observations+=1
        self.bus.reply(message,{'observed':True,'weight':self.rule['weight']},str(self.device_id))
    def on_decide(self,topic,message):
        v=message['value'];self.update_state(v,self.state.get('allocation',-1))
        choice,gain=self.decide(self.device_id,int(v['current']),v['counts'])
        self.bus.reply(message,{'choice':choice,'gain':gain},str(self.device_id))

class Sensor:
    def __init__(self,device_id,application,bus):self.device_id=device_id;self.application=application;self.bus=bus
    def measure(self,value):
        return self.bus.request('application/'+self.application+'/device/'+str(self.device_id)+'/event/up',{'value':value,'unit':'synthetic'},source='sensor-'+str(self.device_id))

class Actuator:
    def __init__(self,device_id,bus):
        self.device_id=device_id;self.bus=bus;self.resource=-1;self.seen={}
        bus.register('device/'+str(device_id)+'/command/down',self.on_command)
    def on_command(self,topic,message):
        self.resource=int(message['value']['resource'])
        self.bus.publish('device/'+str(self.device_id)+'/state',Message('actuator-'+str(self.device_id),{'resource':self.resource},kind='ack'),retain=True,correlation=message['correlation'])

class GatewayAgent(UtilityAgent):
    def __init__(self,model,gw_id,bus,game):
        super().__init__(model,gw_id,bus,UtilityFunction(game));self.estimate=None;self.history=defaultdict(dict);self.members=[]
        bus.register('gateway/'+str(gw_id)+'/init',self.on_init);bus.register('gateway/'+str(gw_id)+'/mix',self.on_mix)
        bus.register('lora/consensus/estimate/+',self.on_estimate)
    def on_estimate(self,topic,message):
        v=message['value'];self.history[(v['epoch'],v['iteration'])][v['gateway']]=np.array(v['estimate'])
    def announce(self,epoch,iteration):
        self.bus.publish('lora/consensus/estimate/'+str(self.agent_id),Message(str(self.agent_id),{'gateway':self.agent_id,'epoch':epoch,'iteration':iteration,'estimate':self.estimate.tolist()}))
    def on_init(self,topic,message):
        v=message['value'];self.members=v['members'];self.estimate=np.bincount([a for a in v['local_allocations'] if a>=0],minlength=len(self.utility.game.resources)).astype(float)
        self.announce(v['epoch'],0);self.bus.reply(message,{'ready':True},str(self.agent_id))
    def on_mix(self,topic,message):
        v=message['value'];prior=self.history.get((v['epoch'],v['iteration']-1),{});neighbor=self.members[(self.members.index(self.agent_id)+1)%len(self.members)]
        if neighbor not in prior:self.bus.reply(message,{'missing':True},str(self.agent_id));return
        self.estimate=.5*self.estimate+.5*prior[neighbor]
        self.announce(v['epoch'],v['iteration']);self.bus.reply(message,{'estimate':self.estimate.tolist()},str(self.agent_id))

class NetworkServerAgent(UtilityAgent):
    def __init__(self,model,bus,game):super().__init__(model,'network-server',bus,UtilityFunction(game));self.allocation=[]
    def commit(self,i,r):
        reply=self.bus.request('device/'+str(i)+'/command/down',{'resource':int(r)},source=self.agent_id)
        if reply['value']['resource']!=r:raise RuntimeError('Actuator state mismatch')
        self.allocation[i]=r
        self.bus.publish('lora/consensus/0/choice/'+str(i),Message(str(i),{'resource':int(r)}))

class ApplicationAgent(UtilityAgent):
    def __init__(self,model,app,bus,game,kb):
        super().__init__(model,app,bus,UtilityFunction(game));self.rule=kb.query(app)
        bus.publish('application/'+app+'/policy',Message(app,self.rule),retain=True)
