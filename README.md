# Sam's Shop

## Install

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --requirement requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

## Generate local environment files

```powershell
.\scripts\generate_env.ps1
```

The generated `.env.dev` and `.env.prod` files are untracked and contain distinct local secrets.

## Run tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Integration tests require dedicated test PostgreSQL and Redis containers:

```powershell
docker rm -f sam-shop-test-postgres sam-shop-test-redis
 docker run --detach --name sam-shop-test-postgres --publish 127.0.0.1:15432:5432 -e POSTGRES_DB=sams_shop_test -e POSTGRES_USER=sams_shop_test -e POSTGRES_PASSWORD=test-only-password postgres:17.6
docker run --detach --name sam-shop-test-redis --publish 127.0.0.1:16379:6379 redis:7.4.2
.\.venv\Scripts\python.exe -m unittest discover -v
```

## Build and run with Compose

```powershell
.\scripts\build.ps1
$env:SAM_SHOP_IMAGE="sams-shop:$(git rev-parse HEAD)"
$env:DATABASE_URL=(Get-Content .env.prod | Where-Object { $_ -match '^DATABASE_URL=' }).Substring(13)
docker-compose -f compose.yaml up -d
curl.exe --fail http://127.0.0.1:8080/
docker-compose -f compose.yaml ps
```

Initialize or repeat PostgreSQL seed safely:

```powershell
docker-compose -f compose.yaml run --rm init-db
```

PostgreSQL and Redis ports are not published publicly; only web port 8080 is published on localhost.
