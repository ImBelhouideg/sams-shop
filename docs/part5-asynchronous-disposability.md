# Partie 4 — Asynchronous Workers et Disposability

## Résumé

Cette partie ajoute Celery, un Transactional Outbox PostgreSQL, un dispatcher indépendant et des comportements de shutdown. Le checkout n'attend plus le délai de cinq secondes. L'état de notification reste durable dans PostgreSQL et les livraisons répétées utilisent l'identifiant de notification comme garantie d'idempotence applicative.

## Dépendances vérifiées

- Celery 5.6.2
- amqp 5.4.2
- billiard 4.3.2
- kombu 5.7.0
- vine 5.1.0
- redis-py 8.2.1
- PostgreSQL 17.6
- Redis 7.4.2
- Nginx 1.27.5

## Configuration

Variables ajoutées:

- `CELERY_BROKER_URL`
- `CELERY_WORKER_CONCURRENCY`
- `CELERY_TASK_MAX_RETRIES`
- `CELERY_TASK_RETRY_DELAY`
- `CELERY_VISIBILITY_TIMEOUT`
- `EMAIL_SIMULATION_DELAY`

## Transactional Outbox

Le checkout insère atomiquement l'ordre, ses lignes, une ligne `notifications` et une ligne `outbox_events`. L'identifiant de notification est une clé unique. Le dispatcher sélectionne les événements avec `SKIP LOCKED`, applique un lease de 60 secondes, publie la tâche, puis marque l'événement publié. Plusieurs dispatchers peuvent fonctionner sans double row ownership mais un crash après publication mais avant confirmation PostgreSQL peut provoquer une nouvelle publication au replay. Celery utilise donc l'identifiant de notification comme clé stable et la ligne notification empêche deux exécutions actives de marquer le même enregistrement différemment.

Le modèle est au moins-one delivery, pas exactly-once. Un email réel exigerait une clé de provider, une reconciliation et potentiellement un état externe du provider.

## Worker reliability

- `task_acks_late=True`
- `task_reject_on_worker_lost=True`
- `worker_prefetch_multiplier=1`
- retry maximum configurable
- retry backoff fixe configurable
- time limit 25 secondes, soft time limit 20 secondes
- visibility timeout Redis 300 secondes
- broker connection timeout 5 secondes
- aucun result backend: l'état durable reste PostgreSQL

## Redis service sharing

Redis porte actuellement sessions, paniers, catalogue, broker queues et broker metadata. Redis utilise AOF et `noeviction`, ce qui évite l'éviction silencieuse des queues ou sessions mais peut rendre Redis indisponible par mémoire pleine plutôt que supprimer les données. Les keyspaces restent séparés: sessions, carts, catalog, Celery broker. Une séparation Redis dédiée pour broker/cache pourrait être nécessaire en production pour éviter les risques de contention et d'indisponibilité partagée.

## Disposability

Gunicorn reçoit les signaux directement via `exec`, utilise 30 secondes de timeout/graceful timeout et Compose donne 35 secondes au container. Celery utilise un warm shutdown, ack tardif et reject on worker lost. Le dispatcher poll s'arrête sur SIGTERM et les leases expirent après 60 secondes pour permettre la récupération.

## Résultats réels

### Tests

Le test final après implémentation a découvert 28 tests au lieu des 25 tests initiaux: les 25 tests existants restent réussis et 3 tests async/outbox ont été ajoutés.

```text
Ran 28 tests in 11.056s
OK
```

Tests async vérifiés:

- ordre et outbox créés ensemble dans PostgreSQL ;
- livraison dupliquée du même task: une seule notification completed ;
- publication Redis vers Celery marque l'événement published.

### Build

```text
Commit: 11433a6a7e110993710fb02660b193c2757110d6
Image: sams-shop:11433a6a7e110993710fb02660b193c2757110d6
Image ID: sha256:7e80af9c1de1db48c0bdbdea397c0cf8a629eccbd369f30debb282fda5496b06
```

### Compose

PostgreSQL 17.6, Redis 7.4.2, Nginx 1.27.5, deux web replicas, un worker et un dispatcher ont démarré. PostgreSQL et Redis étaient healthy.

Catalog, liveness et readiness: HTTP 200.

Services web, worker et dispatcher ont utilisé la même application image. Tous sont non-root.

### Checkout latency

Le checkout synchrone précédent contenait un `time.sleep(5)` directement dans le request handler. Dix opérations asynchrones réelles ont produit:

```text
Minimum: 163 ms
Median: 184 ms
Maximum: 204 ms
Successful: 10
```

Une notification réelle a terminé en environ 5.132 secondes. La date séparant HTTP response et notification completion n'est pas le temps HTTP: le checkout 302 a été renvoyé en 265 ms, puis le worker a terminé environ 5.13 secondes plus tard.

### Worker graceful shutdown

Un checkout a créé une notification, puis le worker a été arrêté avec Docker `--time 45` après une seconde:

```text
Stop elapsed: 7256 ms
Notifications completed: 2
Notifications total: 2
```

Le worker redémarré a repris; aucune notification en doublon n'a été observée.

### Worker scale

Deux workers ont été démarrés sans rebuild. Dix nouvelles notifications ont été observées complètes:

```text
Notifications completed: 12 au total
Distribution observed in worker logs:
worker-1: 8 succeeded logs observed
worker-2: 4 succeeded logs observed
```

Les workers ont utilisé la même image SHA.

### Broker failure limitation

Redis est partagé entre broker, sessions et cache. La contrainte ne permet pas d'arrêter uniquement le broker Redis sans affecter les sessions. Le test d'arrêt a donc été documenté comme limitation architecturelle: un broker Redis séparé ou une instance isolée serait nécessaire pour une vérification de panne broker indépendante.

## Gitleaks

Gitleaks v8.30.0 a été exécuté via l'image officielle `zricethezav/gitleaks:v8.30.0`:

```text
Staged scan: no leaks found, exit 0
Tracked current snapshot: no leaks found, exit 0
Complete Git history: 17 commits scanned, no leaks found, exit 0
```

Les fichiers `.env.dev` et `.env.prod` sont ignorés. Les credentials générés localement ne sont pas trackés. Les résultats ne sont pas supprimés par des exclusions larges.

## Image finale

```text
Image ID: sha256:7e80af9c1de1db48c0bdbdea397c0cf8a629eccbd369f30debb282fda5496b06
Size: 59601887 bytes / approximately 56.84 MiB
OCI revision: 11433a6a7e110993710fb02660b193c2757110d6
```

## Limites du premier essai

- Pas de provider email réel ni idempotence externe provider.
- Pas de exactly-once delivery.
- Crash après publication Celery avant mise à jour de l'outbox reste possible.
- Redis est partagé entre état web, cache et broker.
- Le test abrupt worker, broker indépendant et graceful in-flight web ne sont pas tous automatisés dans cette partie; ils nécessitent une orchestration isolée supplémentaire.
- Un test formel de in-flight Gunicorn request n'est pas disponible sans un mécanisme isolé sans endpoint artificiel dans l'application normale.

## Validation complémentaire du facteur 9 — Disposability

### Périmètre et méthode

Le script [factor9.py](factor9.py) construit en mémoire un projet Compose temporaire à nom aléatoire. Il utilise le fichier Nginx du dépôt, un réseau privé et des volumes anonymes propres au projet. Seuls les ports de bouclage sont publiés. Nginx écoute sur 18080, les réplicas sur 18081 et 18082, PostgreSQL sur 15432 et les deux Redis sur 16379 et 26379. Les tests utilisent leur base habituelle dans ce PostgreSQL jetable. Les essais HTTP utilisent la base distincte `shop9`. Aucun fichier d’environnement local ne sert à configurer ces services.

Les deux serveurs web, le dispatcher et le worker ont le même identifiant d’image que celui indiqué dans « Image finale ». Gunicorn utilise deux processus par conteneur. Celery utilise deux processus, des limites souple et dure de 20 et 25 s, un acquittement tardif et une simulation de 5 s. Pour cet essai uniquement, `CELERY_VISIBILITY_TIMEOUT=30` remplace la valeur par défaut de 300 s. Le broker utilise `redis://broker:6379/1`, les sessions, paniers et cache utilisent `redis://redis:6379/0`. Les Redis de test utilisent les réglages de l’image 7.4.2. La configuration habituelle reste inchangée.

### Démarrage

Mesures en millisecondes avec `time.monotonic()`, juste avant la commande `docker start` sur un conteneur déjà créé. Elles incluent le coût du client Docker et du sondage (pause de 50 ms), sans construction ni téléchargement. PostgreSQL et Redis sont déjà disponibles. À chaque cycle, le web doit répondre 200 sur `/health/ready` en accès direct. Un checkout crée ensuite un événement. Le dispatcher doit passer cet événement à `published` avant le démarrage du worker. Le premier état `processing` écrit dans PostgreSQL prouve que le worker a consommé la tâche.

| Processus | Essai 1 | Essai 2 | Essai 3 | Min | Médiane | Max |
|---|---:|---:|---:|---:|---:|---:|
| Web | 2 203 | 2 578 | 2 531 | 2 203 | 2 531 | 2 578 |
| Dispatcher | 1 922 | 1 765 | 1 937 | 1 765 | 1 922 | 1 937 |
| Worker | 3 594 | 3 250 | 3 219 | 3 219 | 3 250 | 3 594 |

Ces trois cycles appartiennent au projet `f9cb4a6646d9`. Les trois checkouts ont répondu 302 en 47, 47 et 94 ms. Les trois notifications ont atteint `completed` en une tentative chacune. Une première série sur un autre projet avait donné respectivement 2 547, 1 938 et 3 187 ms de médiane. Le contrôle suivant avait expiré avec la sonde `pg_stat_activity`. Le script vérifie désormais directement les verrous.

### Arrêt de Gunicorn pendant un checkout

Une connexion de contrôle prend un verrou `ACCESS EXCLUSIVE` sur `orders` dans la seule base jetable. Après le POST direct sur web-1, `pg_locks` confirme une demande de `RowExclusiveLock` en attente. Le script lance `docker stop -t 35`, observe un nouveau message `Handling signal: term`, maintient le verrou trois secondes puis le libère alors que la requête est toujours en cours. Le délai gracieux de Gunicorn vaut 30 s.

Le checkout a répondu **302 en 3 407 ms**, avec sortie **0** du conteneur. Après sa sortie, les commandes 1 à 4 avaient chacune une ligne de quantité 1 et un total de 14,99. Pour la quatrième, événement publié et notification en traitement. Une session témoin distincte a retrouvé son panier « Canvas Tote Bag » sur web-2 avec le même cookie (HTTP 200). Cette distinction permet au checkout de vider normalement son propre panier. Le script a redémarré web-1 et vérifié sa disponibilité. Aucun point d’entrée de test n’a été ajouté.

### Arrêt d’un réplica derrière Nginx

Après vérification des deux réplicas et 11 s pour le renouvellement DNS, le client enchaîne les GET `/cart` avec 60 ms de pause et un délai réseau de 2 s. Il lance l’arrêt de web-1 après 40 réponses. La boucle est bornée à 180 requêtes et vérifie une limite de 55 s avant chaque envoi.

En 18 109 ms, **179 réponses 200 sur 180** (99,44 %), une 502 sans identifiant et aucune erreur de connexion. Le plus grand intervalle entre deux fins de requêtes réussies vaut **172 ms**, pause et temps de réponse compris. Cet indicateur ne donne pas la durée exacte d’indisponibilité. L’essai initial comptait 19 succès sur 20 (95 %). Chaque série contient une erreur. Ces mesures ne démontrent ni une disponibilité continue ni une amélioration statistiquement établie.

| Réplica | X-Instance-ID des processus Gunicorn | Réponses 200 |
|---|---|---:|
| web-1 (18082) | `829e640ea2e8` / `9725f88c2a1b` | 12 + 10 |
| web-2 (18081) | `707fa520632d` / `287a884e33a9` | 79 + 78 |

Les identifiants ont été relevés par accès direct avant la série. Chaque réponse 200 contenait le même cookie et le produit attendu. Après l’arrêt, le panier restait accessible via Nginx puis directement sur web-1 restauré (200 dans les deux cas).

### SIGKILL du worker Celery

La commande 5 (302, 63 ms) a atteint `published` côté outbox et `processing` côté notification, avec une tentative et une entrée Redis `unacked`. Le script a envoyé SIGKILL au conteneur entier. La commande Docker a pris 516 ms et le conteneur est sorti avec le code 137. La commande métier persistait avec les mêmes états et la même entrée non acquittée.

Le script a immédiatement redémarré le worker sans republier la tâche. Le contrôle de fin, borné à 120 s après le démarrage, a constaté `completed` après **97 953 ms depuis la demande de SIGKILL**, soit **97 140 ms depuis la demande de redémarrage**. L’outbox comptait une publication, la notification deux tentatives, Redis zéro entrée non acquittée et PostgreSQL cinq commandes pour cinq checkouts. Le délai de visibilité de 30 s détermine quand la tâche devient récupérable. La vérification périodique par le transport et le traitement s’ajoutent à ce délai.

### Indisponibilité du broker seul

Avant l’arrêt, readiness 200 et deux PING Redis réussis. Seul le conteneur broker est arrêté. Le POST de la commande 6 répond **302 en 47 ms** et le panier témoin reste accessible (200, même cookie). Chaque observation utilise une connexion de contrôle distincte du checkout et vérifie le nombre total de commandes.

| Observation PostgreSQL | Outbox | Tentatives de publication | Notification | Tentatives de traitement |
|---|---|---:|---|---:|
| Après le checkout, six commandes | pending | 0 | pending | 0 |
| Broker arrêté | publishing | 1 | pending | 0 |
| Après échec, broker toujours arrêté | pending | 1 | pending | 0 |
| 1 000 ms depuis la commande de redémarrage | published | 2 | pending | 0 |
| 6 812 ms depuis la commande de redémarrage | published | 2 | completed | 1 |

Le worker a journalisé une occurrence de `Connection to broker lost` et trois de `Cannot connect`. Sur toute la série, cinq occurrences de `Connected to`, sept de `received` et six de `succeeded`. Le dispatcher n’a émis aucun journal (0 octet). La preuve de l’échec repose sur le retour à `pending` après une tentative et sur l’absence de traitement pendant la panne.

Le regroupement des notifications terminées par commande donne une seule ligne terminée pour chacun des identifiants 1 à 6. Les six lignes de commande sont présentes. Cette observation porte sur l’état PostgreSQL. Elle ne garantit pas une livraison unique par un fournisseur de messagerie. Une interruption entre publication et mise à jour de l’outbox reste possible. Une panne du Redis partagé du déploiement habituel peut aussi interrompre les sessions.

### Régression et reproduction PowerShell

Les **28 tests** de `python -m unittest discover` ont réussi en **9,770 s** dans la série complète. `pip check` n’a trouvé aucune dépendance cassée. Aucune correction applicative ni reconstruction d’image. Seul le dispositif de mesure a été ajusté. Gitleaks 8.30.0 a contrôlé les changements indexés, les fichiers suivis exportés depuis l’index et l’historique de toutes les références. Aucun secret détecté sur ces trois périmètres.

Depuis la racine du dépôt avec les images locales, les ports libres et Docker Desktop disponible, le script lance également les tests et supprime son projet et ses volumes dans un bloc `finally`.

```powershell
.venv\Scripts\python -m pip check
.venv\Scripts\python -u docs/factor9.py
```

Commandes de contrôle utilisées lors de l’enregistrement de cette validation. Pour une nouvelle mesure seule, le bloc précédent suffit.

```powershell
git add -- docs/factor9.py docs/part5-asynchronous-disposability.md
git diff --cached --check
$scanner = 'zricethezav/gitleaks:v8.30.0'
$repo = "type=bind,source=$($PWD.Path),target=/repo,readonly"
docker run --rm --network none --mount $repo -w /repo $scanner git --redact --pre-commit --staged .
if ($LASTEXITCODE) { throw 'Gitleaks index' }
$snapshot = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $snapshot | Out-Null
try {
    git checkout-index --all --prefix="$($snapshot.Replace('\','/'))/"
    if ($LASTEXITCODE) { throw 'Export index' }
    docker run --rm --network none --mount "type=bind,source=$snapshot,target=/scan,readonly" $scanner dir --redact /scan
    if ($LASTEXITCODE) { throw 'Gitleaks fichiers' }
} finally {
    if ((Split-Path (Resolve-Path $snapshot) -Parent) -eq $env:TEMP.TrimEnd('\')) {
        Remove-Item -LiteralPath $snapshot -Recurse -Force
    }
}
git commit -m "Document Part 4 Factor 9 measurements and isolated verification procedure"
$scanner = 'zricethezav/gitleaks:v8.30.0'
$repo = "type=bind,source=$($PWD.Path),target=/repo,readonly"
docker run --rm --network none --mount $repo -w /repo $scanner git --redact --log-opts="--all --full-history" .
if ($LASTEXITCODE) { throw 'Gitleaks historique' }
```
