# Sam's Shop

## Install the local Python environment

Open PowerShell in the project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --requirement requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

## Generate local environment files

```powershell
.\scripts\generate_env.ps1
```

This creates untracked `.env.dev` and `.env.prod` files with distinct random local secrets. Never commit them.

## Run locally

```powershell
Get-Content .env.dev | ForEach-Object { if ($_ -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') } }
.\.venv\Scripts\python.exe app.py
```

Open <http://127.0.0.1:8081>.

## Run tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

## Build, release and run

```powershell
.\scripts\build.ps1
.\scripts\release.ps1 -EnvironmentFile .env.dev -ContainerPort 8081 -HostPort 8081
.\scripts\run.ps1 -ContainerName sams-shop-dev

.\scripts\release.ps1 -EnvironmentFile .env.prod -ContainerPort 8082 -HostPort 8082
.\scripts\run.ps1 -ContainerName sams-shop-prod
```

Open <http://127.0.0.1:8081> for development and <http://127.0.0.1:8082> for the simulated production configuration.

Stop the containers with:

```powershell
docker rm -f sams-shop-dev sams-shop-prod
```

## Configuration variables

The application reads `APP_ENV`, `SECRET_KEY`, `PORT`, `DATABASE_URL`, `EMAIL_HOST`, `EMAIL_USERNAME`, `EMAIL_PASSWORD`, and `LOG_LEVEL` from the environment. See `.env.example`, `.env.dev.example`, and `.env.prod.example` for safe placeholders.
