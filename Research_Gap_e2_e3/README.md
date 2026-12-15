# SMA LoRaWAN — Étude de sensibilité E2 et E3

## Présentation

Ce dépôt regroupe le modèle multi-agent LoRaWAN et les campagnes complémentaires de validation du jeu de congestion :

- **E2 — Priorités applicatives** : influence de la proportion de capteurs critiques sur les allocations Nash et MILP.
- **E3 — Saturation** : influence du budget de capacité des ressources radio sur les performances et l'admission.

Les expériences reposent sur le modèle radio analytique et les stratégies de décision du projet de référence. Les simulations E2 et E3 disposent d'un script, de paramètres et d'un répertoire de sorties spécifiques.

## Organisation du dépôt

| Répertoire ou fichier | Rôle |
|---|---|
| `src/lorawan_sma/` | Modèle radio, agents, stratégies et exécution des simulations |
| `experiments/e2_e3/run_e2_e3.py` | Campagnes de variation des priorités et capacités |
| `knowledge/lorawan.owl` | Paramètres applicatifs et règles de couverture |
| `scripts/broker.py` | Broker MQTT local |
| `scripts/verify_baseline.py` | Contrôle des empreintes du code de référence |
| `baseline_archive/` | Résultats antérieurs et manifeste de référence |
| `tests/` | Tests unitaires |

## Environnement d'exécution

- Ubuntu 24.04 sous WSL2, ou environnement Linux compatible
- Python 3.12
- Dépendances déclarées dans `requirements.txt`
- Port TCP local `18883` disponible pour le broker MQTT

Installation depuis la racine du projet :

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Vérification du code de référence

```bash
python scripts/verify_baseline.py
PYTHONPATH=src python -m unittest discover -s tests -v
```

La première commande compare les empreintes SHA-256 aux fichiers listés dans `baseline_archive/SOURCE_HASHES.json`. La seconde exécute les tests unitaires.

## Exécution des expériences

**E2 — Variation du pourcentage de capteurs critiques**

```bash
python experiments/e2_e3/run_e2_e3.py \
  --experiment E2 \
  --sizes 100 \
  --seeds 11 \
  --fractions 0.1 0.2 \
  --strategies nash centralized
```

**E3 — Variation du budget de capacité**

```bash
python experiments/e2_e3/run_e2_e3.py \
  --experiment E3 \
  --sizes 100 \
  --seeds 11 \
  --budgets 32 16 8 \
  --strategies nash centralized
```

Après validation des essais de petite taille, la grille expérimentale peut être étendue : populations `100 500 1000`, graines `11 22 33 44 55`, fractions critiques E2 `0.1 0.2 0.3 0.4 0.5` et budgets E3 `32 16 8`.

## Résultats et traçabilité

Chaque campagne écrit ses sorties dans `experiments/e2_e3/results/E2/` ou `experiments/e2_e3/results/E3/` :

- `results.csv` : indicateurs par configuration et stratégie ;
- `raw/` : sorties détaillées de simulation ;
- `manifest.json` : paramètres d'exécution et empreintes du code ;
- `broker.log` : journal du broker lorsque celui-ci est lancé par le script.


## Périmètre scientifique

- Les poids applicatifs restent `1` (télémétrie) et `5` (alarme), conformément aux hypothèses du modèle MILP.
- La couverture est homogène dans la formulation agrégée de l'optimisation MILP.
- E3 fait varier un **budget analytique de capacité** ; il ne constitue pas une évaluation directe de la réglementation radio.
- La réception est modélisée analytiquement ; le transport des messages inter-agents utilise MQTT.
- Les résultats conservés dans `baseline_archive/` proviennent des campagnes antérieures et ne doivent pas être attribués à E2 ou E3.
