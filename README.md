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

Real `.env.dev` and `.env.prod` files are untracked. Safe `.env*.example` files contain placeholders only.

## Run tests

Start isolated test PostgreSQL and Redis containers, then run:

```powershell
docker rm -f sam-shop-test-postgres sam-shop-test-redis
docker run --detach --name sam-shop-test-postgres --publish 127.0.0.1:15432:5432 -e POSTGRES_DB=sams_shop_test -e POSTGRES_USER=sams_shop_test -e POSTGRES_PASSWORD=test-only-password postgres:17.6
docker run --detach --name sam-shop-test-redis --publish 127.0.0.1:16379:6379 redis:7.4.2
.\.venv\Scripts\python.exe -m unittest discover -v
```

## Build and scale with Compose

```powershell
.\scripts\build.ps1
Get-Content .env.prod | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }
$env:SAM_SHOP_IMAGE="sams-shop:$(git rev-parse HEAD)"
docker-compose -f compose.yaml up -d --scale web=2
curl.exe --fail http://127.0.0.1:8080/
curl.exe --fail http://127.0.0.1:8080/health/live
curl.exe --fail http://127.0.0.1:8080/health/ready

# Scale to three replicas
docker-compose -f compose.yaml up -d --scale web=3

# Stop project services
docker-compose -f compose.yaml down
```

PostgreSQL and Redis remain private to the Compose network. Nginx publishes only `127.0.0.1:8080`. Sessions and carts are shared through Redis; catalog data is cached separately.

## Build and deploy asynchronous workers

```powershell
.\scripts\build.ps1
Get-Content .env.prod | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }
$env:SAM_SHOP_IMAGE="sams-shop:$(git rev-parse HEAD)"
docker-compose -f compose.yaml up -d --scale web=2 --scale worker=1
curl.exe --fail http://127.0.0.1:8080/health/live
curl.exe --fail http://127.0.0.1:8080/health/ready

# Independent worker scaling
docker-compose -f compose.yaml up -d --scale worker=2

# Warm shutdown
docker stop --time 45 lab4-twelve-factor-app-worker-1
docker start lab4-twelve-factor-app-worker-1
```

The web processes publish PostgreSQL outbox events; dispatchers publish Celery tasks; Celery workers simulate notifications with a five-second task delay.
