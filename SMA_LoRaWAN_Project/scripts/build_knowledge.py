
from pathlib import Path
from owlready2 import get_ontology, Thing, DataProperty

# ============================================================
# 1. PROJECT PATH
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

knowledge_dir = ROOT / "knowledge"
knowledge_dir.mkdir(parents=True, exist_ok=True)

output_file = knowledge_dir / "lorawan.owl"


# ============================================================
# 2. CREATE ONTOLOGY
# ============================================================

ontology = get_ontology(
    "https://example.org/lorawan-project.owl"
)


# ============================================================
# 3. DEFINE CLASSES AND DATA PROPERTIES
# ============================================================

with ontology:

    class Application(Thing):
        pass

    class CriticalApplication(Application):
        pass

    class Regulation(Thing):
        pass

    class CoverageRule(Thing):
        pass

    class criticality(DataProperty):
        domain = [Application]
        range = [float]

    class maximumDutyCycle(DataProperty):
        domain = [Regulation]
        range = [float]

    class minimumSF(DataProperty):
        domain = [CoverageRule]
        range = [int]


    # ========================================================
    # 4. CREATE INDIVIDUALS
    # ========================================================

    alarm = CriticalApplication("alarm")
    alarm.criticality = [5.0]

    telemetry = Application("telemetry")
    telemetry.criticality = [1.0]

    budget = Regulation("EU868ProjectBudget")
    budget.maximumDutyCycle = [0.01]

    coverage = CoverageRule("HomogeneousCell")
    coverage.minimumSF = [7]


# ============================================================
# 5. SAVE ONTOLOGY
# ============================================================

ontology.save(
    file=str(output_file),
    format="rdfxml",
)

print("Ontology successfully generated:")
print(output_file)
