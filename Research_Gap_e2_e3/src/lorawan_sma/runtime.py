from dataclasses import asdict,replace
from pathlib import Path
import json,time,threading,uuid
import numpy as np
import mesa
from .agents import EndDeviceAgent,Sensor,Actuator,GatewayAgent,ApplicationAgent,NetworkServerAgent
from .knowledge import KnowledgeBase
from .messaging import MqttClient,Message
from .radio import Config,Game
from .strategies import ConsensusAlgorithm

class Runtime:
    def __init__(self,n,seed,outdir,config=Config(),host='127.0.0.1',port=18883,failure=False):
        self.root=Path(__file__).resolve().parents[2];self.outdir=Path(outdir);self.outdir.mkdir(parents=True,exist_ok=True);self.rng=np.random.default_rng(seed)
        self.model=mesa.Model(rng=seed);self.n=n;self.seed=seed;self.failure=failure
        self.kb=KnowledgeBase(self.root/'knowledge'/'lorawan.owl')
        telemetry_rule=self.kb.query('telemetry');alarm_rule=self.kb.query('alarm')
        config=replace(config,duty_cycle=telemetry_rule['duty_cycle'])
        weights=np.full(n,telemetry_rule['weight']);weights[self.rng.choice(n,size=max(1,n//5),replace=False)]=alarm_rule['weight']
        self.game=Game(config,weights,np.full(n,telemetry_rule['minimum_sf']))
        prefix='study/'+uuid.uuid4().hex[:12];self.bus=MqttClient('runtime',prefix,host,port,self.outdir/'mqtt.jsonl');self.prefix=prefix
        self.offline=threading.Event();self.bus.register('sma/agent/1/statut',lambda t,m:self.offline.set() if m['value']=='offline' and m.get('kind')=='lwt' else None)
        self.devices=[];self.actuators=[]
        for i in range(n):
            app='alarm' if weights[i]>1 else 'telemetry'
            self.devices.append(EndDeviceAgent(self.model,i,self.bus,self.game,self.kb,app));self.actuators.append(Actuator(i,self.bus))
        self.server=NetworkServerAgent(self.model,self.bus,self.game);self.server.allocation=[-1]*n
        self.apps=[ApplicationAgent(self.model,a,self.bus,self.game,self.kb) for a in ('alarm','telemetry')]
        self.gw_buses={};self.gateways={};self.active_gateways=list(range(config.gateways))
        for gw in self.active_gateways:
            b=MqttClient(str(gw),prefix,host,port);self.gw_buses[gw]=b;self.gateways[gw]=GatewayAgent(self.model,gw,b,self.game)
        for i in range(n):Sensor(i,'alarm' if weights[i]>1 else 'telemetry',self.bus).measure(float(i%20))
        self.failure_record={};self.trace=[]
    def apply(self,allocation):
        for i,r in enumerate(allocation):self.server.commit(i,int(r))
    def random_feasible(self):
        g=self.game;counts=np.zeros(len(g.resources),int);a=[-1]*self.n
        for i in self.rng.permutation(self.n):
            choices=[r for r in range(len(g.resources)) if g.feasible(i,r,counts)]
            if choices:r=int(self.rng.choice(choices));a[i]=r;counts[r]+=1
        self.apply(a)
    def adapt(self,consensus=False):
        g=self.game;self.random_feasible();history=[g.metrics(self.server.allocation)];moves=0;converged=False;cursor=0;algo=ConsensusAlgorithm(g.config.consensus_tol);epoch=0
        for round_id in range(1,g.config.max_rounds+1):
            if consensus and self.failure and round_id==2:
                before=time.perf_counter();self.gw_buses[1].abort()
                if not self.offline.wait(8):raise RuntimeError('Actual broker LWT not received')
                self.active_gateways.remove(1);g.q=1-(1-g.config.gateway_reception)**len(self.active_gateways)
                self.failure_record={'failed_gateway':1,'at_round':round_id,'lwt_received':True,'detection_wall_s':time.perf_counter()-before,'remaining_gateways':len(self.active_gateways),'repartition':'modulo surviving gateway count'}
            exact=g.counts(self.server.allocation)
            if consensus:
                epoch+=1;estimated,k,err=algo.estimate(self,epoch)
                if not np.array_equal(estimated,exact):raise AssertionError('Consensus tolerance insufficient for exact count rounding')
                counts=estimated
            else:counts=exact
            changed=0;checked=0
            for offset in range(self.n):
                i=(cursor+offset)%self.n;current=self.server.allocation[i]
                proposal=self.bus.request('device/'+str(i)+'/decide',{'counts':counts.tolist(),'current':current})['value'];r=int(proposal['choice']);gain=float(proposal['gain']);checked+=1
                if r!=current and gain>1e-9:
                    # Commit guard enforces the coupled constraint and strict improvement.
                    fresh=g.counts(self.server.allocation);fresh_gain=g.best_response(i,current,fresh)[1]
                    after=fresh.copy()
                    if current>=0:after[current]-=1
                    if not g.feasible(i,r,after) or fresh_gain<=1e-9:continue
                    if current>=0:counts[current]-=1
                    if r>=0:counts[r]+=1
                    self.server.commit(i,r);changed+=1;moves+=1
                    if consensus and changed>=g.config.control_budget:break
            cursor=(cursor+checked)%self.n
            metric=g.metrics(self.server.allocation);metric.update(round=round_id,moves=changed,checked=checked,active_gateways=len(self.active_gateways));history.append(metric)
            if changed==0 and checked==self.n:converged=True;break
        eq=g.verify_equilibrium(self.server.allocation)
        if converged and not eq:raise AssertionError('False equilibrium certificate')
        return {'rounds':round_id,'converged':converged,'equilibrium_verified':eq,'moves':moves,'history':history,'consensus_iterations':algo.total_iterations,'consensus_final_disagreement':algo.last_error,'failure':self.failure_record}
    def execute(self,strategy,name):
        start=time.perf_counter()
        try:
            data=strategy.run(self);data.update(n=self.n,seed=self.seed,strategy=name,params=asdict(self.game.config),metrics=self.game.metrics(self.server.allocation),allocation=self.server.allocation,weights=self.game.weights.tolist(),resources=self.game.resources,capacity=self.game.capacity.tolist(),airtime_s=self.game.toa.tolist(),wall_seconds=time.perf_counter()-start,transport='real MQTT 3.1.1 over TCP',radio='analytical simulated expectations, not measured packets',mqtt_published=self.bus.sent,mqtt_received=self.bus.received,mqtt_errors=self.bus.errors)
            if self.bus.errors:raise RuntimeError(self.bus.errors)
            (self.outdir/'run.json').write_text(json.dumps(data,indent=2));return data
        finally:self.close()
    def close(self):
        for gw,b in self.gw_buses.items():
            if gw in self.active_gateways:b.close()
        self.bus.close()
