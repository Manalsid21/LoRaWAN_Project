# Base de connaissances OWL

`lorawan.owl` est une ontologie RDF/XML chargée et interrogée avec Owlready2.

Classes : Application, CriticalApplication (sous-classe), Regulation et CoverageRule.
Individus : alarm (criticality=5), telemetry (criticality=1), EU868ProjectBudget (maximumDutyCycle=0.01), HomogeneousCell (minimumSF=7).

`KnowledgeBase.query(application, minimum_sf)` renvoie la criticité, le budget de duty cycle et la couverture minimale. Les agents EndDeviceAgent et ApplicationAgent interrogent cette base. Aucun raisonneur DL externe ni inférence OWL complexe n'est revendiqué. Le programme lit des assertions explicites.

Le plafond 1 % vient de la consigne du projet. Il est appliqué à chaque terminal sur la période, quel que soit son canal. Les réglementations EU863-870 dépendent notamment de la sous-bande et du pays : ce fichier ne constitue pas une expertise réglementaire.

La cellule principale est volontairement homogène : tous les terminaux ont SF_min=7. L'optimiseur exact agrégé l'exige. Les tests vérifient aussi des restrictions de couverture individuelles et l'interdiction des SF qui dépassent le duty cycle.

Pour reconstruire le fichier : `python scripts/build_knowledge.py`.
