# Sam's Shop — Partie 2 : Codebase, Dépendances et Build/Release/Run

## 1. Objectif

Cette partie implémente les facteurs 1, 2 et 5 de la Twelve-Factor App pour Sam's Shop : gestion Git du codebase, déclaration reproductible des dépendances et séparation Build / Release / Run avec une image de production. Les corrections liées aux facteurs 6, 10 ou 11 ne sont pas introduites : SQLite, les sessions/paniers en mémoire, le stockage local du log et les autres limitations héritées restent volontairement présents.

## 2. Git repository setup

Le workspace ne contenait initialement aucun dépôt Git. Git a été initialisé à la racine du projet. Le fichier `.gitignore` exclut notamment :

- `.venv/` et les autres environnements virtuels ;
- `__pycache__/`, `*.pyc` et les caches Python ;
- `*.db`, `*.sqlite`, `*.sqlite3` et `*.log` ;
- `.env` et les fichiers de secrets ;
- `.release/` et les artefacts générés par les tests/builds.

Avant le staging du legacy, les littéraux factices semblant être des credentials ont été remplacés par des placeholders clairement non secrets : `NON_SECRET_DEVELOPMENT_PLACEHOLDER`, `EMAIL_HOST_PLACEHOLDER`, `EMAIL_USERNAME_PLACEHOLDER` et `EMAIL_PASSWORD_PLACEHOLDER`. Cette modification ne change pas le comportement fonctionnel. L'audit original reste conservé dans `docs/audit-ai.md`, qui fait partie de la baseline locale.

Un scan des fichiers staged a recherché les patterns de password, secret, clé API, token, SMTP et adresse e-mail personnelle. Aucun fichier runtime (`shop.db`, `shop.log`) ni `.venv` n'a été staged.

## 3. Commit legacy et tag

La révision initiale a été enregistrée avant les fichiers Docker et de packaging avec le message `Preserve v0.1.0 legacy Sam Shop application`, puis taguée localement `v0.1.0-legacy`. Aucun push n'a été effectué.

SHA legacy réel obtenu lors de l'opération :

```text
2ecb2ad03aa9460a7119af1e11d0c24c226ee947
v0.1.0-legacy
```

## 4. Dépendances Python

L'environnement virtuel existant utilise :

- Python 3.12.10 ;
- pip 26.3.1 ;
- Flask 3.1.3.

Les dépendances exactes du fichier `requirements.txt` sont :

| Package | Version | Rôle |
|---|---:|---|
| blinker | 1.9.0 | Signaux intégrés utilisés par Flask et ses extensions |
| click | 8.5.1 | CLI Flask et dépendance de framework |
| Flask | 3.1.3 | Framework web runtime |
| gunicorn | 23.0.0 | Serveur WSGI production Linux |
| itsdangerous | 2.2.0 | Signature et utilitaires Flask |
| Jinja2 | 3.1.6 | Templates HTML |
| MarkupSafe | 3.0.4 | Échappement HTML Jinja |
| packaging | 26.4 | Versioning requis par Gunicorn |
| Werkzeug | 3.1.9 | WSGI toolkit utilisé par Flask |

Gunicorn 23.0.0 est compatible avec Python 3.12 et fournit le serveur Linux utilisé dans le container. Flask 3.1.3 a été installé dans l'environnement initial avant la déclaration du manifest ; toutes les dépendances ont été gelées dans la même configuration.

Vérification réelle avant packaging :

```text
No broken requirements found.
```

Aucun package non lié à Flask, Gunicorn ou leurs dépendances n'est ajouté.

## 5. Dockerfile expliqué instruction par instruction

- `FROM python:3.12.10-slim@sha256:97983fa8cc88343512862c62307159a82261c3528dc025f79e5a3f7af43e50b4` utilise une image officielle Python 3.12 slim explicitement versionnée et épingle aussi un digest AMD64 vérifié par `docker manifest inspect`.
- `ARG SOURCE_REVISION` et `ARG VERSION` reçoivent le SHA Git complet depuis le script de build.
- Les labels OCI `org.opencontainers.image.revision` et `org.opencontainers.image.version` permettent de retrouver la source exacte et la version de l'image.
- `ENV PYTHONDONTWRITEBYTECODE=1` évite les fichiers `.pyc` et `PYTHONUNBUFFERED=1` envoie les sorties Python immédiatement.
- `WORKDIR /app` définit le dossier applicatif.
- `COPY requirements.txt` précède `RUN pip install` pour maximiser le cache Docker des dépendances.
- `--no-cache-dir` empêche pip de conserver son cache dans la couche finale.
- La copie séparée de `app.py`, `static/` et `templates/` évite d'importer les fichiers locaux ignorés.
- `addgroup/adduser` créent un utilisateur système non-root.
- `chown -R appuser:appgroup /app` permet au processus non-root de créer `shop.db` et `shop.log` sous `/app` malgré les habitudes SQLite/log legacy.
- `EXPOSE 8080` documente le port interne ; il n'ouvre pas seul le port réseau.
- `CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "app:app"]` utilise le mode exec, lie Gunicorn à `0.0.0.0:8080` et démarre un seul worker.

## 6. `.dockerignore`

`.dockerignore` exclut Git, `.venv`, les caches Python, les bases SQLite, les logs, `.env`, les secrets, les résultats de tests et les artefacts de build. Ainsi, aucun `shop.db`, `shop.log`, secret local ou environnement virtuel n'est copié dans l'image.

## 7. Build, Release et Run

### Build

`scripts/build.ps1` vérifie que Git est propre, obtient le SHA Git complet, puis construit :

```powershell
sams-shop:<SHA_GIT_COMPLET>
```

Il refuse les modifications tracked ou untracked de l'état Git. Les labels OCI reçoivent le même SHA complet. Le build utilise uniquement le commit courant, jamais un tag mutable `latest` comme version applicative.

### Release

`scripts/release.ps1` ne rebuild pas. Il relit l'image taguée par le SHA courant, récupère son image ID Docker, puis écrit `.release/release.json` avec :

- image name et tag ;
- image ID sélectionné ;
- SHA Git complet ;
- nombre de workers Gunicorn ;
- port interne et port hôte.

Ces métadonnées sont générées localement et ignorées par Git.

### Run

`scripts/run.ps1` lit `.release/release.json` et démarre exactement l'image ID enregistrée. Il publie uniquement `127.0.0.1:8080` vers le port container `8080`. Le script ne copie ni ne modifie aucun fichier dans le container.

## 8. Image versioning

La version applicative de l'image est le SHA Git complet. Cela évite des tags ambigus comme `latest`, permet de relancer une release exacte et fournit la même valeur dans le label OCI `revision`. Le tag legacy reste localement disponible comme référence humaine, mais n'est pas utilisé comme tag d'image final pour le build de cette partie.

L'image ne doit pas être reconstruite pendant Release : le même image ID doit être enregistré puis lancé.

## 9. Risques de `latest` tags

Une image `latest` peut être remplacée sans changement visible de version. Deux machines peuvent obtenir des contenus différents, les rollbacks deviennent difficiles et les décisions de release ne peuvent pas être reliées à un commit. Pour cette raison, les scripts utilisent le SHA complet et ne créent pas de tag `latest`.

## 10. Clone reproductibilité

Après commit des corrections de scripts, la vérification a cloné le dépôt local dans un répertoire temporaire sous `%TEMP%`, exécuté `scripts/build.ps1` dans ce clone, puis démarré un container distinct sur le port hôte `18080`.

Résultats réels :

```text
CLONE_SHA=6402573ceb16c82d43ac48b9da166284cbdfb538
Clone : C:\Users\Administrateur\AppData\Local\Temp\sam-shop-clone-6096
StatusCode : 200
Url : http://127.0.0.1:18080/
CLONE_STATUS=Up 2 seconds
CLONE_PORTS=127.0.0.1:18080->8080/tcp
CLONE_NAME=sams-shop-clone-test
```

Le container temporaire `sams-shop-clone-test` a été supprimé et le répertoire temporaire cloné a été supprimé après le test. Aucun container, volume ou image associé à des projets non liés n'a été supprimé.

## 11. Outputs actuels vérifiés

### Tests unitaires existants

Commande exécutée :

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Sortie réelle :

```text
test_checkout_rejects_empty_cart (test_app.ShopFunctionalTests.test_checkout_rejects_empty_cart) ... ok
test_checkout_saves_order_and_shows_confirmation (test_app.ShopFunctionalTests.test_checkout_saves_order_and_shows_confirmation) ... ok
test_customer_can_add_update_and_remove_cart_items (test_app.ShopFunctionalTests.test_customer_can_add_update_and_remove_cart_items) ... ok

----------------------------------------------------------------------
Ran 3 tests in 1.793s

OK
```

Le test checkout simule le délai email via `patch.object` et ne mesure pas le délai synchrone réel de cinq secondes.

### Docker engine

Commandes exécutées :

```powershell
docker version
docker info
docker ps
```

Résultat : Docker Desktop Linux Engine disponible, Docker Server version `29.5.3`, `docker ps` réussi avec une liste actuellement active. `docker info` a confirmé Linux/amd64, Docker Desktop, 8 CPUs et 7.66 GiB mémoire.

### Révision Git finale

```text
6402573ceb16c82d43ac48b9da166284cbdfb538
```

La révision est propre avant le build final. Des commits intermédiaires ont été nécessaires pour corriger deux scripts :

- `601fff25d9481e8a40ad28f0a6aa2a95507b188d` corrige le comportement de `run.ps1` lorsqu'un container nommé n'existe pas encore.
- `6402573ceb16c82d43ac48b9da166284cbdfb538` corrige l'écriture atomique de `.release/release.json` dans `release.ps1`.

### Image Docker finale

Commande de build exécutée :

```powershell
.\scripts\build.ps1
```

Résultats réels :

```text
BUILD_IMAGE=sams-shop:6402573ceb16c82d43ac48b9da166284cbdfb538
BUILD_IMAGE_ID=sha256:d11205492263fc753996ebbf480f273cb2af0a9037328783e3de14de63e21bcd
BUILD_COMMIT=6402573ceb16c82d43ac48b9da166284cbdfb538
Image size: 47603101 bytes / 45.4 MiB
OCI revision: 6402573ceb16c82d43ac48b9da166284cbdfb538
OCI version: 6402573ceb16c82d43ac48b9da166284cbdfb538
```

La taille provient de `docker inspect` sur l'image. Le label OCI `revision` correspond exactement au SHA Git utilisé pour construire l'image.

### Release et Run

Commandes exécutées :

```powershell
.\scripts\release.ps1
.\scripts\run.ps1
```

Résultats réels :

```text
RELEASE_IMAGE_TAG=sams-shop:6402573ceb16c82d43ac48b9da166284cbdfb538
RELEASE_IMAGE_ID=sha256:d11205492263fc753996ebbf480f273cb2af0a9037328783e3de14de63e21bcd
RELEASE_COMMIT=6402573ceb16c82d43ac48b9da166284cbdfb538
CONTAINER_ID=4bd9710ac9027d50cf63da6b0a50db1202c70f2c5ca35741c62081f295d8c774
LOCAL_URL=http://127.0.0.1:8080
```

Le container est démarré sous le nom `sams-shop` avec la publication `127.0.0.1:8080->8080/tcp`.

### HTTP, utilisateur et statut

Commande et résultats :

```text
GET http://127.0.0.1:8080/ -> 200
Content-Type: text/html; charset=utf-8
Runtime identity: uid=100(appuser) gid=101(appgroup)
Container: Up About a minute, 127.0.0.1:8080->8080/tcp
Gunicorn: Listening at http://0.0.0.0:8080
```

Gunicorn a démarré avec 1 worker. Les logs ont montré le boot du worker synchrone sous l'utilisateur configuré par le Dockerfile.

## 12. Sources officielles

- Docker Official Images, Python: https://hub.docker.com/_/python
- Python Docker image tags and versions: https://docs.python.org/3/using/docker.html
- Flask 3.1.3: https://pypi.org/project/Flask/3.1.3/
- Gunicorn 23.0.0: https://docs.gunicorn.org/en/23.0.0/ ; https://pypi.org/project/gunicorn/23.0.0/
- Werkzeug 3.1.9: https://pypi.org/project/Werkzeug/3.1.9/
- Jinja2 3.1.6: https://pypi.org/project/Jinja2/3.1.6/
- pip requirements format: https://pip.pypa.io/en/stable/reference/requirements-file-format/
- OCI image annotations: https://specs.opencontainers.org/image-spec/annotations/

## 13. Limitations résiduelles

Cette partie ne change pas les limites héritées de l'audit :

- les sessions/paniers restent dans des dictionnaires globaux de process ;
- SQLite reste un fichier local du container et sera perdu avec son filesystem ;
- le serveur applicatif est remplacé par Gunicorn, mais le nombre de workers reste limité à un ;
- aucun Redis, PostgreSQL, Celery, Nginx, Kubernetes ou CI/CD n'est ajouté ;
- l'initialisation SQLite reste liée à l'import applicatif ;
- le log reste local dans `shop.log` pour cette phase ;
- aucune sécurité session distribuée, migration, clé d'idempotence ou shutdown graceful n'est introduite.

### Résultat final de reprise Docker

Après reprise avec Docker Desktop disponible, l'image finale a été reconstruite depuis la révision documentée :

```text
Git revision: cef38f5679833b9108cb8ec28fbe0aa6d61caeba
Image: sams-shop:cef38f5679833b9108cb8ec28fbe0aa6d61caeba
Image ID: sha256:a6437bcc5b6aa54955caababa5c3d74f2a0619649b4f0afb2ec413f1d9db6ebf
Image size: 47603028 bytes / 45.4 MiB
OCI revision: cef38f5679833b9108cb8ec28fbe0aa6d61caeba
OCI version: cef38f5679833b9108cb8ec28fbe0aa6d61caeba
Catalog URL: http://127.0.0.1:8080/
HTTP status: 200
Runtime user: uid=100(appuser) gid=101(appgroup)
Container status: Up, ports 127.0.0.1:8080->8080/tcp
```
