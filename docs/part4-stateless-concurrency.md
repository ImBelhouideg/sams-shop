# Partie 4 — Facteurs 6, 7 et 8 : Processes, Port Binding et Concurrency

## Architecture initiale stateful

Avant cette partie, les sessions et paniers étaient conservés dans les dictionnaires globaux `SESSIONS` et `CARTS` de chaque process Python. Ces structures perdaient leur contenu au redémarrage et divergeaient entre replicas. Elles ont été supprimées.

## Architecture stateless

Les process web ne conservent plus le panier ou la session comme état métier local. Les identifiants de session sont des tokens aléatoires de 64 caractères hexadécimaux conservés dans le cookie `sam_shop_session`.

### Redis data model

- Session: `sams-shop:sessions:<session-id>` en hash avec `created_at` et une clé d'idempotence checkout.
- Panier: `sams-shop:carts:<session-id>` en hash, champ produit, valeur quantité.
- Catalogue: namespace séparé dérivé de `DATABASE_URL`.
- TTL session: `SESSION_TTL`, valeur locale 86400 secondes.
- TTL panier: `CART_TTL`, valeur locale 604800 secondes.
- TTL catalogue: `CACHE_TTL`, valeur locale 60 secondes.

Redis utilise AOF avec `appendonly yes` et `appendfsync everysec`. Cela améliore la reprise après redémarrage Redis mais n'est pas une garantie durable transactionnelle pour les commandes. Les sessions/paniers restent des données expirables. Une perte Redis peut produire une indisponibilité contrôlée plutôt qu'un fallback silencieux vers un dictionnaire Python.

## Atomic cart operations

Les changements de quantité utilisent des scripts Lua Redis avec `HGET`, `HSET`, `HDEL` et `EXPIRE`. Chaque opération applique la limite maximale de 99 côté Redis, évitant les lost updates entre replicas. Les cookies invalides provoquent la création d'une nouvelle session Redis.

## Checkout idempotency

Chaque session possède une clé d'idempotence PostgreSQL persistée dans Redis. La table `orders` contient `idempotency_key` et un index unique. Le checkout insère l'ordre avec `ON CONFLICT` dans une transaction avec ses lignes. Une même clé retourne l'ordre existant au lieu de créer un doublon. Si Redis échoue après le commit PostgreSQL lors du nettoyage du panier, l'ordre reste durable et l'erreur est journalisée sans rollback de la commande.

## Port Binding et concurrence

Gunicorn reste le serveur HTTP autonome, lie `0.0.0.0:$PORT` et reçoit `SIGTERM` directement grâce à `os.execvp` sans shell wrapper. `WEB_CONCURRENCY` vaut 2 par défaut et accepte une valeur entre 1 et 64.

Chaque process expose `X-Instance-ID`, dérivé d'un identifiant random non sensible propre au process.

## Health endpoints

- `/health/live` retourne 200 sans dépendre de PostgreSQL ou Redis.
- `/health/ready` vérifie PostgreSQL avec un timeout de connexion de 2 secondes puis Redis avec des timeouts socket de 2 secondes.
- Tout échec requis retourne 503.

Résultat réel lors de l'arrêt Redis: readiness 503. Après redémarrage Redis: readiness 200.

## Nginx

Nginx `1.27.5` publie `127.0.0.1:8080` et utilise round-robin sur le service Docker `web:8080`. Aucun sticky session ou `ip_hash` n'est utilisé. POST ne sont pas retryés automatiquement par la configuration en plus du choix défini avec `proxy_next_upstream_tries 1`. Cookies et redirects sont conservés via proxy HTTP standard.

## Build et déploiement

Commit implementation: `2fac98007382b2a462afe2805616d6327daed8cb`.

Image réelle:

```text
sams-shop:2fac98007382b2a462afe2805616d6327daed8cb
sha256:66ada93b93ef16cd9b1c1f84edcb6d289574e5c801bbe83fdc944a3a8df7d310
54521941 bytes / 52 MiB
OCI revision = 2fac98007382b2a462afe2805616d6327daed8cb
```

Les trois replicas web avaient la même image ID. PostgreSQL, Redis et Nginx étaient healthy/running.

## Résultats des tests

Commande réelle:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Résultat réel: 25 tests découverts, 25 réussis, 0 échec. Les tests couvrent les sessions Redis, le cross-instance cart, les expirations, les quantités atomiques, Redis indisponible, idempotence, liveness/readiness et configuration du binding/worker.

## Stateless Test réel

Avec un unique cookie jar:

- Le catalogue via Nginx était accessible.
- La valeur du cookie n'a pas été affichée.
- Le produit Canvas Tote Bag a été ajouté.
- Le panier a été récupéré avec le même cookie via Nginx.
- La quantité a été mise à 3.
- Les deux replicas web ont été redémarrés sans redémarrer PostgreSQL ou Redis.
- Le panier contenait encore `value="3"` après restart.

Le résultat démontre que la session/panier survit au restart des replicas web grâce à Redis.

## Distribution avec deux replicas

20 requêtes GET séquentielles via Nginx:

```text
HTTP 200: 20
HTTP failures: 0
X-Instance-ID 67cadca16b11: 4
X-Instance-ID ab4e05e4270f: 6
X-Instance-ID b6780c2dfe42: 10
```

Plusieurs IDs représentent Gunicorn workers répartis sur les deux replicas. Cette mesure n'affirme pas une égalité parfaite.

## Distribution avec trois replicas

Après `docker-compose up -d --scale web=3`, 20 requêtes GET:

```text
HTTP 200: 20
HTTP failures: 0
X-Instance-ID 1eafec8912f2: 7
X-Instance-ID 703c399fb787: 4
X-Instance-ID 7101427b890d: 5
X-Instance-ID b5e39ccc812f: 2
X-Instance-ID ee2250f2390a: 2
```

La troisième replica recevait des requêtes. Les IDs supplémentaires représentent les workers Gunicorn.

## Replica Failure Test réel

Avec trois replicas et un cookie contenant le panier:

- `lab4-twelve-factor-app-web-1` a été arrêté.
- 20 requêtes ont été envoyées via Nginx: 19 HTTP 200 et 1 connexion/HTTP failure temporaire pendant la transition.
- La réplique arrêtée ne doit pas être appelée comme preuve de zéro downtime.
- Le panier contenait encore la quantité 3 après le test.
- `web-1` a été redémarré.
- Les requêtes suivantes ont montré des IDs incluant les replicas restaurées/workers actifs.

Aucune perte d'état Redis ni perte de panier n'a été observée.

## Gitleaks

Gitleaks v8.30.0 a été utilisé via l'image officielle `zricethezav/gitleaks:v8.30.0`.

```text
Staged changes: no leaks found, exit 0
Tracked current snapshot: no leaks found, exit 0
Complete Git history: 15 commits scanned, no leaks found, exit 0
Broad workspace no-git scan: 4 findings in untracked ignored .env.dev/.env.prod
```

Les quatre résultats du broad scan correspondaient aux secrets locaux générés dans les fichiers ignorés `.env.dev` et `.env.prod`, pas à des credentials réels externes. Ces deux fichiers ont été supprimés après les tests. Ils ne sont ni trackés ni présents dans l'historique. Les fichiers `.env*.example` restent des placeholders sûrs.

## Limitations résiduelles

- Redis session/cart state reste dépendant du volume Redis, du TTL et des sauvegardes AOF locales.
- PostgreSQL reste le seul système durable d'ordres.
- La suppression du panier après checkout peut échouer après commit sans rollback de l'ordre; la commande reste identifiable par idempotency key.
- La simulation email reste synchrone.
- Aucun graceful shutdown complet de Partie 5 n'est ajouté.
- L'horizontale scaling repose sur Docker Compose, pas Kubernetes.
- La distribution round-robin peut encore être observée au niveau des workers Gunicorn plutôt qu'un seul ID par replica.

## Commandes reproductibles

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\scripts\build.ps1
Get-Content .env.prod | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }
$env:SAM_SHOP_IMAGE="sams-shop:$(git rev-parse HEAD)"
docker-compose -f compose.yaml up -d --scale web=2
curl.exe --fail http://127.0.0.1:8080/
curl.exe --fail http://127.0.0.1:8080/health/live
curl.exe --fail http://127.0.0.1:8080/health/ready

docker-compose -f compose.yaml up -d --scale web=3
```

## Références officielles

- Gunicorn: https://docs.gunicorn.org/
- Redis Python: https://redis.readthedocs.io/
- Redis Lua scripts: https://redis.io/docs/latest/develop/programmability/eval-intro/
- Nginx upstream module: https://nginx.org/en/docs/http/ngx_http_upstream_module.html
- Nginx Docker official image: https://hub.docker.com/_/nginx
