# Évaluation du classifieur de risque de maintenance

*Fichier généré par `training/train.py` : ne pas modifier à la main.*

## Protocole

| | Entraînement | Test |
|---|---|---|
| Dates T (caractéristiques calculées avant T) | 2023-11-28 et 2024-11-27 | 2025-11-27 |
| Fenêtres d'étiquetage | jusqu'au 2024-11-27 et 2025-11-27 | jusqu'au 2026-11-27 |
| Instantanés paquet | 29542 | 15703 |
| high / medium / low | 8280 / 7031 / 14231 | 4425 / 3787 / 7491 |
| Paquets avec signaux GitHub historiques | 29542 | 15703 |
| Paquets avec signaux d'issues historiques | 29542 | 15703 |
| Paquets avec PR fusionnées historiques | 29542 | 15703 |
| Paquets avec taux de versions après PR | 29542 | 15703 |
| Lignes écartées (résultat futur incomplet) | 2587 | 1474 |

Le test porte sur un futur que le modèle n'a pas vu : toutes les étiquettes d'entraînement sont connues avant la date T du test.
Les hyperparamètres de XGBoost sont réglés par validation croisée stratifiée (5 plis), groupée par paquet afin que les instantanés d'un même paquet restent dans le même pli.

**Étiquette (activité de maintenance observée dans les 12 mois suivant T) :** `low` = maintenance publiée soutenue (au moins 2 versions, ou 1 version et au moins 12 commits ou 3 issues clôturées) ; `medium` = activité du dépôt sans nouvelle version, ou une seule version sans activité soutenue du dépôt ; `high` = aucune version, commit ou issue clôturée, ou transition datée vers déprécié/archivé. Ainsi, des commits seuls sans version restent `medium`, même si leur nombre est élevé. L'état actuel n'est jamais réutilisé comme événement historique. Les lignes sans observations futures complètes de commits et issues sont exclues.

## Résultats sur le jeu de test (tous les paquets)

| Modèle | F1 macro | IC 95 % | Exactitude | F1 low | F1 medium | F1 high |
|---|---|---|---|---|---|---|
| Classe majoritaire | 0.215 | [0.213 ; 0.218] | 0.477 | 0.646 | 0.000 | 0.000 |
| Règle simple (jours sans version) | 0.587 | [0.580 ; 0.594] | 0.685 | 0.840 | 0.234 | 0.687 |
| Régression logistique | 0.723 | [0.716 ; 0.730] | 0.745 | 0.820 | 0.567 | 0.783 |
| XGBoost | 0.745 | [0.738 ; 0.751] | 0.766 | 0.845 | 0.594 | 0.795 |

Différence XGBoost − règle simple (F1 macro) : IC 95 % bootstrap [+0.149 ; +0.166].
Différence XGBoost − régression logistique : [+0.017 ; +0.026] : XGBoost est meilleur.

## Résultats sur les paquets encore actifs à la date T (8205 paquets, au moins 1 version sur les 12 mois précédents)

C'est le cas le plus utile : prédire si un paquet actif va s'arrêter. La règle « jours sans version » y est moins informative.

| Modèle | F1 macro | IC 95 % | Exactitude | F1 low | F1 medium | F1 high |
|---|---|---|---|---|---|---|
| Classe majoritaire | 0.297 | [0.295 ; 0.299] | 0.803 | 0.891 | 0.000 | 0.000 |
| Règle simple (jours sans version) | 0.297 | [0.295 ; 0.299] | 0.803 | 0.891 | 0.000 | 0.000 |
| Régression logistique | 0.563 | [0.546 ; 0.579] | 0.769 | 0.882 | 0.415 | 0.392 |
| XGBoost | 0.587 | [0.569 ; 0.602] | 0.804 | 0.905 | 0.479 | 0.375 |

Différence XGBoost − règle simple (F1 macro) : IC 95 % bootstrap [+0.272 ; +0.306].
(Sur ce sous-ensemble, la règle ne peut prédire que `low` puisque tous ces paquets ont publié il y a moins de 365 jours : la comparaison avec elle est donc peu exigeante.)
Différence XGBoost − régression logistique : [+0.008 ; +0.038] : XGBoost est meilleur.

## Matrice de confusion XGBoost (test, lignes = réel, colonnes = prédit : low, medium, high)

| | low | medium | high |
|---|---|---|---|
| **low** | 5757 | 1330 | 404 |
| **medium** | 340 | 2373 | 1074 |
| **high** | 30 | 501 | 3894 |

## Caractéristiques les plus influentes (moyenne des |valeurs SHAP|)

1. `days_since_last_commit` : 0.332
2. `days_since_last_release` : 0.297
3. `issues_opened_12m` : 0.247
4. `releases_12m` : 0.205
5. `commits_12m` : 0.186
6. `issues_opened_recent_6m` : 0.183

## Limites

- **« high » ne veut pas dire « dangereux » :** beaucoup de bibliothèques populaires sont terminées et stables (aucune nouvelle version ne signifie parfois « rien à corriger »). L'étiquette mesure l'absence de maintenance attendue, pas un défaut.
- **Signaux partiels :** cadence de publication et activité historique des commits/issues lorsque collectée. Les événements de statut ne sont connus qu'entre des snapshots datés; contributeurs historiques non collectés.
- **npm uniquement :** aucun jeu de données Maven n'a été collecté (Maven Central n'est pas accessible depuis l'environnement de développement). Appliquer le modèle à Maven est une extrapolation non validée.
- **Dépréciation :** le drapeau « déprécié » est l'état actuel ; sa date n'est pas connue.
- **Paquets populaires uniquement** (liste `npm-high-impact`) : les résultats ne s'appliquent pas forcément à de petits paquets.
