# Spectrum and Duty-Cycle Sharing in Dense LoRaWAN Networks
## Utility-Based End Devices and Congestion Games

Projet réalisé dans le cadre du module **Multi-Agent Systems Applied to IoT** — Master MSID, Semestre 3.

## 1. Présentation du projet

Ce projet étudie le partage des ressources radio dans les réseaux LoRaWAN denses à l’aide d’un système multi-agents (SMA). Chaque terminal choisit une configuration radio, composée d’un canal et d’un spreading factor (SF), ou reporte sa transmission lorsque les contraintes ne permettent pas une allocation.

Le modèle repose sur des fonctions d’utilité qui prennent en compte la qualité de réception, la priorité de l’application et le coût énergétique. Les agents utilisent une base de connaissances OWL et communiquent à travers un broker MQTT réel.

La réception radio reste représentée par un modèle analytique simplifié. Les résultats sont issus de simulations et ne constituent pas des mesures radio sur un réseau LoRaWAN réel.

## 2. Équipe du projet

| Nom | Adresse e-mail |
|---|---|
| Manal TIREKT | tirektbsnmanal@gmail.com |
| Yasmine RIDOUANE | ridouane.yasmine83@gmail.com |
| Imad MRABET | imad.mrabet94@gmail.com |

**Établissement :** Faculté des Sciences de Rabat  
**Formation :** Master MSID — Semestre 3  
**Encadrant :** Dr. BADR EL KHALYLY

## 3. Architecture du projet

Le dépôt est organisé autour de plusieurs composants regroupant l'implémentation du projet SMA LoRaWAN, les campagnes expérimentales complémentaires et les documents scientifiques associés.

| Répertoire ou fichier | Rôle |
|---|---|
| `Article/` | Article scientifique au format IEEE, sources LaTeX et références bibliographiques. |
| `les diagrams/` | Diagrammes de conception et de modélisation du système. |
| `LoRaWAN_SMA/` | Première implémentation du projet SMA LoRaWAN et ses ressources associées. |
| `SMA_LoRaWAN_Project/` | Projet principal : implémentation des agents, modèle radio, stratégies de décision, communication MQTT et environnement de simulation. |
| `SMA_LoRaWAN_Project/src/` | Code source du modèle multi-agent, des agents et des stratégies. |
| `SMA_LoRaWAN_Project/broker/` | Composants liés au broker de communication. |
| `SMA_LoRaWAN_Project/configs/` | Fichiers de configuration du projet. |
| `SMA_LoRaWAN_Project/knowledge/` | Ontologie OWL et ressources de la base de connaissances. |
| `SMA_LoRaWAN_Project/scripts/` | Scripts d'exécution, de génération et de vérification. |
| `SMA_LoRaWAN_Project/tests/` | Tests unitaires et vérification du fonctionnement du modèle. |
| `SMA_LoRaWAN_Project/results/` | Résultats des simulations, métriques, traces et figures générées. |
| `SMA_LoRaWAN_Project/requirements.txt` | Dépendances Python du projet principal. |
| `SMA_LoRaWAN_Project/compose.yaml` | Configuration Docker Compose pour les services associés au projet. |
| `Research_Gap_e2_e3/` | Campagnes expérimentales complémentaires consacrées à l'étude de sensibilité E2 et E3. |
| `Research_Gap_e2_e3/src/lorawan_sma/` | Modèle radio, agents, stratégies et exécution des simulations. |
| `Research_Gap_e2_e3/experiments/e2_e3/` | Scripts et paramètres des expériences E2 et E3. |
| `Research_Gap_e2_e3/knowledge/` | Ontologie OWL contenant les paramètres applicatifs et les règles de couverture. |
| `Research_Gap_e2_e3/scripts/` | Scripts du broker MQTT et de vérification du code de référence. |
| `Research_Gap_e2_e3/baseline_archive/` | Archives des résultats antérieurs et manifeste de référence. |
| `Research_Gap_e2_e3/tests/` | Tests unitaires du modèle. |
| `Research_Gap_e2_e3/requirements.txt` | Dépendances Python nécessaires aux campagnes expérimentales. |
| `README.md` | Documentation générale et présentation de l'organisation du dépôt. |

### Campagnes expérimentales complémentaires : E2 et E3

Le répertoire `Research_Gap_e2_e3/` regroupe deux études complémentaires :

- **E2 — Priorités applicatives :** étude de l'influence de la proportion de capteurs critiques sur les allocations des stratégies Nash et MILP (Centralized).
- **E3 — Saturation :** étude de l'influence du budget de capacité des ressources radio sur les performances et l'admission des capteurs.

Ces expériences reposent sur le modèle radio analytique et les stratégies de décision du projet de référence. Chaque campagne dispose de ses propres paramètres, scripts d'exécution et répertoires de résultats.

Les résultats sont organisés séparément pour E2 et E3 et comprennent notamment les indicateurs expérimentaux (`results.csv`), les sorties détaillées (`raw/`), les paramètres d'exécution (`manifest.json`) et les journaux du broker MQTT (`broker.log`).

Les expériences utilisent Python 3.12 et peuvent être exécutées dans un environnement Linux compatible, notamment Ubuntu 24.04 sous WSL2.

## 4. Prérequis

- Python 3.12
- pip
- Docker Desktop et Docker Compose (uniquement pour la méthode avec Mosquitto)
- Visual Studio Code ou un autre éditeur Python

Les bibliothèques nécessaires sont indiquées dans `requirements.txt`.

## 5. Installation

### Sous Windows

Ouvrir un terminal PowerShell à la racine du projet, puis exécuter :

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Si l’activation de l’environnement virtuel est bloquée, utiliser directement :

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Sous Linux / macOS

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## 6. Exécution du simulateur

Deux méthodes sont disponibles pour exécuter les expériences avec un broker MQTT.

### Méthode A — Broker AMQTT intégré

Le script `execute_suite.py` démarre automatiquement un broker AMQTT sur `127.0.0.1:18883`, exécute les expériences puis arrête le broker.

Exemple pour exécuter le scénario Nash avec 100 terminaux :

```bash
python scripts/execute_suite.py --sizes 100 --seeds 11 --scenarios nash --output results/demo
```

Pour comparer les quatre politiques, retirer l'option `--scenarios nash` :

```bash
python scripts/execute_suite.py --sizes 100 --seeds 11 --output results/demo
```

Ne pas démarrer un autre broker sur le même port pendant cette exécution.

### Méthode B — Broker Mosquitto avec Docker

Démarrer le broker :

```bash
docker compose up -d broker
```

Lancer les expériences :

```bash
python scripts/run_experiments.py --sizes 100 --seeds 11 --output results/demo
```

Arrêter le broker :

```bash
docker compose down
```

Le broker de laboratoire est exposé sur l’interface locale. Le profil de test utilise une connexion anonyme ; les configurations TLS et ACL constituent des exemples de sécurisation et ne sont pas activées par défaut.

## 7. Les quatre politiques étudiées

Le simulateur compare quatre politiques d’allocation :

1. **Selfish Uncoordinated** : chaque terminal choisit une ressource sans tenir compte de la congestion globale.
2. **Nash Equilibrium** : les terminaux améliorent successivement leurs décisions par meilleures réponses, en respectant les contraintes de faisabilité.
3. **Distributed Consensus** : les passerelles échangent des informations de charge à travers un mécanisme de consensus distribué, puis les terminaux adaptent leurs décisions.
4. **Centralized Social Optimum** : un optimiseur centralisé recherche une allocation maximisant l’utilité sociale totale.

Les politiques sont comparées avec les mêmes paramètres expérimentaux afin de permettre une comparaison cohérente.

## 8. Reproduction des expériences

### Campagne principale

La commande suivante lance les expériences pour 100, 500 et 1 000 terminaux, avec cinq graines aléatoires et les quatre politiques :

```bash
python scripts/execute_suite.py --sizes 100 500 1000 --seeds 11 22 33 44 55
```

Cette campagne correspond à 60 exécutions : trois tailles de réseau, cinq graines et quatre politiques.

### Expérience de panne d'une passerelle

La commande suivante exécute cinq expériences de panne dans le scénario de consensus :

```bash
python scripts/execute_suite.py --sizes 500 --seeds 11 22 33 44 55 --scenarios consensus --failure --output results/failure
```

La passerelle 1 perd sa connexion TCP au deuxième tour. Le broker MQTT publie alors son message Last Will and Testament (LWT), ce qui permet aux autres passerelles de relancer le consensus avec une nouvelle répartition des observations.

### Génération des figures et vérification des résultats

```bash
python scripts/generate_figures.py
python scripts/check_results.py
```

Les figures et les tableaux sont générés à partir des fichiers de résultats. Les traces `mqtt.jsonl` permettent de suivre les échanges MQTT, tandis que `validation.json` regroupe les contrôles enregistrés.

## 9. Exécution des tests unitaires

Les tests unitaires se trouvent dans le dossier `tests/`. Le fichier présent est :

```text
tests/test_model.py
```

Pour les exécuter sous Windows avec PowerShell :

```powershell
$env:PYTHONPATH="src"
python -m unittest discover -s tests -v
```

Sous Linux / macOS :

```bash
export PYTHONPATH=src
python -m unittest discover -s tests -v
```

Les tests vérifient notamment :

- le calcul de la durée de transmission (airtime) ;
- les contraintes de duty cycle et de couverture ;
- la capacité des ressources ;
- l'identité entre les variations d'utilité et de potentiel pondéré ;
- la comparaison entre l'optimum exact et l'énumération sur une petite instance ;
- les requêtes effectuées sur l'ontologie OWL ;
- le calcul de l'indice d'équité de Jain.

## 10. Métriques d'évaluation

Les performances des différentes politiques sont évaluées à l'aide des indicateurs suivants :

| Métrique | Description |
|---|---|
| Global PDR | Taux moyen de réception sur l'ensemble des terminaux |
| Critical PDR | Taux de réception des messages critiques |
| Telemetry PDR | Taux de réception des messages de télémétrie |
| Energy per Received Packet | Énergie de transmission attendue par paquet reçu |
| Consensus Iterations | Nombre d'itérations nécessaires au consensus |
| Price of Anarchy | Mesure de l'écart entre l'équilibre et l'optimum social |
| Jain's Fairness Index | Mesure de l'équité des taux de réception |

Le ratio observé entre l'optimum et un équilibre trouvé dans les grandes instances ne doit pas être confondu avec le pire cas du Price of Anarchy. Ce dernier est calculé par énumération uniquement sur des instances réduites.

## 11. Hypothèses et limites du modèle

Les résultats doivent être interprétés en tenant compte des hypothèses suivantes :

- Le modèle de réception radio est analytique et simplifié ; il ne constitue pas une simulation physique calibrée.
- La couverture est supposée homogène dans les expériences principales.
- Les spreading factors sont considérés comme orthogonaux dans le modèle de collision utilisé.
- Le budget de duty cycle de 1 % est une contrainte imposée par le projet et ne représente pas à lui seul l'ensemble de la réglementation EU868.
- La capacité administrative est limitée à 32 paquets par ressource et par période.
- La puissance électrique de transmission utilisée est illustrative.
- Les observations des terminaux sont synthétiques.
- L'énergie calculée concerne la transmission et n'inclut pas l'écoute ni les messages de coordination.
- Le mécanisme testé pour les pannes traite la déconnexion d'une passerelle ; il ne garantit pas la tolérance aux comportements byzantins ou aux entrées malveillantes.

Le système constitue donc un prototype de recherche basé sur un modèle analytique, et non un outil de certification ou de prédiction des performances d'un déploiement LoRaWAN réel.

## 12. Livrables du projet

Le projet comprend :

- l'article scientifique en anglais au format IEEE et ses sources LaTeX ;
- le dossier de conception et les diagrammes UML ;
- la spécification MQTT et le schéma JSON des messages ;
- le simulateur Python et ses scripts d'expérimentation ;
- l'ontologie OWL documentée ;
- les résultats, les traces et les figures générées ;
- les tests unitaires ;
- les supports de présentation orale.

## 13. Accès au dépôt du projet

Le lien GitHub ou Google Drive sera ajouté après la création du dépôt et la vérification des droits d'accès de l'enseignant.

