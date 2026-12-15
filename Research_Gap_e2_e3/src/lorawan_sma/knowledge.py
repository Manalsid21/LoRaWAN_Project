from pathlib import Path
from owlready2 import get_ontology

class KnowledgeBase:
    def __init__(self, path):
        self.path=Path(path).resolve()
        self.ontology=get_ontology(self.path.as_uri()).load()
    def query(self, application, minimum_sf=None):
        entity=self.ontology.search_one(iri='*#'+application)
        if entity is None: raise ValueError('Unknown application: '+application)
        budget=self.ontology.search_one(iri='*#EU868ProjectBudget')
        coverage=self.ontology.search_one(iri='*#HomogeneousCell')
        sf=max(int(coverage.minimumSF[0]),int(minimum_sf or 0))
        return {'weight':float(entity.criticality[0]),'duty_cycle':float(budget.maximumDutyCycle[0]),'minimum_sf':sf}
