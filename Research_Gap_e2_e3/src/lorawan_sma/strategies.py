from abc import ABC,abstractmethod
from pathlib import Path
import itertools,json,time
import numpy as np
from scipy.optimize import milp,Bounds,LinearConstraint
from .messaging import Message

class Strategy(ABC):
    @abstractmethod
    def run(self,runtime):pass

class SelfishUncoordinated(Strategy):
    def run(self,rt):
        g=rt.game;n=len(g.weights);a=[-1]*n;counts=np.zeros(len(g.resources),dtype=int)
        for i in rt.rng.permutation(n):
            # Tie-breaking channel is seeded. SF minimizes the solo cost.
            candidates=[r for r in range(len(g.resources)) if g.feasible(i,r,np.zeros(len(g.resources),int))]
            best=max((g.utility(i,r,1) for r in candidates),default=0)
            ties=[r for r in candidates if abs(g.utility(i,r,1)-best)<1e-9]
            r=int(rt.rng.choice(ties)) if best>0 else -1
            if r>=0 and counts[r]>=g.capacity[r]:r=-1
            if r>=0:counts[r]+=1
            a[i]=r
        rt.apply(a);return {'rounds':0,'converged':False,'moves':0,'history':[g.metrics(a)],'consensus_iterations':0}

class ConsensusAlgorithm:
    def __init__(self,tolerance):self.tolerance=tolerance;self.total_iterations=0;self.last_error=None
    def estimate(self,rt,epoch):
        members=list(rt.active_gateways);n_gw=len(members);a=rt.server.allocation
        for pos,gw in enumerate(members):
            local=[r for i,r in enumerate(a) if i%n_gw==pos]
            rt.bus.request('gateway/'+str(gw)+'/init',{'members':members,'local_allocations':local,'epoch':epoch})
        estimates=[]
        for k in range(1,36):
            estimates=[]
            for gw in members:
                reply=rt.bus.request('gateway/'+str(gw)+'/mix',{'epoch':epoch,'iteration':k})['value']
                if reply.get('missing'):raise RuntimeError('Missing previous gossip estimate')
                estimates.append(np.array(reply['estimate'])*n_gw)
            error=max(float(np.max(np.abs(estimates[i]-estimates[j]))) for i in range(n_gw) for j in range(n_gw))
            self.total_iterations+=1
            if error<self.tolerance:
                self.last_error=error;return np.rint(estimates[0]).astype(int),k,error
        raise RuntimeError('Consensus not certified within 35 iterations')

class NashStrategy(Strategy):
    def run(self,rt):return rt.adapt(consensus=False)

class DistributedConsensusStrategy(Strategy):
    def run(self,rt):return rt.adapt(consensus=True)

class CentralizedOptimum(Strategy):
    def __init__(self,cache_dir):self.cache_dir=Path(cache_dir);self.cache_dir.mkdir(exist_ok=True,parents=True)
    def solve(self,g):
        if len(set(g.min_sfs.tolist()))!=1:raise ValueError('Exact aggregated optimizer requires homogeneous coverage')
        weights=sorted(set(g.weights.tolist()))
        if weights!=[1.,5.]:raise ValueError('Exact aggregated optimizer expects telemetry=1 and alarm=5')
        A=int((g.weights==5).sum());T=len(g.weights)-A
        key=f'n{len(g.weights)}-a{A}-c{g.config.channels}-p{g.config.period_s}-b{g.config.packet_budget}-q{g.q:.8f}'
        path=self.cache_dir/(key+'.json')
        if path.exists():return json.loads(path.read_text())
        sfs=sorted(set(s for _,s in g.resources));configs=[];objective=[]
        for si,sf in enumerate(sfs):
            r=g.resources.index((0,sf));cap=int(g.capacity[r])
            for n in range(min(cap,A+T)+1):
                for k in range(max(0,n-T),min(n,A)+1):
                    t=n-k;configs.append((si,k,t));objective.append(-((5*k+t)*g.pdr(r,n)-n*g.config.energy_coefficient*g.energy[r]))
        M=np.zeros((len(sfs)+2,len(configs)))
        for j,(si,k,t) in enumerate(configs):M[si,j]=1;M[-2,j]=k;M[-1,j]=t
        lower=np.r_[np.full(len(sfs),g.config.channels),0,0];upper=np.r_[np.full(len(sfs),g.config.channels),A,T]
        start=time.perf_counter();solution=milp(np.array(objective),integrality=np.ones(len(configs)),bounds=Bounds(0,g.config.channels),constraints=LinearConstraint(M,lower,upper),options={'time_limit':120,'mip_rel_gap':1e-9})
        if not solution.success or solution.mip_gap>1e-8:raise RuntimeError(f'Central optimum not certified: {solution.message}, gap={solution.mip_gap}')
        chosen=[]
        for j,x in enumerate(solution.x):
            for _ in range(int(round(x))):chosen.append(list(configs[j]))
        data={'optimal_utility':float(-solution.fun),'optimality_gap':float(solution.mip_gap),'solver_status':solution.message,'solve_seconds':time.perf_counter()-start,'configurations':chosen,'sfs':sfs,'variables':len(configs)}
        path.write_text(json.dumps(data,indent=2));return data
    def run(self,rt):
        data=self.solve(rt.game);g=rt.game;critical=list(np.flatnonzero(g.weights==5));telemetry=list(np.flatnonzero(g.weights==1));a=[-1]*len(g.weights);channel_for_sf={sf:0 for sf in data['sfs']}
        for si,k,t in data['configurations']:
            sf=data['sfs'][si];channel=channel_for_sf[sf];channel_for_sf[sf]+=1;r=g.resources.index((channel,sf))
            for _ in range(k):a[critical.pop()]=r
            for _ in range(t):a[telemetry.pop()]=r
        rt.apply(a)
        assert abs(g.metrics(a)['utility_total']-data['optimal_utility'])<1e-5
        return {'rounds':1,'converged':True,'moves':int(sum(r>=0 for r in a)),'history':[g.metrics(a)],'consensus_iterations':0,'optimizer':data}


def enumerate_small_game(game):
    n=len(game.weights);R=len(game.resources);best=-float('inf');worst_eq=float('inf');equilibria=0;feasible=0
    for profile in itertools.product(range(-1,R),repeat=n):
        counts=game.counts(profile)
        if np.any(counts>game.capacity):continue
        if any(r>=0 and game.resources[r][1]<game.min_sfs[i] for i,r in enumerate(profile)):continue
        feasible+=1;w=game.metrics(profile)['utility_total'];best=max(best,w)
        if game.verify_equilibrium(profile):equilibria+=1;worst_eq=min(worst_eq,w)
    return {'agents':n,'resources':R,'profiles_enumerated':(R+1)**n,'feasible_profiles':feasible,'equilibria':equilibria,'social_optimum':best,'worst_equilibrium_utility':worst_eq,'poa':best/worst_eq if worst_eq>0 else None,'scope':'exact worst feasible pure equilibrium, reduced instance only'}
