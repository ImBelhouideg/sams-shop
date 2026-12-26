# Partie 3 — Factor 3: Config

## Résumé

Cette partie externalise les valeurs propres aux environnements de Sam's Shop sans modifier les fonctionnalités métier ni introduire PostgreSQL, Redis, Celery, Nginx ou Kubernetes. Le processus lit désormais la configuration depuis les variables d'environnement, valide les valeurs au démarrage et échoue clairement si une variable requise est absente ou invalide.

## Problèmes initiaux

La revue précédente montrait que `app.py` contenait directement :

- `DATABASE = os.path.join(BASE_DIR, "shop.db")` ;
- une clé applicative factice ;
- des placeholders ou valeurs email factices ;
- `PORT = 5000` ;
- un binding HTTP fixe ;
- l'emplacement de `shop.log`.

Ces valeurs empêchaient de porter le même build dans plusieurs environnements sans modifier le code. Les dictionnaires de sessions/paniers, les fonctions métier, SQLite et le serveur legacy Gunicorn restent hors périmètre de cette partie.

## Architecture de configuration

Le module `config.py` fournit une structure `AppConfig` et la fonction `load_config()`. Au démarrage :

1. `APP_ENV` doit être `dev`, `test` ou `prod`.
2. `SECRET_KEY` est obligatoire.
3. En `prod`, `SECRET_KEY` doit contenir au moins 32 caractères.
4. `PORT` doit être un entier compris entre 1 et 65535.
5. `DATABASE_URL` est obligatoire et doit utiliser le format `sqlite:///...`.
6. `LOG_LEVEL` doit appartenir aux niveaux Python autorisés.

L'application refuse le démarrage via une exception claire. Les valeurs sensibles ne sont jamais affichées par `load_config()`. `gunicorn_start.py` valide aussi la configuration avant de remplacer son propre processus par Gunicorn avec `os.execvp`, afin de préserver la propagation directe des signaux tels que SIGTERM.

## Référence des variables

| Variable | Usage | Sensibilité |
|---|---|---|
| `APP_ENV` | Sélectionne `dev`, `test` ou `prod` | Non sensible |
| `SECRET_KEY` | Clé secrète applicative | Sensible |
| `PORT` | Port interne Gunicorn | Non sensible |
| `DATABASE_URL` | Emplacement SQLite | Peut contenir des credentials selon le service futur |
| `EMAIL_HOST` | Hôte email simulé | Non sensible à faible risque |
| `EMAIL_USERNAME` | Identifiant email simulé | Personnel/sensible |
| `EMAIL_PASSWORD` | Mot de passe email simulé | Sensible |
| `LOG_LEVEL` | Niveau de logging | Non sensible |

Les fichiers `.env.example`, `.env.dev.example` et `.env.prod.example` contiennent uniquement des placeholders sûrs. Les fichiers locaux `.env.dev` et `.env.prod` sont ignorés par Git et Docker, sont générés par `scripts/generate_env.ps1`, et utilisent des secrets aléatoires distincts.

## Variables d'environnement versus secret managers

Les variables d'environnement rendent une configuration portable et rendent possible l'utilisation du même build dans plusieurs environnements. Elles restent toutefois accessibles au runtime via l'environnement du process, les paramètres d'invocation, certains outils d'inspection de container et les journaux mal conçus. Elles ne garantissent ni rotation, ni chiffrement centralisé, ni audit d'accès.

Un secret manager est préférable pour les secrets réels : chiffrement au repos, politiques d'accès fines, rotation, audit et injection au runtime. Les variables restent utiles comme mécanisme de transport entre le secret manager et le process, avec des valeurs qui ne sont pas copiées dans l'image ou les manifests.

## Docker

`Dockerfile` copie `config.py` et `gunicorn_start.py`, mais aucun fichier `.env`. Le launcher valide la configuration puis lance Gunicorn en mode exec sur `0.0.0.0:$PORT`, avec un seul worker. Le container reste non-root et utilise `appuser`.

Le script `release.ps1` accepte `EnvironmentFile`, `ContainerPort` et `HostPort`, mais ne stocke aucun contenu secret dans `.release/release.json`. Il conserve seulement le nom du fichier d'environnement. `run.ps1` accepte aussi une sélection d'environnement et passe le fichier à Docker avec `--env-file`.

## Tests fonctionnels et de configuration

Commande exécutée :

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Résultat réel :

```text
test_checkout_rejects_empty_cart ... ok
test_customer_can_add_update_and_remove_cart_items ... ok
test_checkout_saves_order_and_shows_confirmation ... ok
test_database_url_parsing ... ok
test_environment_specific_configuration ... ok
test_invalid_port_configuration ... ok
test_missing_required_configuration ... ok
test_prod_secret_too_short ... ok

Ran 8 tests in 0.595s

OK
```

Les tests définissent explicitement `APP_ENV`, `SECRET_KEY`, `PORT`, `DATABASE_URL` et `LOG_LEVEL` avant l'import de `app`. Les nouveaux tests couvrent les variables absentes, les ports invalides, les environnements distincts, les secrets prod trop courts et le parsing SQLite.

## Échec contrôlé sans configuration

L'image a été démarrée sans variables d'environnement :

```text
Configuration error: APP_ENV must be one of: dev, test, prod
MISSING_CONFIG_EXIT=2
```

Le démarrage échoue avant Gunicorn. Aucun secret ou URL complète n'est affiché.

## Build d'une image unique

Commit Part 3 implémentation :

```text
52576ee473e42ba7ad31bbf61b84d96ae8554aae
```

Révision finale documentée après le commit du rapport :

```text
309a234f366847beff53bb3bfd684c9e98e270f2
```

Build réel depuis cette révision finale :

```text
sams-shop:309a234f366847beff53bb3bfd684c9e98e270f2
sha256:dcddfbfa4222d5f3d85a72783a55f70488f8da2735531619d17d2d44245bb586
47606338 bytes / 45.4 MiB
OCI revision = 309a234f366847beff53bb3bfd684c9e98e270f2
OCI version = 309a234f366847beff53bb3bfd684c9e98e270f2
```

## Test development

Container : `sams-shop-dev`

```text
APP_ENV=dev
PORT=8081
DATABASE_PATH=/tmp/sams-shop-dev.db
LOG_LEVEL=DEBUG
HTTP_STATUS=200
URL=http://127.0.0.1:8081/
Image ID=sha256:dcddfbfa4222d5f3d85a72783a55f70488f8da2735531619d17d2d44245bb586
Publication=127.0.0.1:8081->8081/tcp
```

## Test simulated production

Container : `sams-shop-prod`

```text
APP_ENV=prod
PORT=8082
DATABASE_PATH=/tmp/sams-shop-prod.db
LOG_LEVEL=INFO
HTTP_STATUS=200
URL=http://127.0.0.1:8082/
Image ID=sha256:dcddfbfa4222d5f3d85a72783a55f70488f8da2735531619d17d2d44245bb586
Publication=127.0.0.1:8082->8082/tcp
```

C'est une simulation locale, pas un déploiement production réel. Les deux containers ont démarré avec la même image ID sans rebuild et ont utilisé des ports internes distincts et des emplacements SQLite distincts. Aucun rebuild n'a été effectué pour passer d'une configuration à l'autre.

Les deux containers ont retourné l'identité non-root :

```text
uid=100(appuser) gid=101(appgroup)
```

## Gitleaks

Scanner : Gitleaks Docker officiel, version explicitement épinglée `v8.30.0`, image `zricethezav/gitleaks:v8.30.0`.

Version vérifiée :

```text
v8.30.0
```

Scan staged avant commit :

```text
0 commits scanned
scanned ~9612 bytes (9.61 KB)
no leaks found
exit code : 0
```

Scan des fichiers courants trackés par l'index :

```text
scanned ~82982 bytes (82.98 KB)
no leaks found
exit code : 0
```

Scan de tout l'historique local après le commit :

```text
9 commits scanned
scanned ~94793 bytes (94.79 KB)
no leaks found
exit code : 0
```

Les anciens literals étaient des placeholders legacy factices remplacés avant la baseline legacy. Ils ne sont pas des credentials réels. La revue du dépôt confirme qu'aucun `.env.dev`, `.env.prod`, `shop.db`, `shop.log`, `.venv` ou artefact généré n'est tracké.

## Secret history

Supprimer un mot de passe du fichier courant ne supprime pas ses occurrences précédentes de Git. Un clone peut retrouver l'objet via les commits, tags, branches ou reflogs. `.gitignore` seul ne protège pas contre un commit accidentel et ne nettoie pas l'historique existant. Sans autorisation explicite, ce laboratoire ne réécrit pas l'historique ni ne supprime le tag legacy.

Si une vraie credential était trouvée, elle ne serait jamais affichée ici : son emplacement serait documenté, puis la credential serait immédiatement révoquée/rotated avant toute action Git corrective.

## Limitations résiduelles

- Les sessions et paniers restent dans des dictionnaires de process.
- SQLite reste local dans le container ou dans `/tmp` selon la configuration.
- Les trois environnements locaux restent des configurations de laboratoire, pas une preuve de production réelle.
- Les processus peuvent exposer les variables via `/proc/<pid>/environ`, les outils d'inspection du container ou les dumps de process.
- Les commandes de build peuvent voir les chemins de fichiers d'environnement mais pas leurs valeurs dans les métadonnées de release.
- Les logs actuels restent limités à leur comportement legacy et peuvent encore contenir des données personnelles dans certains flux.
- Aucun Redis, PostgreSQL, Celery, Néginx, Kubernetes ou CI/CD n'a été introduit.

## Commandes reproductibles

```powershell
docker run --rm zricethezav/gitleaks:v8.30.0 version
.\.venv\Scripts\python.exe -m unittest discover -v
.\scripts\generate_env.ps1
.\scripts\build.ps1

docker rm -f sams-shop-dev sams-shop-prod
$tag="sams-shop:$(git rev-parse HEAD)"
docker run --detach --name sams-shop-dev --env-file .env.dev --publish 127.0.0.1:8081:8081 $tag
docker run --detach --name sams-shop-prod --env-file .env.prod --publish 127.0.0.1:8082:8082 $tag

curl.exe --fail --silent --show-error --output NUL --write-out "%{http_code}`n" http://127.0.0.1:8081/
curl.exe --fail --silent --show-error --output NUL --write-out "%{http_code}`n" http://127.0.0.1:8082/

docker run --rm $tag
```
