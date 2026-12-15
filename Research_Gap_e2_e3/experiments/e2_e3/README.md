# Campagnes expérimentales E2 et E3

## Objectifs

**E2 — Sensibilité aux priorités :** comparer la stabilité individuelle (Nash) et le bien-être collectif maximal (MILP) pour différentes fractions de capteurs critiques.

**E3 — Sensibilité à la saturation :** étudier les allocations et les performances lorsque le budget de capacité par ressource diminue.

## Exécution

Les commandes de lancement, les dépendances et les paramètres de référence sont documentés dans le `README.md` à la racine du dépôt.

Le script `run_e2_e3.py` utilise les composants de `src/lorawan_sma/` sans les modifier. Les résultats sont enregistrés dans le sous-dossier `results/`, exclu de Git par défaut.

## Variables mesurées

PDR global, PDR par classe applicative, nombre de capteurs admis, utilité totale, indice d'équité de Jain, énergie analytique, itérations et publications MQTT du client principal.

Les résultats doivent être vérifiés avant leur intégration à l'analyse scientifique.
