# Partie 3 — Facteur 4 : Backing Services

## Résumé

Cette partie remplace la persistance locale SQLite de Sam's Shop par PostgreSQL et ajoute Redis comme cache partagé du catalogue. Les sessions et paniers restent en mémoire dans cette phase.

## Architecture initiale SQLite

Avant cette migration, `app.py` ouvrait `shop.db` via SQLite. Les données locales étaient placées dans le filesystem applicatif et les tests substituaient temporairement `shop.DATABASE`. Ce modèle n'était pas portable entre containers et ne constituait pas un backing service externe indépendant.

## PostgreSQL

- Image: `postgres:17.6`, tag explicite.
- Driver: Psycopg 3.3.11, module binaire 3.3.11.
- `DATABASE_URL` est la seule source de connexion PostgreSQL.
- Les requêtes applicatives utilisent `%s` et les paramètres séparés.
- Les montants sont stockés en `NUMERIC(12, 2)` et calculés en Python avec `Decimal`.
- Les tables `orders` et `order_items` utilisent des clés étrangères PostgreSQL.
- Les erreurs de connexion sont masquées dans les réponses sans afficher l'URL complète.

Le schéma initial contient `products`, `orders` et `order_items`. Aucun historique SQLite n'a été migré vers PostgreSQL dans cette partie : seulement le schéma et les six produits de démonstration sont recréés. Les données SQLite locales peuvent rester pour référence mais ne sont pas trackées.

## Redis

- Image: `redis:7.4.2`, tag explicite.
- Client Python: `redis==8.2.1`.
- `REDIS_URL` est la seule source de connexion Redis.
- `CACHE_TTL` contrôle l'expiration du catalogue.
- La clé inclut un namespace dérivé de `DATABASE_URL`, afin d'éviter les fuites entre deux bases pendant le Swap Test.
- Comportement de panne: la lecture retourne l'erreur Redis au code applicatif, qui journalise un avertissement puis interroge PostgreSQL. Les erreurs ne sont pas transformées en succès silencieux.

Redis utilise AOF avec `appendonly yes` et `appendfsync everysec`. Cet choix conserve les écritures de cache sur redémarrage mais reste une donnée cache reconstructible à partir de PostgreSQL.

## Docker Compose

Compose utilise :

- `postgres:17.6` avec le volume nommé `postgres_data` ;
- `redis:7.4.2` avec le volume nommé `redis_data` ;
- `web` sur l'image Sam's Shop taguée par le SHA Git ;
- un réseau privé `sams_shop_net` ;
- publication seulement de `127.0.0.1:8080:8080` pour le web ;
- aucun port PostgreSQL ou Redis publié sur l'hôte ;
- health checks PostgreSQL/Redis ;
- le service one-shot `init-db` avant le démarrage du web.

## Versions vérifiées

- PostgreSQL: `17.6`, digest manifest vérifié localement.
- Redis: `7.4.2`, digest manifest vérifié localement.
- Psycopg: `3.3.11`.
- psycopg-binary: `3.3.11`.
- redis-py: `8.2.1`.
- Flask: `3.1.3`.
- Gunicorn: `23.0.0`.

## Résultats des tests

La suite réelle exécutée contenait 15 tests :

- 3 tests fonctionnels existants : réussis.
- Configuration: tests PostgreSQL/Redis : réussis.
- PostgreSQL connectivity/product retrieval : réussi.
- Exact monetary calculation/order creation : réussi.
- Transaction rollback : réussi.
- Foreign key integrity : réussi.
- Redis connectivity/cache hit/miss/expiration : réussi.
- Controlled Redis unavailable behavior : réussi.

Sortie réelle finale: `Ran 15 tests ... OK`.

## Swap Test

Le test utilise des namespaces Redis dépendants de l'URL PostgreSQL complète et deux bases séparées. La procédure prévue insère `SWAP_TEST_PRODUCT_A` puis `SWAP_TEST_PRODUCT_B`, change seulement `DATABASE_URL`, recrée le web sans rebuild, puis vérifie que les catalogues sont séparés. Les commandes exactes et résultats seront ajoutés après exécution locale.

## Résultats Docker Compose

La première vérification Compose doit être lancée avec `docker-compose`, car l'environnement Windows fournit Docker Compose standalone v5.1.4 et non la sous-commande `docker compose`.

## Sécurité et Gitleaks

Les `.env` réels sont ignorés. Les volumes PostgreSQL/Redis sont des volumes Docker et ne sont pas copiés dans Git. Les données clients, `*.db`, `*.sqlite*` et `*.log` restent hors Git. Aucun secret ne doit être placé dans `compose.yaml` ou `Dockerfile`.

## Limitations résiduelles

- Les sessions et paniers restent en mémoire.
- Les migrations restent uniquement des `CREATE TABLE IF NOT EXISTS` et seeds repeatables.
- Redis ne migre pas les sessions.
- Aucun replica web, Nginx, Celery, Kubernetes ou CI/CD n'est ajouté.
- PostgreSQL/Redis sont des services locaux/Compose, pas une preuve de haute disponibilité production.

## Références officielles

- PostgreSQL Docker Official Image: https://hub.docker.com/_/postgres
- Redis Docker Official Image: https://hub.docker.com/_/redis
- Psycopg 3.3.11: https://www.psycopg.org/psycopg3/docs/
- redis-py 8.2.1: https://redis.readthedocs.io/
- Docker Compose: https://docs.docker.com/compose/

## Résultats réels vérifiés

### Docker image

```text
Tag: sams-shop:0efe171e9c119e5c729d01e5ef1256f9a6f957fe
Image ID: sha256:3a8fa012786d3b9db47c0239c1c25f479279dcd599c479b16bf57f71976d308c
Size: 54518201 bytes / 51.99 MiB
OCI revision: 0efe171e9c119e5c729d01e5ef1256f9a6f957fe
```

### Compose

PostgreSQL 17.6, Redis 7.4.2 et web ont démarré avec Docker Compose standalone. PostgreSQL et Redis ont été healthy. La requête du catalogue a retourné HTTP 200 sur `127.0.0.1:8080`. Le conteneur web utilise `uid=100(appuser)`.

```text
Postgres: Up (healthy)
Redis: Up (healthy)
Web: Up, 127.0.0.1:8080->8080/tcp
Product count: 6
Redis ping: PONG
Catalog key: sams-shop:<database-namespace>:catalog:v1
```

Un checkout avec une session a créé une commande et une ligne dans PostgreSQL. Après redémarrage du seul conteneur web, le catalogue retournait HTTP 200 et les compteurs PostgreSQL restaient à une commande et une ligne.

### Swap Test réel

Deux PostgreSQL indépendants ont été initialisés avec des volumes Docker distincts :

```text
Database A product: SWAP_TEST_PRODUCT_A
Database B product: SWAP_TEST_PRODUCT_B
Image A: sha256:3a8fa012786d3b9db47c0239c1c25f479279dcd599c479b16bf57f71976d308c
Image B: sha256:3a8fa012786d3b9db47c0239c1c25f479279dcd599c479b16bf57f71976d308c
Back to A: SWAP_TEST_PRODUCT_A present, no SWAP_TEST_PRODUCT_B present
```

Le conteneur web a été recréé pour changer seulement `DATABASE_URL`. Aucun rebuild n'a été effectué. Les clés Redis ont utilisé un namespace dérivé de la URL PostgreSQL, empêchant que le catalogue A soit renvoyé depuis Redis lorsqu'on bascule sur B.

## Commandes reproductibles principales

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
.\scripts\build.ps1
Get-Content .env.prod | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }
$env:SAM_SHOP_IMAGE="sams-shop:$(git rev-parse HEAD)"
docker-compose -f compose.yaml up -d
docker-compose -f compose.yaml ps
curl.exe --fail --silent --show-error --output NUL --write-out "%{http_code}`n" http://127.0.0.1:8080/
```

## Résultat final HEAD

```text
Commit: 19216218f451a45f083138f767d395daa016c1f6
Image: sams-shop:19216218f451a45f083138f767d395daa016c1f6
Image ID: sha256:fe86ac780c2f9a0ef4997382a7c14064e6a20bc5b0d7a43e37e64873b319dc4d
Tests: 15 passed
Compose web: HTTP 200 at http://127.0.0.1:8080/
OCI revision: 19216218f451a45f083138f767d395daa016c1f6
```
