import itertools,unittest,tempfile
from dataclasses import replace
from pathlib import Path
import numpy as np
from lorawan_sma.radio import Config,Game,airtime
from lorawan_sma.knowledge import KnowledgeBase
from lorawan_sma.strategies import CentralizedOptimum,enumerate_small_game

class ModelTests(unittest.TestCase):
 def test_airtime_reference_values(self):
  self.assertAlmostEqual(airtime(7,20),0.056576,places=6)
  self.assertAlmostEqual(airtime(12,20),1.318912,places=6)
  self.assertTrue(all(airtime(s+1)>airtime(s) for s in range(7,12)))
 def test_duty_and_coverage_constraints(self):
  g=Game(replace(Config(),period_s=10),[1],[12])
  self.assertFalse(any(g.feasible(0,r,np.zeros(len(g.resources),int)) for r in range(len(g.resources))))
  self.assertEqual(g.best_response(0,-1,np.zeros(len(g.resources),int)),(-1,0.))
 def test_capacity(self):
  g=Game(replace(Config(),channels=1,sf_max=7,packet_budget=1),[1,1],[7,7]);self.assertFalse(g.feasible(1,0,np.array([1])))
 def test_weighted_potential_identity(self):
  g=Game(replace(Config(),channels=2,sf_max=8),[5,1,1],[7,7,7]);a=[0,0,1]
  for i in range(3):
   for r in range(-1,4):
    b=a.copy();b[i]=r;ca=g.counts(a);cb=g.counts(b)
    delta=g.utility(i,r,int(cb[r]) if r>=0 else 0)-g.utility(i,a[i],int(ca[a[i]]))
    self.assertAlmostEqual(delta,g.weights[i]*(g.potential(b)-g.potential(a)),places=10)
 def test_exact_optimum_matches_enumeration(self):
  g=Game(replace(Config(),channels=2,sf_max=8,packet_budget=2),[5,1,1,1],[7]*4)
  exact=enumerate_small_game(g)
  with tempfile.TemporaryDirectory() as d:result=CentralizedOptimum(d).solve(g)
  self.assertAlmostEqual(exact['social_optimum'],result['optimal_utility'],places=8)
  self.assertEqual(result['optimality_gap'],0.)
 def test_ontology_queries(self):
  kb=KnowledgeBase(Path(__file__).resolve().parents[1]/'knowledge'/'lorawan.owl')
  self.assertEqual(kb.query('alarm')['weight'],5)
  self.assertEqual(kb.query('telemetry')['weight'],1)
  self.assertEqual(kb.query('alarm')['duty_cycle'],0.01)
  self.assertEqual(kb.query('alarm',11)['minimum_sf'],11)
 def test_jain_nonnegative_shares(self):
  g=Game(replace(Config(),channels=2,sf_max=7),[5,1],[7,7])
  self.assertAlmostEqual(g.metrics([0,1])['jain_pdr'],1)
  self.assertAlmostEqual(g.metrics([0,-1])['jain_pdr'],.5)
if __name__=='__main__':unittest.main(verbosity=2)
