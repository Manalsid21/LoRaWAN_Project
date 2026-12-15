from dataclasses import dataclass
import math
import numpy as np

@dataclass(frozen=True)
class Config:
    channels: int = 3
    sf_min: int = 7
    sf_max: int = 12
    period_s: float = 240.0
    phy_payload_bytes: int = 33  # 20 application bytes + assumed 13-byte overhead
    bandwidth_hz: int = 125000
    tx_power_w: float = 0.1  # illustrative electrical TX power, not RF power
    energy_coefficient: float = 0.25  # utility units/J
    duty_cycle: float = 0.01  # project-imposed budget, not a universal EU868 law
    max_load: float = 0.35
    packet_budget: int = 32  # explicit administrative capacity per (channel,SF)/period
    gateways: int = 3
    gateway_reception: float = 0.85
    control_budget: int = 16
    max_rounds: int = 160
    consensus_tol: float = 0.04


def airtime(sf, payload=33, bw=125000, coding_rate=1, preamble=8, crc=1, implicit=0):
    symbol = 2**sf / bw
    de = int(symbol > 0.016)
    symbols = 8 + max(math.ceil((8*payload-4*sf+28+16*crc-20*implicit)/(4*(sf-2*de)))*(coding_rate+4), 0)
    return (preamble+4.25+symbols)*symbol

class Game:
    def __init__(self, config=Config(), weights=None, min_sfs=None):
        self.config=config
        self.resources=[(c,s) for c in range(config.channels) for s in range(config.sf_min,config.sf_max+1)]
        self.toa=np.array([airtime(s,config.phy_payload_bytes,config.bandwidth_hz) for _,s in self.resources])
        self.energy=config.tx_power_w*self.toa
        self.capacity=np.minimum(config.packet_budget,np.floor(config.max_load*config.period_s/self.toa)).astype(int)
        self.capacity[self.toa/config.period_s>config.duty_cycle]=0
        self.weights=np.asarray(weights if weights is not None else [1.],dtype=float)
        self.min_sfs=np.asarray(min_sfs if min_sfs is not None else [7]*len(self.weights))
        self.q=1-(1-config.gateway_reception)**config.gateways
    def pdr(self, r, n):
        return self.q*np.exp(-2*max(n-1,0)*self.toa[r]/self.config.period_s)
    def counts(self, allocation):
        return np.bincount(np.asarray(allocation)[np.asarray(allocation)>=0],minlength=len(self.resources))
    def feasible(self, i, r, counts):
        return r<0 or (self.resources[r][1]>=self.min_sfs[i] and counts[r]<self.capacity[r])
    def utility(self, i, r, n):
        return 0. if r<0 else float(self.weights[i]*self.pdr(r,n)-self.config.energy_coefficient*self.energy[r])
    def best_response(self, i, current, counts):
        counts=np.array(counts,dtype=int).copy()
        old=self.utility(i,current,int(counts[current])) if current>=0 else 0.
        if current>=0: counts[current]-=1
        best,best_u=current,old
        if old < -1e-10: best,best_u=-1,0.
        for r in range(len(self.resources)):
            if self.feasible(i,r,counts):
                u=self.utility(i,r,int(counts[r]+1))
                if u>best_u+1e-10: best,best_u=r,u
        return int(best),float(best_u-old)
    def potential(self, allocation):
        counts=self.counts(allocation)
        return float(sum(sum(self.pdr(r,k) for k in range(1,n+1)) for r,n in enumerate(counts))-sum(self.config.energy_coefficient*self.energy[r]/self.weights[i] for i,r in enumerate(allocation) if r>=0))
    def metrics(self, allocation):
        a=np.array(allocation,dtype=int); counts=self.counts(a)
        probs=np.array([self.pdr(r,counts[r]) if r>=0 else 0. for r in a])
        utility=np.array([self.utility(i,r,counts[r]) if r>=0 else 0. for i,r in enumerate(a)])
        energies=np.array([self.energy[r] if r>=0 else 0. for r in a])
        critical=self.weights>1
        expected=float(probs.sum())
        return dict(pdr=float(probs.mean()),pdr_critical=float(probs[critical].mean()) if critical.any() else None,
                    pdr_telemetry=float(probs[~critical].mean()) if (~critical).any() else None,
                    energy_per_received_j=float(energies.sum()/expected) if expected>0 else None,
                    utility_total=float(utility.sum()),jain_pdr=float(expected**2/(len(a)*np.square(probs).sum())) if np.square(probs).sum()>0 else None,
                    active=int((a>=0).sum()),max_load=float(np.max(counts*self.toa/self.config.period_s)),potential=self.potential(a))
    def verify_equilibrium(self, allocation):
        counts=self.counts(allocation)
        return max(self.best_response(i,int(r),counts)[1] for i,r in enumerate(allocation)) <= 1e-8
