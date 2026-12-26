# Partie 7 — Mesures de performance avec k6

## Conditions et méthode

[Mesures et échantillons horodatés](evidence/part7-load.json). Environnement Docker Desktop local, 8 processeurs logiques et 8 224 632 832 octets (7,66 Gio) visibles par le moteur. Pas de quota individuel ajouté. Ces ressources sont partagées avec le générateur et les autres services de la machine. Les environnements de partie 5 sont restés en place. Aucun trafic de charge ne les cible.

L’image [Grafana k6](https://hub.docker.com/r/grafana/k6) a été récupérée sous `grafana/k6:1.4.2`, empreinte du manifeste `sha256:3656673de3f30424e8ebcfa46acd9558d83b6a43612d0f668ffeac953950c6c7`. La commande version donne `k6 v1.4.2+dirty (commit/5b725e8a6a-dirty, go1.25.3, linux/amd64)`. Les scripts sont montés en lecture seule dans ce conteneur. Aucun binaire k6 global nécessaire.

Une pile jetable a utilisé le même SHA `4a5b588620cb7618f67d3faa25f57cbdd49df7c6` et l’image `sha256:f3a198a1bbdcb415fd78aeb5e399b2e8068f4476d5b92c346ba5326935fe439f` pendant les comparaisons. PostgreSQL 17.6 avec six produits, Redis 7.4.2 avec AOF, cache de 900 s, broker dédié, Nginx 1.27.5, deux processus Gunicorn par web, concurrence Celery 2 par worker et visibilité de 300 s. Le générateur rejoint le réseau du projet et vise `http://nginx:8080`. La cible directe `http://web:8080` sert au diagnostic seulement. Les essais de panne sont séparés des mesures de charge.

### Objectifs fixés avant les essais

- Moins de 1 % de réponses HTTP inattendues et p95 sous 500 ms pour le catalogue. Le même seuil a été conservé pour le stress.
- P95 du seul POST de checkout inférieur à 1 000 ms, hors traitement asynchrone. Validation supplémentaire du contenu ou de la redirection à chaque étape.
- Une itération abandonnée faute de VU à débit imposé est comptée à part. Une réponse 302 attendue est un succès. Les seuils sont des cibles de laboratoire, sans valeur de SLA.

### Scénarios

Chaque lot est précédé de dix lectures du catalogue hors mesure. La sonde vérifie la présence du produit témoin. Les clients conservent leur session entre lectures. Smoke à 1 VU pendant 4 s, échauffement à 5 VU pendant 6 s, palier à 10 VU, rampe de 1 à 25 puis stress constant à 50. Les trois derniers lots durent 10 s chacun sans pause artificielle entre les itérations. Les durées effectives incluent la fin des itérations déjà démarrées.

Comparaison des réplicas dans l’ordre 1, 2, 3. Même worker, même base, même cache, même procédure de mise en température, 25 VU en boucle fermée et trois répétitions de 10 s par palier. Après chaque triplet, contrôle à 40 itérations demandées par seconde pendant 10 s, maximum 25 VU. L’ordre fixe, le partage de la machine et les fenêtres courtes limitent la généralisation des écarts.

## Résultats HTTP

Durées k6 en ms. La colonne perdus indique les itérations non démarrées, séparées des erreurs. Les lignes des parcours de commande agrègent leurs cinq appels HTTP. La latence du seul checkout figure ensuite séparément.

| Lot | VU | Total | Succès | Erreurs | Perdus | req/s | Moy. | Méd. | p90 | p95 | p99 | Max | Code k6 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| smoke | 1 | 492 | 492 | 0 | 0 | 122.83 | 7.71 | 6.91 | 10.9 | 13.63 | 17.65 | 25.11 | 0 |
| warmup | 5 | 933 | 933 | 0 | 0 | 155.01 | 31.41 | 24.04 | 58.35 | 79.15 | 119.67 | 138.18 | 0 |
| constant | 10 | 2114 | 2114 | 0 | 0 | 210.98 | 46.73 | 36.37 | 80.76 | 100.83 | 148.3 | 246.26 | 0 |
| ramp | 25 | 2117 | 2117 | 0 | 0 | 209.04 | 59.16 | 57.93 | 91.82 | 105.88 | 135.15 | 175.71 | 0 |
| stress | 50 | 2329 | 2329 | 0 | 0 | 226.43 | 216.97 | 165.94 | 380.3 | 439.34 | 510.13 | 558.17 | 0 |
| web 1 / 1 | 25 | 2547 | 2547 | 0 | 0 | 252.14 | 98.12 | 89.15 | 144.25 | 169.71 | 204.35 | 256.97 | 0 |
| web 1 / 2 | 25 | 2221 | 2221 | 0 | 0 | 220.63 | 112 | 98.84 | 176.43 | 197.91 | 242.21 | 276.74 | 0 |
| web 1 / 3 | 25 | 2223 | 2223 | 0 | 0 | 219.16 | 112.56 | 106.57 | 154.09 | 177.41 | 297.37 | 345.75 | 0 |
| 40/s · web 1 | 25 | 401 | 401 | 0 | 0 | 39.98 | 11.55 | 8.7 | 18.57 | 23.93 | 35.92 | 63.69 | 0 |
| web 2 / 1 | 25 | 3412 | 3412 | 0 | 0 | 338.4 | 72.85 | 59.86 | 140.82 | 159.21 | 210.39 | 266.18 | 0 |
| web 2 / 2 | 25 | 3620 | 3620 | 0 | 0 | 350.85 | 69.52 | 51.65 | 102.88 | 186.41 | 355.31 | 588.45 | 0 |
| web 2 / 3 | 25 | 3399 | 3399 | 0 | 0 | 333.41 | 73.53 | 61.37 | 132.62 | 164.74 | 256.38 | 327.6 | 0 |
| 40/s · web 2 | 25 | 401 | 401 | 0 | 0 | 40.02 | 14.74 | 14.39 | 22.02 | 26.63 | 36.08 | 50.54 | 0 |
| web 3 / 1 | 25 | 2645 | 2645 | 0 | 0 | 263.34 | 93.57 | 79.73 | 169.36 | 221.44 | 351.57 | 556.17 | 0 |
| web 3 / 2 | 25 | 3629 | 3629 | 0 | 0 | 361.46 | 68.24 | 55.08 | 129.36 | 172.94 | 272.93 | 467.53 | 0 |
| web 3 / 3 | 25 | 2943 | 2943 | 0 | 0 | 292.61 | 84.15 | 65.51 | 171.5 | 212.24 | 290.99 | 396.32 | 0 |
| 40/s · web 3 | 25 | 401 | 401 | 0 | 0 | 40 | 13.15 | 10.78 | 21.51 | 28.93 | 41.52 | 68.94 | 0 |
| Parcours · 1 worker | 4 | 50 | 50 | 0 | 0 | 53.46 | 65.53 | 62.6 | 120.73 | 128.54 | 174.01 | 206.77 | 0 |
| Parcours · 2 workers | 4 | 50 | 50 | 0 | 0 | 77.61 | 44.01 | 40.37 | 80.5 | 84.54 | 90.88 | 93.55 | 0 |

Sur 19 lots, 35 927 appels mesurés, sans échec HTTP ni itération abandonnée. Les 35 827 appels de lecture du catalogue ont répondu 200. Chaque lot transactionnel compte 30 réponses 200 et 20 redirections 302 attendues. Tous les contrôles de contenu et les seuils ont réussi. Au stress, p95 439,34 ms mais p99 510,13 ms et maximum 558,17 ms. Le seuil de 500 ms porte exclusivement sur le p95 du catalogue.

## Comparaison horizontale

Médianes des trois débits et des trois percentiles de chaque palier. Le taux d’erreur porte sur le total des requêtes du palier. Les variations prennent un réplica comme référence. L’efficacité vaut 100 × débit médian / (nombre de réplicas × débit médian à un réplica).

| Web | req/s | p95 ms | p99 ms | Δ débit % | Δ p95 % | Efficacité % | Erreurs % |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 220.63 | 177.41 | 242.21 | 0 | 0 | 100 | 0 |
| 2 | 338.4 | 164.74 | 256.38 | 53.38 | -7.14 | 76.69 | 0 |
| 3 | 292.61 | 212.24 | 290.99 | 32.62 | 19.63 | 44.21 | 0 |

Deux web donnent le meilleur débit médian à 25 VU. Avec trois, le débit varie de 263,34 à 361,46 req/s. Le gain médian sur un seul web se réduit et le p95 se dégrade. À débit imposé, les trois configurations suivent la demande sans perte. Le p95 vaut respectivement 23,93, 26,63 et 28,93 ms. Ce contrôle à faible débit ne détermine pas le débit maximal soutenable.

## Commandes et traitement asynchrone

Deux web fixes. Chaque série part sans événement non publié ni notification en attente. Dix parcours partagés entre quatre VU, avec des cookies de session indépendants et réinitialisation à chaque itération. Plafond de 30 s pour l’injection et 120 s pour le suivi après k6. Chaque parcours lit le catalogue, ajoute le produit 1, lit le panier, envoie une fois sa clé d’idempotence, attend 302 puis vérifie la confirmation de la commande. La sonde SQL relie les nouvelles commandes à leur notification et leur événement. Les identifiants de session et contenus clients ne figurent pas dans les résultats.

Débit de commande calculé sur toute la fenêtre k6, parcours complet compris. Débit des notifications calculé entre la création du premier événement outbox et le dernier achèvement en base. Le délai individuel va de la création de l’événement à la fin du traitement. La vidange résiduelle est chronométrée après la sortie du conteneur k6, avec sondage tous les 250 ms. Les différences de démarrage et de fermeture de Docker expliquent que ces durées ne s’additionnent pas exactement.

| Workers | Confirmées | Moy. POST | Méd. | p90 | p95 | p99 | Max | Commandes/s | Notifications/s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10 | 126.63 | 123.92 | 146.6 | 176.69 | 200.75 | 206.77 | 10.69 | 0.37 |
| 2 | 10 | 79.54 | 81.65 | 88.65 | 91.1 | 93.06 | 93.55 | 15.52 | 0.61 |

| Workers | Générées / terminées | Par worker | Pic outbox | Pic en attente | Vidange s | Fenêtre totale s | Délai médian / max s |
|---:|---:|---|---:|---:|---:|---:|---:|
| 1 | 10 / 10 | 10 | 10 | 10 | 25,860 | 27,369 | 16,305 / 26,710 |
| 2 | 10 / 10 | 5 + 5 | 9 | 10 | 15,219 | 16,453 | 10,623 / 16,006 |

Aucun traitement incomplet, échec observé, nouvelle tentative, publication supplémentaire ou enregistrement terminé en double. Les 20 délais individuels sont conservés dans `async.delays_ms`. Le deuxième worker a augmenté le débit observé de notifications de 66,34 % et réduit la fenêtre totale de 39,88 %. Les deux fenêtres HTTP ne durent que 935 et 644 ms. Les percentiles et débits de checkout sont donc exploratoires. Un seul lot par effectif ne permet pas d’attribuer causalement la baisse du p95 HTTP au second worker.

## Ressources observées

Chaque cellule de service donne les pics échantillonnés de CPU en % d’un cœur et de mémoire en Mio. À chaque relevé, les réplicas du même rôle sont additionnés. Les maxima CPU et mémoire peuvent provenir de moments différents. Docker stats sans flux continu prend environ deux secondes par appel. Les échantillons peuvent inclure le lancement et la vidange. Les horodatages de début et fin sont dans le JSON. Le nombre de connexions PostgreSQL inclut l’observateur. La mémoire Redis interne est issue de INFO memory. Les colonnes finales comptent respectivement les connexions, la mémoire interne du Redis applicatif et les événements non publiés. Sondage toutes les secondes pour le catalogue et toutes les 250 ms pour les commandes. Un pic bref peut échapper à l’échantillonnage.

| Lot | Relevés | Web | PostgreSQL | Redis | Nginx | Worker | Conn. | Redis Mio | Outbox |
|---|---:|---|---|---|---|---|---:|---:|---:|
| constant | 5 | 180.62 / 89.77 | 1.76 / 36.04 | 20.22 / 4.91 | 24.76 / 9.59 | 0.46 / 84.13 | 1 | 1.34 | 0 |
| stress | 6 | 175.99 / 89.62 | 3.03 / 38.07 | 22.9 / 4.92 | 25.08 / 11.05 | 0.47 / 84.14 | 1 | 1.36 | 0 |
| web 1 / 1 | 6 | 176.6 / 89.78 | 2.04 / 37.31 | 22.67 / 4.99 | 25.1 / 10.83 | 0.6 / 84.64 | 1 | 1.37 | 0 |
| web 1 / 2 | 6 | 172.89 / 89.84 | 2.72 / 37.42 | 23.12 / 5.22 | 23.74 / 10.93 | 0.61 / 84.39 | 1 | 1.38 | 0 |
| web 1 / 3 | 6 | 174.16 / 89.93 | 3.55 / 37.59 | 21.6 / 4.98 | 24.75 / 10.61 | 0.9 / 84.39 | 1 | 1.39 | 0 |
| web 2 / 1 | 6 | 308.79 / 177.12 | 2.72 / 37.47 | 36.97 / 5.29 | 40.8 / 11.11 | 0.61 / 84.39 | 1 | 1.5 | 0 |
| web 2 / 2 | 6 | 302.26 / 177.72 | 2.71 / 38.38 | 32.59 / 4.8 | 40.01 / 10.92 | 0.5 / 84.39 | 1 | 1.51 | 0 |
| web 2 / 3 | 6 | 232.01 / 177.85 | 2.24 / 37.52 | 27.33 / 5.06 | 34.86 / 11.13 | 2.01 / 84.39 | 1 | 1.52 | 0 |
| web 3 / 1 | 6 | 262.2 / 262.52 | 3.85 / 38 | 27.72 / 4.92 | 33.55 / 11.17 | 0.55 / 84.39 | 1 | 1.62 | 0 |
| web 3 / 2 | 7 | 361.86 / 266.71 | 4.2 / 38.46 | 34.39 / 5.62 | 43.92 / 11.01 | 0.55 / 84.39 | 1 | 1.63 | 0 |
| web 3 / 3 | 6 | 278.07 / 265.47 | 5.04 / 37.22 | 26.17 / 4.95 | 33.02 / 11.11 | 0.41 / 84.63 | 1 | 1.65 | 0 |
| Parcours · 1 worker | 13 | 141.06 / 178 | 67.71 / 46.21 | 6.15 / 5.44 | 4.79 / 10.16 | 9.82 / 95.29 | 2 | 1.63 | 10 |
| Parcours · 2 workers | 9 | 133.54 / 176.32 | 82.99 / 38.57 | 5.33 / 4.93 | 5.02 / 8.81 | 8.7 / 189.57 | 3 | 1.64 | 9 |

## Interprétation et recommandations

1. **Catalogue.** Passer de 10 à 50 clients sur un seul web augmente peu le débit (211 à 226 req/s), mais multiplie le p95 par 4,36. Les pics du web approchent 180 % pour deux processus. Redis et Nginx restent sous 26 % chacun sur ces deux essais et PostgreSQL sous 4 %. Ces éléments concordent avec une attente au niveau du web pour ce catalogue en cache. Ils ne localisent pas le coût dans le code Python. Profiler le rendu et l’accès à la session avant de modifier le cache.
2. **Dimensionnement.** Deux web sont le meilleur compromis mesuré en boucle fermée. Le troisième augmente le pic de mémoire web de 178 à 267 Mio sans gain médian supplémentaire. Le partage CPU avec k6, les six processus Gunicorn, l’ordonnancement et les services communs sont des explications possibles. Aucune saturation de l’ensemble des huit processeurs n’a été démontrée. Pour décider d’un dimensionnement, répéter plus longtemps dans un ordre alterné et isoler le générateur.
3. **File de notifications.** La simulation attend cinq secondes. Avec deux tâches simultanées, un worker traite théoriquement environ 0,4 tâche/s en régime établi hors surcoûts. Les 0,365 observées et la faible CPU sont cohérentes avec des tâches en attente. Deux workers améliorent la vidange, au prix d’une mémoire de worker proche du double. Les événements s’accumulent aussi avant publication. Le dispatcher examine un événement puis attend une seconde. Surveiller l’âge du plus ancien événement et la profondeur des deux files avant d’augmenter encore la concurrence.
4. **PostgreSQL.** Les pics relevés atteignent 83 % d’un cœur pendant les commandes. Le nombre de connexions échantillonné ne capture pas forcément les ouvertures courtes. Les données ne démontrent pas un besoin de pool ni une saturation de PostgreSQL. Aucun changement de ce type dans cette partie.

## Reproduction PowerShell

Depuis la racine, prérequis et version de livraison dans le [README](../README.md). La première commande a servi à produire le fichier de preuve dans un emplacement encore vide. Le lanceur refuse d’écraser une mesure. Pour rejouer la série, utiliser la seconde commande qui génère un nouveau nom.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\load-test.ps1 -Scenario all -VUs 25 -Seconds 10 -Orders 10 -Rate 40 -Output docs/evidence/part7-load.json
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\load-test.ps1 -Scenario all -VUs 25 -Seconds 10 -Orders 10 -Rate 40
```

Les profils catalog et all fixent les VU des cinq premiers lots. Les scénarios constant, ramp, arrival, smoke et stress permettent un essai individuel paramétré. Le scénario scaling exécute les douze lots de comparaison. Le scénario checkout limite le nombre de clients à quatre pour borner la taille de la file. Voir [catalog.js](../load-tests/catalog.js), [scaling.js](../load-tests/scaling.js), [checkout.js](../load-tests/checkout.js) et les [options k6](../load-tests/common.js).
