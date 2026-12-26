# Sam's Shop

## Installation et tests

Depuis la racine, utiliser PowerShell, Python 3.12, Docker Desktop et `docker-compose` v5.1.4. Libérer les ports de test 15432 et 16379 ou attendre la fin du processus qui les utilise. Le lanceur crée ses propres conteneurs jetables et ne touche pas aux services déjà présents.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts\tests.py
```

## Une seule construction pour les deux environnements

Si l’image validée est déjà présente, passer directement au déploiement. Pour reconstruire exactement la révision de référence sur une autre machine, utiliser un répertoire de travail Git distinct et propre. L'identifiant local peut changer à la reconstruction.

```powershell
git worktree add --detach ..\shop-release 401581faee1ce0ddbc6294d7a34d916643664f04
Push-Location ..\shop-release
try { .\scripts\build.ps1 } finally { Pop-Location }
```

## Déploiement local

Utiliser une nouvelle console sans variables de connexion héritées. Le générateur conserve les fichiers existants. Le script de déploiement attend PostgreSQL et Redis, lance successivement la migration et le peuplement, puis démarre les services. Il s'arrête en cas d'échec. Pour une base ancienne, lire la [procédure d’adoption](docs/part5-parity-logs-admin.md) avant toute intervention.

```powershell
$env:SAM_SHOP_IMAGE = "sams-shop:401581faee1ce0ddbc6294d7a34d916643664f04"
.\scripts\generate_env.ps1
.\scripts\shop.ps1 dev deploy
.\scripts\shop.ps1 prod deploy
.\scripts\shop.ps1 dev status
.\scripts\shop.ps1 prod status
.\.venv\Scripts\python.exe docs\verify5.py
.\.venv\Scripts\python.exe docs\check5.py
```

Les deux sites écoutent sur [18091](http://127.0.0.1:18091) et [18092](http://127.0.0.1:18092). Le vérificateur crée une commande synthétique par site et redémarre leurs réplicas web. Réserver son usage au laboratoire. Les notifications sont simulées. Le changement d’environnement réutilise l’image déjà construite.

## Commandes indépendantes

```powershell
.\scripts\shop.ps1 dev migrate
.\scripts\shop.ps1 dev seed
.\scripts\shop.ps1 prod logs
.\scripts\shop.ps1 dev restart-web
$env:SHOP_CONFIG = '.env.dev'
$env:SHOP_PORT = '18091'
docker-compose --env-file .env.dev -p shop5dev up -d --scale web=3 --scale worker=2
docker-compose --env-file .env.dev -p shop5dev up -d --scale web=2 --scale worker=1
```

Les ports PostgreSQL et Redis restent privés. Les sessions, paniers et données de cache utilisent Redis, la commande et l’événement sont écrits dans une même transaction PostgreSQL. Le dispatcher publie dans Celery. Voir les [mesures de disponibilité de la partie 4](docs/part5-asynchronous-disposability.md) et les [résultats de la partie 5](docs/part5-parity-logs-admin.md).

## Partie 6 — Validation expérimentale

[Rapport](docs/part6-validation.md) · [Matrice des douze facteurs](docs/compliance-matrix.md) · [Mesures](docs/evidence/part6.json)

Depuis la racine, utiliser l’environnement Python installé plus haut, Docker Desktop, les deux projets de la partie 5 et l’image de livraison d’origine. La sonde vérifie son identifiant exact. Une reconstruction locale peut avoir un autre identifiant. Le clone de contrôle est construit sous un nom distinct. Réserver 15432, 16379, 19100–19105 et 19111–19113 sur la boucle locale. Ne pas lancer deux validations en parallèle.

```powershell
$validate = '.\scripts\validate.ps1'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $validate -DevOrder -InjectFailures
$LASTEXITCODE
```

`-DevOrder` crée une commande synthétique persistante dans shop5dev. `-InjectFailures` autorise les arrêts de processus et du broker dans un projet jetable uniquement. Sans ces options, la validation complète signale une couverture partielle. Les sondes HTTP peuvent créer des sessions et alimenter le cache. Aucun changement de données métier historiques. Les étapes sélectionnables avec `-Only` sont détaillées dans le rapport. Sorties 0 si les contrôles demandés réussissent, 1 sur erreur, 2 pour une validation partielle. Le résultat observé au facteur 9 correspond à 2.
