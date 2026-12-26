# Partie 5 — Parité, journaux et processus d’administration

## Facteur 10 — Dev/Prod Parity

### État initial

La révision de départ était `0db12e8`. Les [mesures du facteur 9](part5-asynchronous-disposability.md), dont une 502 sur 180 requêtes, restent celles de la partie 4. Le déploiement précédent lisait systématiquement `.env.prod`, imposait `APP_ENV=prod` et publiait Nginx sur 8080. Les lancements autonomes occupaient déjà 8081 et 8082. Les fichiers locaux distinguaient le port, le niveau de journalisation et les secrets. Le générateur pouvait remplacer les fichiers locaux et recopier un mot de passe depuis un conteneur existant. Il crée désormais uniquement les fichiers absents.

Le web dépendait de la fin de `init-db`, qui exécutait du DDL conditionnel et insérait les produits. Ni Flask, ni le worker, ni le dispatcher ne migraient eux-mêmes la base. Les trois mécanismes de lancement sont conservés. Les scripts historiques de lancement autonome ne pilotent pas cette paire de projets.

### Déploiement vérifié

Un seul build depuis l’arbre propre de la révision `401581faee1ce0ddbc6294d7a34d916643664f04`, également valeur vérifiée du label OCI `org.opencontainers.image.revision`. Taille Docker de 67 589 646 octets.

```text
sams-shop:401581faee1ce0ddbc6294d7a34d916643664f04
sha256:9e628f419bfbb55ff5f9dfd0cb000fd15506da0dbbf8dc2be65c66406504f139
```

L’inspection des huit conteneurs applicatifs permanents et des huit exécutions ponctuelles de migration et de peuplement donne cet identifiant unique et l’utilisateur `appuser`. UID mesuré dans le web de chaque environnement, 100. Les services applicatifs héritent de `x-app` dans [compose.yaml](../compose.yaml). Aucun fichier de surcharge, aucune reconstruction lors du changement de projet. Les deux réplicas utilisent Gunicorn et le port interne 8080. Chaque projet possède son réseau `_default` et ses volumes `_postgres_data` et `_redis_data` préfixés par le nom du projet.

| Contrôle | Développement | Production simulée |
|---|---|---|
| Projet, fichier ignoré | shop5dev, .env.dev | shop5prod, .env.prod |
| APP_ENV / LOG_LEVEL | dev / DEBUG | prod / INFO |
| Entrée locale | 127.0.0.1:18091 | 127.0.0.1:18092 |
| Python / Celery | 3.12.10 / 5.6.2 | 3.12.10 / 5.6.2 |
| PostgreSQL | 17.6, sain | 17.6, sain |
| Redis | 7.4.2, sain | 7.4.2, sain |
| Nginx | 1.27.5 actif | 1.27.5 actif |
| Web / worker / dispatcher | 2 actifs / 1 sain / 1 actif | 2 actifs / 1 sain / 1 actif |
| Alembic | 0002 | 0002 |
| Catalogue / live / ready | 200 / 200 / 200 | 200 / 200 / 200 |
| Checkout / notification | 302 / completed en 5 198 ms de traitement | 302 / completed en 5 162 ms de traitement |
| Consultation après redémarrage web | 200 | 200 |

Le nom synthétique aléatoire de la commande de développement ne figurait dans aucune commande de production simulée. Sa corrélation était également absente de l’outbox de production. Chaque base a ensuite eu sa propre commande numéro 1. Le redémarrage des deux réplicas par projet a conservé la commande et sa notification, la révision et la version de ligne PostgreSQL de la table Alembic (`0002|740`). Aucun événement de migration dans les journaux des services applicatifs.

## Facteur 11 — Logs

### Choix et risques

L’audit a trouvé un ancien fichier local ignoré `shop.log`, sans gestionnaire de fichier actif dans le code de départ. Flask utilisait un format texte, Celery ses messages natifs et Nginx un accès standard pouvant contenir la requête complète. Le dispatcher taisait ses exceptions. Le worker enregistrait du texte d’exception dans PostgreSQL. Désormais [events.py](../events.py) écrit sur stdout avec la bibliothèque standard. Les processus remplacent les gestionnaires existants. L’application choisit le nom de l’événement, les champs et la classe d’erreur. Le formateur ne développe ni messages libres de bibliothèques ni tracebacks. Cela réduit le détail disponible pour diagnostiquer les erreurs. `LOG_LEVEL` filtre les événements applicatifs.

Chaque requête reçoit les 32 chiffres hexadécimaux aléatoires de Nginx. Le proxy remplace le champ client, transmet la valeur et renvoie un seul `X-Request-ID`. En accès direct, Flask valide strictement ce format ou génère un UUID. `ContextVar` est réinitialisé à la fin de chaque requête. L’en-tête `X-Instance-ID` désigne un processus Flask. Le chemin journalisé est un modèle de route ou un chemin autorisé sans paramètres de requête.

Pour le checkout, l’identifiant HTTP devient la corrélation du traitement. Le web écrit `outbox_events.correlation_id` dans la transaction métier. Le dispatcher le copie dans l’en-tête Celery `shop_correlation`, conservé lors des nouvelles tentatives. La tâche garde son identifiant dérivé de la notification. Les anciennes lignes peuvent avoir une corrélation nulle. Une nouvelle requête HTTP, même dans la même session, possède son propre identifiant.

### Extraits JSON réellement observés

Développement, POST via Nginx. La réponse a renvoyé `7f8eaee9c3ccfc8339e5fef986b6fb29`. Les durées d’accès Nginx sont en secondes, les durées Python en millisecondes. Horodatages UTC.

```jsonl
{"timestamp":"2026-12-26T21:35:55+00:00","service":"nginx","event":"http_completed","instance_id":"7f270ee415eb","request_id":"7f8eaee9c3ccfc8339e5fef986b6fb29","correlation_id":"7f8eaee9c3ccfc8339e5fef986b6fb29","method":"POST","path":"/checkout","status_code":302,"duration_s":0.096}
{"timestamp":"2026-12-26T21:35:55.363764+00:00","level":"INFO","service":"web","instance_id":"b0b614436aa1","event":"checkout_succeeded","message":"checkout succeeded","request_id":"7f8eaee9c3ccfc8339e5fef986b6fb29","correlation_id":"7f8eaee9c3ccfc8339e5fef986b6fb29","order_id":1}
{"timestamp":"2026-12-26T21:35:56.747604+00:00","level":"INFO","service":"dispatcher","instance_id":"40372851fb13-1","event":"outbox_published","message":"outbox published","notification_id":"a57c324f057d43378d82ae2d5c4249f3","correlation_id":"7f8eaee9c3ccfc8339e5fef986b6fb29","task_id":"notification-a57c324f057d43378d82ae2d5c4249f3","attempt":1}
{"timestamp":"2026-12-26T21:36:01.923369+00:00","level":"INFO","service":"worker","instance_id":"674d9b1c1e51-7","event":"notification_completed","message":"notification completed","duration_ms":5198,"notification_id":"a57c324f057d43378d82ae2d5c4249f3","task_id":"notification-a57c324f057d43378d82ae2d5c4249f3","correlation_id":"7f8eaee9c3ccfc8339e5fef986b6fb29"}
```

En production simulée, les mêmes quatre contrôles ont retrouvé `a58dbe273e24db68250f76cae311855c`. La notification `3fe58813d20b4d799988c24683a33c67` a terminé en une tentative de publication. Les accès suivants proviennent de deux GET distincts, relevés séparément avec `logs --index 1` et `logs --index 2` en développement.

```jsonl
{"timestamp":"2026-12-26T21:35:54.927309+00:00","level":"INFO","service":"web","instance_id":"0bc3bf3d5a91","event":"http_completed","message":"http completed","request_id":"085c2ccfb3f136a046a542d727eeff7c","correlation_id":"085c2ccfb3f136a046a542d727eeff7c","method":"GET","status_code":200,"path":"/","duration_ms":71.47}
{"timestamp":"2026-12-26T21:35:55.091760+00:00","level":"INFO","service":"web","instance_id":"b0b614436aa1","event":"http_completed","message":"http completed","request_id":"d072d6348d95c687518b05e676ca4a7d","correlation_id":"d072d6348d95c687518b05e676ca4a7d","method":"GET","status_code":200,"path":"/","duration_ms":59.14}
```

Dans chaque projet, 61 lignes JSON décodées avec `json.loads` au premier relevé et 13 lignes natives (9 du démarrage Nginx, 4 annonces de version Gunicorn avant initialisation des gestionnaires, redémarrage inclus). Zéro ligne native du worker et du dispatcher. Les erreurs critiques de Nginx gardent le format natif sur stderr. Le seuil `crit` limite les détails disponibles. Les journaux des infrastructures PostgreSQL et Redis restent distincts.

Les sondes ont recherché nom, courriel, mot de passe, autorisation, cookie, secrets de configuration, URL PostgreSQL et Redis ainsi qu’un faux identifiant contenant une tentative d’injection. Aucun marqueur retrouvé dans les flux contrôlés. Un retour à la ligne littéral est également testé au niveau du validateur. [check5.py](check5.py) vérifie les valeurs locales connues dans l’archive Docker (26 fichiers examinés) et injecte une URL Redis synthétique dans la requête. Ces contrôles ne détectent pas tout encodage possible ni toutes les futures erreurs natives. Limiter les droits de lecture, la rétention et les exports, y compris pour les corrélations et les sauvegardes.

## Facteur 12 — Admin Processes

Les dépendances ajoutées sont Alembic 1.16.5, SQLAlchemy 2.0.43, Mako 1.3.10 et greenlet 3.2.4. Psycopg 3.3.11 reste le pilote. Aucun modèle ORM. Le processus [admin.py](../admin.py) injecte la connexion ouverte depuis `DATABASE_URL` dans Alembic. Aucun secret dans les révisions ou dans `alembic.ini`.

- `0001` reprend les cinq tables, séquences SERIAL, montants NUMERIC(12,2), horodatages, valeurs par défaut, clés étrangères, unicités, contrôle de quantité positive et index d’idempotence et d’outbox.
- `0002` ajoute le texte nullable de corrélation sans réécrire les données historiques.
- `seed` insère le catalogue sur demande, avec `ON CONFLICT (name) DO NOTHING`. Les séquences peuvent avancer malgré un conflit. Les lignes existantes restent intactes.

Les trois commandes sont derrière le profil Compose `admin`. Le script de déploiement lance les services persistants seulement après le succès des opérations ponctuelles. Un simple `up` ne garantit pas cet ordre. Sur chaque base neuve, les deux migrations successives ont donné 0002, zéro produit et zéro commande. Les deux peuplements ont donné six produits puis six produits. Les huit codes de sortie étaient 0. Une URL invalide dans le projet jetable a donné `migrate_failed`, classe `ProgrammingError`, sortie 1.

### Adoption d’une base existante

Sauvegarder, vérifier la restauration sur une copie, suspendre les écritures et les modifications de schéma lors de la bascule. Le script [adopt5.py](adopt5.py) restaure uniquement dans un projet aléatoire, compare les empreintes des lignes triées avant et après, puis supprime ce projet. Sur la copie réelle, les deux relevés ont donné 6 produits, 12 commandes, 12 lignes, 12 notifications et 12 événements. Empreintes identiques en excluant uniquement la nouvelle colonne. Le volume source historique reste intact et sans changement de révision.

`adopt` compare le schéma public à une référence 0001 créée dans un schéma transitoire annulé par point de sauvegarde. La comparaison couvre relations, colonnes, types, défauts, contraintes et index. Si elle réussit, le processus marque uniquement 0001, puis applique 0002 dans la même transaction. Le test avec suppression de l’index d’idempotence sur une base jetable a échoué avant tout marquage. En cas d’écart, examiner les définitions et doublons, corriger par une intervention revue et sauvegardée, puis recommencer sur copie. Les droits, extensions et déclencheurs personnalisés nécessitent une revue séparée. Ne jamais marquer directement la tête. La commande ordinaire après adoption est `migrate`.

### Exclusion mutuelle

Le verrou PostgreSQL transactionnel `pg_try_advisory_xact_lock(729341051)` précède l’inspection et couvre marquage et migration sur la même connexion. Libération au commit, rollback ou déconnexion. Échec immédiat en cas de concurrence, attente DDL limitée à 25 s. Lors du test, un verrou de lecture sur l’outbox retient le premier processus au moment de l’ALTER. Le second signale `MigrationBusy` et sort avec 2. Une fois la lecture terminée, le premier sort avec 0. Révision 0002 et six produits conservés. Le verrou est coopératif. Il faut interdire les modifications manuelles concurrentes.

En production réelle, exécuter les tâches depuis l’environnement de déploiement contrôlé avec l’image de la version, des autorisations minimales, une identité auditée et une restauration éprouvée. Un poste de développement peut avoir des dépendances et une configuration différentes et multiplie les copies de secrets. Le laboratoire partage encore le rôle PostgreSQL entre services et administration. Restreindre les droits DDL au rôle administratif en exploitation.

## Reproduction PowerShell

Voir le [README](../README.md) pour l’installation et le build unique. Exécuter à la racine dans une console propre. La vérification crée des commandes synthétiques et redémarre les réplicas des deux projets.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts\tests.py
$env:SAM_SHOP_IMAGE = "sams-shop:401581faee1ce0ddbc6294d7a34d916643664f04"
.\scripts\generate_env.ps1
.\scripts\shop.ps1 dev deploy
.\scripts\shop.ps1 prod deploy
.\scripts\shop.ps1 dev status
.\scripts\shop.ps1 prod status
.\.venv\Scripts\python.exe docs\verify5.py
.\.venv\Scripts\python.exe docs\check5.py
$env:SHOP_CONFIG = '.env.dev'
$env:SHOP_PORT = '18091'
docker-compose --env-file .env.dev -p shop5dev run --rm migrate
docker-compose --env-file .env.dev -p shop5dev run --rm seed
docker-compose --env-file .env.dev -p shop5dev logs --no-color --no-log-prefix web nginx dispatcher worker
```

Sauvegarde du service historique du laboratoire et répétition de l’adoption sur copie uniquement. Le flux binaire passe directement de Docker au fichier avec Python.

```powershell
New-Item -ItemType Directory -Force backups | Out-Null
.venv\Scripts\python -c "import subprocess,pathlib,time; f=pathlib.Path('backups')/('before-'+str(time.time_ns())+'.dump'); out=f.open('xb'); subprocess.run('docker exec lab4-twelve-factor-app-postgres-1 pg_dump -Fc -U sams_shop sams_shop'.split(),stdout=out,check=True); out.close();print(f,f.stat().st_size)"
$dump = Get-ChildItem backups\before-*.dump | Sort-Object LastWriteTime -Descending | Select-Object -First 1
.\.venv\Scripts\python.exe docs\adopt5.py $dump.FullName
```

## Contrôles et limites

Les 28 tests existants et 12 nouveaux tests ont réussi en 26,307 s. Un premier passage avait révélé une commande de test laissée par la nouvelle sonde. La fixture nettoie désormais ses données dans PostgreSQL jetable. `pip check` est passé localement et dans les deux projets. Les fichiers locaux d’environnement, sauvegardes, bases et journaux sont ignorés. Gitleaks v8.30.0 a contrôlé les changements indexés, l’export des fichiers suivis et l’historique complet, avec code 0 et aucune détection pour chaque contrôle.

Les simulations ne couvrent ni la livraison effective de courriels ni toutes les pannes d’infrastructure. Le Redis de chaque environnement reste partagé entre les usages internes. Le déclenchement de deux vérifications crée deux commandes différentes. Les tests ne constituent pas une certification globale des douze facteurs.
