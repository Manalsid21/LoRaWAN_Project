# Spécification MQTT et messages JSON — SMA LoRaWAN

**Projet :** Spectrum and Duty-Cycle Sharing in Dense LoRaWAN Networks: Utility-Based End Devices and Congestion Games  

**Sources examinées :** `src/lorawan_sma/messaging.py`, `src/lorawan_sma/agents.py`, `src/lorawan_sma/runtime.py`, `src/lorawan_sma/knowledge.py` de l'archive du projet, ainsi que le tableau MQTT de l'article.  
**Portée :** protocole de contrôle logiciel de la simulation. Il ne s'agit **pas** d'une implémentation de trames LoRaWAN sur liaison radio physique.

## 1. Architecture et transport

- **Transport testé :** MQTT 3.1.1 via un véritable broker local et `paho-mqtt` ; broker AMQTT pour les essais, configuration Mosquitto fournie pour la reproduction.
- **Espace de noms :** chaque exécution isole les messages sous `study/{run}/` (tous les topics du tableau ci-dessous sont des chemins **relatifs** à ce préfixe).
- **Sessions :** les passerelles disposent de sessions MQTT individuelles afin de recevoir leur LWT ; plusieurs autres agents logiques peuvent partager une même session. Cela ne simule pas 1 000 sessions MQTT indépendantes.
- **Abonnement :** `study/{run}/#` ; exemples de filtres plus ciblés : `study/{run}/lora/consensus/estimate/+` et `study/{run}/gateway/+/mix`.
- **QoS :** QoS 1 (`at least once`) pour les topics ci-dessous. Des livraisons en double sont possibles ; les commandes utilisent une affectation absolue de ressource, ce qui rend leur application répétée idempotente si elle n'entraîne pas d'autres effets de bord.
- **Séparation fonctionnelle :** MQTT transporte observations, demandes, propositions, estimations, commandes et accusés de réception entre composants logiciels. Les probabilités de réception LoRa sont calculées par le modèle analytique et ne sont pas des mesures radio.

## 2. Catalogue des topics

`{i}` : identifiant de terminal ; `{g}` : identifiant de passerelle ; `{app}` : application (`alarm` ou `telemetry`) ; `{id}` : identifiant de client MQTT.

| Topic relatif à `study/{run}/` | Émetteur → destinataire | Usage et champs principaux dans `value` | QoS | Retained |
|---|---|---|:---:|:---:|
| `application/{app}/device/{i}/event/up` | Sensor → EndDeviceAgent | Observation synthétique : `value`, `unit` | 1 | Non |
| `device/{i}/decide` | NetworkServer/Runtime → EndDeviceAgent | Demande de décision : `counts` (vecteur), `current` (ressource ou `-1`) | 1 | Non |
| `device/{i}/command/down` | NetworkServerAgent → Actuator | Affectation demandée : `resource` (entier ; `-1` = différer) | 1 | Non |
| `device/{i}/state` | Actuator → NetworkServer/Runtime | État appliqué : `resource` ; `kind="ack"`, `correlation` de la commande | 1 | **Oui** |
| `application/{app}/policy` | ApplicationAgent → autres composants | Paramètres issus de l'OWL : `weight`, `duty_cycle`, `minimum_sf` | 1 | **Oui** |
| `gateway/{g}/init` | Coordonnateur → GatewayAgent | Initialisation : `members`, `local_allocations`, `epoch` | 1 | Non |
| `gateway/{g}/mix` | Coordonnateur → GatewayAgent | Itération : `epoch`, `iteration` | 1 | Non |
| `lora/consensus/estimate/{g}` | GatewayAgent → membres du consensus | `gateway`, `epoch`, `iteration`, `estimate` (vecteur) | 1 | Non |
| `lora/consensus/0/choice/{i}` | NetworkServerAgent → observateurs | Décision validée et appliquée : `resource` | 1 | Non |
| `sma/agent/{id}/statut` | Client MQTT / Broker LWT → abonnés | État `"online"` / `"offline"` ; `kind="lwt"` pour LWT | 1 | **Oui** |
| `rpc/reply` | Agents/Actuator → client à l'origine de la requête | Réponse corrélée : `correlation`, `kind="response"` et `value` propre à l'échange | 1 | Non |

**Note importante :** les contenus précis de `value` dépendent de l'opération. `device/{i}/state` contient l'accusé d'application côté actuator ; `rpc/reply` sert aux autres réponses request/reply. Le code permet également de mettre `kind="ack"` sur le topic d'état.

## 3. Enveloppe commune des messages JSON

Lorsqu'un message est créé par la classe `Message` de `messaging.py`, `to_dict()` produit les champs suivants :

| Champ | Type | Rôle | Exemple |
|---|---|---|---|
| `schema_version` | chaîne | Version déclarée de l'enveloppe | `"1.0"` |
| `message_id` | chaîne | Identifiant UUID du message | `"3f5b23bf-4a9b-4de7-bf35-73c9eae8d12b"` |
| `ts` | chaîne (date ISO 8601) | Horodatage UTC | `"2026-12-17T10:00:00+00:00"` |
| `source` | chaîne | Producteur logique du message | `"network-server"` |
| `value` | type JSON variable | Donnée métier : objet, vecteur ou état | `{"resource": 7}` |
| `unit` | chaîne | Unité ou mention de convention ; par défaut `"1"` | `"1"` |
| `cycle` | chaîne | Identifiant du cycle ; par défaut `"0"` | `"0"` |
| `kind` | chaîne | Nature du message | `"request"`, `"response"`, `"ack"`, `"state"`, `"lwt"` |
| `correlation` | chaîne, facultative | UUID associé à une interaction request/reply ou commande/ack | `"d4d32620-ddf6-4a27-9871-ed4352be7d8c"` |

Le fichier joint [`mqtt_message_schema.json`](mqtt_message_schema.json) fournit un schéma JSON documentant **l'enveloppe commune** produite par `Message.to_dict()`. **Ce schéma est une pièce de conception proposée** : les sources examinées n'établissent pas qu'un validateur JSON Schema l'applique à la réception. De plus, `MqttClient.publish()` accepte aussi directement un dictionnaire, potentiellement sans tous les champs d'enveloppe ; le schéma ne couvre donc pas arbitrairement tous ces cas.

### 3.1 Exemple : commande de configuration

Topic : `study/demo/device/12/command/down` (QoS 1 ; non retained).

```json
{
  "source": "network-server",
  "value": {"resource": 7},
  "unit": "1",
  "cycle": "0",
  "kind": "request",
  "ts": "2026-12-17T10:00:00+00:00",
  "message_id": "3f5b23bf-4a9b-4de7-bf35-73c9eae8d12b",
  "schema_version": "1.0",
  "correlation": "d4d32620-ddf6-4a27-9871-ed4352be7d8c"
}
```

### 3.2 Exemple : état appliqué et accusé de réception

Topic : `study/demo/device/12/state` (QoS 1 ; **retained**).

```json
{
  "source": "actuator-12",
  "value": {"resource": 7},
  "unit": "1",
  "cycle": "0",
  "kind": "ack",
  "ts": "2026-12-17T10:00:01+00:00",
  "message_id": "1e030bb1-45c8-48d4-b121-d6f75e981ac4",
  "schema_version": "1.0",
  "correlation": "d4d32620-ddf6-4a27-9871-ed4352be7d8c"
}
```

La ressource appliquée et `correlation` doivent correspondre à la commande pour que le serveur valide le commit.

### 3.3 Exemple : annonce d'estimation de passerelle

Topic : `study/demo/lora/consensus/estimate/1` (QoS 1 ; non retained).

```json
{
  "source": "1",
  "value": {
    "gateway": 1,
    "epoch": 3,
    "iteration": 2,
    "estimate": [2.5, 1.0, 0.5]
  },
  "unit": "1",
  "cycle": "0",
  "kind": "state",
  "ts": "2026-12-17T10:00:02+00:00",
  "message_id": "9b2bf2cd-5938-47ea-9740-bac78c43b7a4",
  "schema_version": "1.0"
}
```

Le tableau `estimate` a normalement une entrée par ressource canal/SF. Les trois valeurs ci-dessus sont un **exemple abrégé de présentation**, pas un vecteur complet du modèle à 18 ressources.

## 4. Séquences d'échanges

### 4.1 Cycle nominal

1. **Sensor** émet une observation synthétique sur `application/{app}/device/{i}/event/up` ; le terminal met son état à jour et répond par `rpc/reply` (`observed`, `weight`).
2. **ApplicationAgent** publie la politique OWL retenue sur `application/{app}/policy`. L'agent consulte l'ontologie localement : le broker ne réalise pas l'inférence OWL.
3. **GatewayAgent** reçoit `gateway/{g}/init`, initialise le comptage local, puis publie `lora/consensus/estimate/{g}`. Pour chaque itération, `gateway/{g}/mix` déclenche la combinaison avec l'estimation précédente du voisin, et une nouvelle estimation est publiée. Les réponses synchrones utilisent `rpc/reply`.
4. **NetworkServer/Runtime** sollicite `device/{i}/decide` avec les charges courantes et l'allocation précédente ; l'agent propose un `choice` et un `gain` via `rpc/reply`.
5. Le serveur **revalide les contraintes de capacité** avant `device/{i}/command/down`. L'actuator affecte la ressource et publie `device/{i}/state` avec l'accusé corrélé.
6. **Après réception et vérification de l'accusé**, le serveur met à jour l'allocation, puis publie `lora/consensus/0/choice/{i}`.

La proposition d'un terminal et l'estimation d'une passerelle sont distribuées ; l'admission finale reste **sérialisée par le serveur réseau**.

### 4.2 Panne d'une passerelle

1. Chaque session passerelle enregistre un **Last Will retained** sur `sma/agent/{id}/statut` indiquant `offline` (QoS 1) ; l'état `online` est publié après connexion.
2. Lors du test, la socket TCP de la passerelle 1 est interrompue **sans** MQTT `DISCONNECT`. Le broker publie son LWT `offline`.
3. Le serveur détecte cet état, retire la passerelle, redistribue les observations, actualise le nombre de passerelles pris en compte dans le modèle de réception analytique et démarre une **nouvelle epoch** de consensus.
4. Les passerelles restantes recommencent les échanges jusqu'au critère d'arrêt ; les allocations antérieures restent soumises aux validations de faisabilité.

Le test documente une **panne de type crash avec reprise**. Il ne valide ni partitions permanentes ni tolérance byzantine.

## 5. Sécurité, garanties et limites

- **QoS 1 :** livraison au moins une fois, non exactement une fois. L'affectation absolue `resource` limite les effets des duplications lorsqu'elle reste sans effets de bord.
- **Retained :** utilisé pour l'état de l'actuator, la politique applicative et l'état de présence ; **pas** pour les commandes d'affectation ou les itérations de consensus.
- **Corrélation :** un UUID relie une demande à sa réponse ; le serveur ne valide une configuration qu'après accusé conforme.
- **Epoch / iteration :** distinguent les tours de consensus pour limiter l'emploi d'estimations obsolètes.
- **Environnement testé :** broker local en configuration de laboratoire (connexion anonyme). Des exemples TLS/ACL peuvent être fournis mais **leur activation et validation ne sont pas démontrées** dans les expériences citées.
- **Non couvert :** authentification renforcée, anti-rejeu complet, rapports malveillants/byzantins, contraintes radio physiques réalistes, performances réseau à grande distance.

## 6. Vérification et reproduction

- Lire les sources des messages dans `SMA_LoRaWAN_Project/src/lorawan_sma/` : `messaging.py`, `agents.py`, `runtime.py`, `knowledge.py`.
- Lire `SMA_LoRaWAN_Project/broker/` pour les fichiers de configuration du broker.
- Inspecter les traces `mqtt.jsonl` des expériences et les tests de cohérence fournis dans le projet.
- Exécuter les scripts selon le **README principal** du dépôt.


