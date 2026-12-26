# Partie 6 — Validation expérimentale des douze facteurs

## Périmètre et méthode

Audit du 26 décembre 2026, avant les essais de charge de la partie 7. [Matrice détaillée](compliance-matrix.md) et [mesures sélectionnées](evidence/part6.json). Les essais concernent Sam’s Shop en laboratoire. La production est simulée.

L’arbre de travail était propre au départ. Le dépôt contient une application, ses scripts, les tests et les migrations. Les révisions documentaires restent distinctes de la révision exécutable.

```text
git status --short                  (aucune ligne)
git log -2 --oneline
1a16c1e Document Part 5 parity, log evidence and migration recovery checks
401581f Unify Compose environments, trace structured events and guard one-off Alembic migrations
git rev-list --count --all         21
git remote                         (aucune ligne)
git check-ignore .env.dev .env.prod backups/before-1798319338032840300.dump
.env.dev
.env.prod
backups/before-1798319338032840300.dump
```

La publication GitHub n’a pas eu lieu. Au départ 57 chemins suivis, un seul `app.py`, aucune base, sauvegarde, donnée client exportée ou configuration locale suivie. Les modèles de configuration sont versionnés. Aucun changement du code applicatif pendant cet audit. Le Dockerfile, les migrations et les tests correspondent à l’implémentation. Les sondes et comptes rendus sont ajoutés séparément.

### F1, F2, F3 et F5 — Origine, dépendances, configuration et livraison

| Élément | Résultat |
|---|---|
| Révision Git et label OCI | `401581faee1ce0ddbc6294d7a34d916643664f04` |
| Image des environnements et des essais de panne | `sha256:9e628f419bfbb55ff5f9dfd0cb000fd15506da0dbbf8dc2be65c66406504f139` |
| Reconstruction terminée, 67 589 673 octets | `sha256:66211e85e90b6fc2b38613acaf509faa0741a210623a6c578f85ae0578610537` |
| Base Python | 3.12.10-slim épinglée par empreinte |
| Dépendances | 30 lignes épinglées, égalité avec pip freeze normalisé, pip check réussi |
| Exécution sans configuration | arrêt contrôlé avec code 2 |

`fresh6.py` crée un clone local sans partage des objets Git, extrait le SHA détaché et vérifie l’absence de changements et de `.venv`. Il appelle les vrais scripts build, release et run sous un nom temporaire avec le SHA complet en étiquette. Les trois codes de sortie valent 0. La construction peut réutiliser le cache Docker. Les deux images ont la même révision et des identifiants différents. Aucune étiquette `latest` dans les services. Le manifeste de livraison référence l’ID de l’image construite et le chemin du fichier d’environnement temporaire. Le lanceur autonome n’attache pas le réseau des services. La sonde le rattache explicitement au réseau jetable après démarrage. Catalogue, live et ready ont répondu 200 sur le port interne 8797. Clone, étiquette temporaire, réseau et conteneurs retirés.

Une première construction avait réussi mais le client de contrôle masquait le module HTTP Python. Aucune réponse HTTP n’a été déduite de cet essai. La seconde construction ci-dessus a permis le contrôle complet. Les identifiants d’image du déploiement existant ont été vérifiés avant et après les essais. Les services Python permanents n’ont aucun montage de code et `docker diff` n’a signalé aucune modification dans `/app`. L’identifiant de contenu sert à vérifier la livraison, une étiquette Git reste techniquement réaffectable.


### F4, F6 et F7 — Substitution, état et liaison au port

Projet `audit682cc7a76194b`. Deux PostgreSQL 17.6, volumes distincts (préfixes 4419b2c7 et c063adfc), migrations 0002 et six produits initiaux par base. Le produit synthétique Only-A appartient à A et Only-B à B. Le même Redis contient deux clés de catalogue isolées par l’URL de base, TTL de test de 900 s. Changer uniquement DATABASE_URL puis recréer le web direct conserve l’image et donne les observations suivantes.

| Base | Only-A | Only-B | Commandes A / B | Catalogue / live / ready |
|---|---|---|---|---|
| A | oui | non | 1 / 0 | 200 / 200 / 200 |
| B | non | oui | 1 / 0 | 200 / 200 / 200 |
| A | oui | non | 1 / 0 | 200 / 200 / 200 |

Checkout initial 302 en 172 ms. Accès direct sans Nginx sur 127.0.0.1:19105. Le socket `00000000:225E` dans /proc/net/tcp correspond à Gunicorn sur 0.0.0.0:8798. Redis de session et broker sont deux destinations injectées distinctes. Aucun fichier applicatif modifié.

Un client conserve la même valeur de cookie en mémoire, sans la journaliser. Ajout sur A, lectures 200 par les processus d43d5897fb39 et 0c7d8f1b9b49, modification à trois unités par B, lecture sur A. Redis contenait 104 clés de session et un panier, essais HTTP inclus. Après redémarrage des deux réplicas, les processus 4e9b727c7cfe et f88ffb8f40d8 ont retrouvé la même session et la quantité trois, HTTP 200. Les dates de démarrage de PostgreSQL et Redis étaient inchangées, la commande toujours présente.

### F8 — Concurrence bornée

Quatre clients, 48 GET du catalogue par lot derrière Nginx, 60 s maximum pour le lot, 11 s de stabilisation DNS. Même conteneur worker pendant les trois paliers. Les identifiants correspondent aux processus Gunicorn, regroupés par réplica après sondage direct.

| Réplicas | 200 / tentatives | Échecs | Réponses par réplica | Médiane / max (ms) |
|---:|---:|---:|---|---|
| 1 | 48 / 48 | 0 | 48 | 16 / 47 |
| 2 | 48 / 48 | 0 | 24, 24 | 16 / 47 |
| 3 | 48 / 48 | 0 | 16, 16, 16 | 31 / 79 |

La [preuve JSON](evidence/part6.json) détaille les distributions par processus. À trois web fixes, passage d’un à deux workers, huit checkouts indépendants 302 entre 78 et 141 ms. Les événements de fin des huit corrélations se répartissent 4 et 4. Avec la commande initiale, neuf commandes, neuf notifications terminées et neuf événements publiés. La latence médiane augmente au dernier palier. Aucun gain linéaire déduit de ces petits lots.


### F9 — Démarrage et arrêts

Projet jetable `audit68f9907e07502`. Deux réplicas, deux processus Gunicorn par réplica, un dispatcher, un worker Celery de concurrence 2. La base de données et les deux Redis sont prêts. Le broker séparé utilise la base 1 et le Redis de session la base 0. Simulation de 5 s, visibilité 30 s au lieu des 300 s habituelles. La règle de reprise Nginx n’a pas changé. Seul le niveau des erreurs Nginx est passé de crit à error dans une copie temporaire pour le diagnostic.

Temps en millisecondes entre l’appel à `docker start` et le premier résultat positif. Horloge monotone, pause de 50 ms entre sondages. Les mesures comprennent l’appel Docker, la vérification du port publié pour le web et le sondage. Les conteneurs étaient créés, sans téléchargement ni construction dans cet intervalle. Une reconstruction indépendante a pu solliciter le même hôte. Ces mesures ne sont pas des objectifs de service.

| Processus et preuve | 1 | 2 | 3 | Min | Médiane | Max |
|---|---:|---:|---:|---:|---:|---:|
| Web, ready 200 | 5687 | 6250 | 5812 | 5687 | 5812 | 6250 |
| Dispatcher, outbox published | 5000 | 5766 | 4578 | 4578 | 5000 | 5766 |
| Worker, notification processing | 6515 | 5828 | 7937 | 5828 | 6515 | 7937 |

Une première sonde a expiré au redémarrage, avec trois ports possibles pour deux réplicas. La cause exacte reste indéterminée. La série retenue réserve deux ports et vérifie la liaison à chaque redémarrage. Les trois notifications ont terminé.

**SIGTERM en transaction.** Une transaction de contrôle bloque `orders`. Un POST direct sur web-1 attend un RowExclusiveLock observé dans `pg_locks`. Après `docker stop -t 35`, la sonde constate l’arrêt du processus Gunicorn inoccupé, attend encore deux secondes et vérifie que le checkout reste actif avant de libérer le verrou. Réponse 302 en 2 469 ms, sortie 0, commande 4 et ligne persistantes, notification terminée. Web-2 a répondu 200 avec le même cookie et le produit témoin. La session témoin est distincte de celle dont le checkout vide normalement le panier. Web-1 redémarré et prêt.

**Perte d’un réplica.** GET /cart séquentiels, 60 ms de pause, arrêt gracieux après 40 réponses, plafond 180 requêtes et 70 s contrôlées avant envoi. En 21 328 ms, 179 HTTP 200, une 502 et zéro erreur de connexion. Le plus grand intervalle entre deux fins de réponse réussie est de 266 ms, pause incluse. La durée exacte de l’interruption n’est pas connue. Panier et session retrouvés sur le survivant et le réplica restauré.

| Réplica | Processus | Réponses 200 |
|---|---|---:|
| web-1 arrêté | d7cc262e05e3 / fc9389b3d703 | 13 + 8 |
| web-2 | 1c62182a7ead / e1f6d10aff9d | 78 + 80 |

À 21:58:47 UTC, la requête `fcd28c8d806cc3d4b8bc579fef00100e` a reçu 502 en 69 ms. Le journal natif indique pour GET /cart à la même seconde « Connection reset by peer » pendant la lecture des en-têtes de réponse du serveur amont. Ce constat concorde avec une connexion interrompue à l’arrêt. Le proxy autorise une seule tentative. Aucun rejeu de POST ajouté. [Premier essai](part4-stateless-concurrency.md) 19/20, [essai intermédiaire](part5-asynchronous-disposability.md) 179/180, essai actuel 179/180. Une erreur à chaque fois. Le facteur reste **PARTIAL**.

**SIGKILL du worker.** Checkout 302 en 63 ms, commande 5 publiée, notification processing, une entrée non acquittée. Sortie 137, commande persistante et entrée toujours présente. Après redémarrage immédiat sans republication manuelle, achèvement en 99 765 ms depuis la demande de SIGKILL, 98 672 ms depuis la demande de redémarrage. Attente bornée à 155 s. Une publication, deux tentatives de traitement, zéro entrée non acquittée à la fin. La visibilité détermine l’éligibilité à la récupération, qui dépend aussi de la vérification périodique du transport.

**Panne du broker.** Arrêt du seul broker, PING de l’autre Redis réussi et panier 200. Checkout 302 en 93 ms. Pour la commande 6, PostgreSQL a montré successivement pending (0 tentative), publishing (1), pending (1), published (2). La notification restait pending jusqu’à la reprise. Publication à 1 094 ms du redémarrage, notification completed à 17 672 ms en une tentative. Six commandes, six lignes de commande, six événements publiés et six notifications terminées. Aucun courriel réel envoyé. Ces observations ne prouvent pas une livraison externe unique.

Extrait filtré du flux portant `ad297b493ad14b3686543496e4d25148`, en UTC.

```text
22:01:08.745130 publication_failed OperationalError 1
22:01:09.829900 publication_retry 2
22:01:09.886338 outbox_published 2
22:01:21.357675 notification_started
22:01:26.423821 notification_completed
```

### F10 et F11 — Parité et journaux

Inspection des projets `shop5dev` (18091) et `shop5prod` (18092). Dans chacun, les deux web, le worker et le dispatcher utilisent l’ID de livraison ci-dessus. Python 3.12.10, Celery 5.6.2, PostgreSQL 17.6, Redis 7.4.2, Nginx 1.27.5, révision 0002 et 30 dépendances identiques. Les variables APP_ENV valent dev et prod. Les réseaux suffixés `_default` et volumes suffixés `_postgres_data` et `_redis_data` ont chacun le préfixe de leur projet.

Un POST synthétique en développement a répondu 302. Sa corrélation `87dbb7115d1ab48db7eda378208ecad2` est devenue celle du traitement asynchrone. Une notification terminée en développement, zéro correspondance dans la production simulée, y compris par le marqueur de commande. La commande de validation a été conservée. Les lectures de catalogue peuvent alimenter les sessions et le cache. Aucun arrêt ni migration des environnements existants.

| Conteneur dev | Événement portant la corrélation | Instance | Lignes JSON stdout au relevé |
|---|---|---|---:|
| Nginx | http_completed | 7f270ee415eb | 25 |
| Web 1 | GET indépendant | 901736963062 | 41 |
| Web 2 | checkout_succeeded | baf609b00b9d | 46 |
| Dispatcher | outbox_published | 40372851fb13-1 | 3 |
| Worker | notification_completed | 674d9b1c1e51-7 | 5 |

Le GET sur web-1 portait `fc321f3c55dfa02f3efd4daaebff1617`, celui sur web-2 `4a4942e681ab3b9e57cb118ef01ca641`. Seul web-2 a traité le checkout. Les 120 lignes JSON sont décodées depuis stdout seul. Le flux combiné contient aussi neuf lignes natives Nginx et deux annonces Gunicorn par réplica. Aucun journal applicatif observé dans `/app`. Les sondes n’ont retrouvé ni marqueurs synthétiques de nom et de courriel, ni mot de passe, jeton, cookie, URL de connexion ou secret local recherché. Le scanner d’archive a contrôlé 26 fichiers. Les identifiants de corrélation restent des données à accès restreint. Ces recherches ne couvrent pas toutes les transformations ni les futurs messages d’erreur.

### F12 — Administration

Base PostgreSQL vide, même image non privilégiée et même configuration de connexion que le web. Les deux exécutions `migrate` ont donné 0002 et les deux `seed` ont laissé six produits. Codes 0 pour chaque tâche ponctuelle `run --rm`, aucun service de migration permanent. Avec une URL invalide, sortie 1 contrôlée. La version et le xmin de la ligne Alembic n’ont pas changé lors des redémarrages web. Le test d’import sur base vide confirme l’absence de création de tables.

Le verrou transactionnel est pris dans `engine.begin()` avant la comparaison éventuelle. Alembic reçoit cette même connexion déjà en transaction. Pendant l’adoption, seul le point de sauvegarde de la comparaison est annulé. Le marquage de 0001 et la migration suivante restent sous la transaction externe. Le test `test_two_migrators` retient le premier processus pendant l’ALTER de 0002, après le marquage. Le second reçoit MigrationBusy et sort avec 2. Le premier sort avec 0, six produits et révision 0002. Ce contrôle démontre la conservation du verrou au-delà du marquage. La libération intervient à la fin de la transaction. Le dispositif reste coopératif. Aucun défaut de frontière transactionnelle observé.

La [restauration historique de la partie 5](part5-parity-logs-admin.md) reste documentée séparément. Aucune intervention sur le volume historique pendant cette partie.

### Régression et sécurité

Deux exécutions complètes, 40/40 en 28,739 s puis 26,199 s via le lanceur. Aucun conflit signalé par pip check en local, dans la reconstruction ou dans l’image de livraison. Gitleaks v8.30.0 en mode hors réseau et avec occultation, code 0 sans détection sur les changements indexés, l’export de l’index et l’historique toutes références. Les fichiers locaux ignorés ne figurent pas dans l’export. La sonde contrôle aussi l’image et ses métadonnées pour les valeurs locales connues.


## Matrice finale et reproduction

[Matrice complète, douze lignes et références](compliance-matrix.md). Onze PASS, un PARTIAL (F9), aucun FAIL ni NOT TESTED. La conclusion rassemble les sondes exécutées séparément. Les codes du lanceur agrégé sont déduits de ces résultats. Les résultats d’une nouvelle exécution peuvent varier.

Prérequis et commandes d’installation dans le [README](../README.md). Depuis la racine, avec les deux projets de partie 5 actifs et l’ID original présent, la commande complète équivalente est la suivante.

```powershell
$validate = '.\scripts\validate.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $validate -DevOrder -InjectFailures
$LASTEXITCODE
```

Exécutions par groupe, à utiliser à la place du bloc précédent pour éviter une deuxième commande métier. Les exécutables Python ont aussi été lancés directement pour observer les mesures pendant les essais.

```powershell
git status --short
git log -2 --oneline
git rev-list --count --all
git remote
git ls-files
.\.venv\Scripts\python.exe scripts\fresh6.py
.\.venv\Scripts\python.exe scripts\parity6.py --dev-order
.\.venv\Scripts\python.exe scripts\lab6.py --inject
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/validate.ps1 -Only scale
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/validate.ps1 -Only regression
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/validate.ps1 -Only security
```

Les trois premières sondes Python correspondent à `-Only fresh`, `-Only parity -DevOrder` et `-Only failure -InjectFailures`. Le lanceur indique NOT TESTED pour les facteurs hors du groupe demandé. Les contrôles transversaux regression et security renvoient leur propre code. La sonde Python de panne termine avec 0 lorsque les mesures sont exploitables, y compris en cas de 502 observée. Le lanceur PowerShell traduit alors PARTIAL en sortie 2. Un échec technique ou une assertion non satisfaite produit une sortie 1. Les commandes Docker sont bornées à 120 s par défaut, la construction à 1 200 s. Les projets à nom aléatoire et les volumes associés sont supprimés dans les blocs de nettoyage. Aucun nettoyage global Docker.

## Captures recommandées pour le rapport académique

1. Révision et empreintes d’image seules, sans afficher les variables de conteneur.
2. Bascule A/B/A et tableau des réponses des trois paliers de concurrence.
3. Trois cycles de démarrage, checkout actif et diagnostic filtré de la 502.
4. Passage processing → completed après SIGKILL et événements de reprise du broker.
5. Corrélation commune et identifiants des deux GET, puis sorties des tests et de Gitleaks.

Éviter les captures de `docker inspect` complet, des cookies ou des sauvegardes. Le Redis partagé du déploiement normal, le routage pendant l’arrêt et la durée de récupération méritent une surveillance particulière. Les tests de capacité restent réservés à la partie 7.
