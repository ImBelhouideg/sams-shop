# Partie 5 — Asynchronous Workers et Disposability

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

## Limites restantes

- Pas de provider email réel ni idempotence externe provider.
- Pas de exactly-once delivery.
- Crash après publication Celery avant mise à jour de l'outbox reste possible.
- Redis est partagé entre état web, cache et broker.
- Le test abrupt worker, broker indépendant et graceful in-flight web ne sont pas tous automatisés dans cette partie; ils nécessitent une orchestration isolée supplémentaire.
- Un test formel de in-flight Gunicorn request n'est pas disponible sans un mécanisme isolé sans endpoint artificiel dans l'application normale.
