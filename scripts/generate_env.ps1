[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

function New-RandomSecret {
    $parts = 1..6 | ForEach-Object { [Guid]::NewGuid().ToString("N") }
    return ($parts -join "")
}

$devSecret = New-RandomSecret
$prodSecret = New-RandomSecret
$devPostgresPassword = New-RandomSecret
$prodPostgresPassword = New-RandomSecret

if (-not (Test-Path '.env.dev')) {
$devTemp = "{0}.tmp-{1}" -f '.env.dev', ([guid]::NewGuid().ToString("N"))
Set-Content -Encoding UTF8 $devTemp @"
APP_ENV=dev
SECRET_KEY=$devSecret
PORT=8081
DATABASE_URL=postgresql://sams_shop:$devPostgresPassword@postgres:5432/sams_shop
REDIS_URL=redis://redis:6379/0
POSTGRES_PASSWORD=$devPostgresPassword
CACHE_TTL=60
SESSION_TTL=86400
CART_TTL=604800
WEB_CONCURRENCY=2
EMAIL_HOST=EMAIL_HOST_PLACEHOLDER
EMAIL_USERNAME=EMAIL_USERNAME_PLACEHOLDER
EMAIL_PASSWORD=EMAIL_PASSWORD_PLACEHOLDER
LOG_LEVEL=DEBUG
CELERY_BROKER_URL=redis://redis:6379/1
CELERY_WORKER_CONCURRENCY=2
CELERY_TASK_MAX_RETRIES=3
CELERY_TASK_RETRY_DELAY=5
CELERY_VISIBILITY_TIMEOUT=300
EMAIL_SIMULATION_DELAY=5
"@
Move-Item $devTemp .env.dev
}

if (-not (Test-Path '.env.prod')) {
$prodTemp = "{0}.tmp-{1}" -f '.env.prod', ([guid]::NewGuid().ToString("N"))
Set-Content -Encoding UTF8 $prodTemp @"
APP_ENV=prod
SECRET_KEY=$prodSecret
PORT=8082
DATABASE_URL=postgresql://sams_shop:$prodPostgresPassword@postgres:5432/sams_shop
REDIS_URL=redis://redis:6379/0
POSTGRES_PASSWORD=$prodPostgresPassword
CACHE_TTL=60
SESSION_TTL=86400
CART_TTL=604800
WEB_CONCURRENCY=2
EMAIL_HOST=EMAIL_HOST_PLACEHOLDER
EMAIL_USERNAME=EMAIL_USERNAME_PLACEHOLDER
EMAIL_PASSWORD=EMAIL_PASSWORD_PLACEHOLDER
LOG_LEVEL=INFO
CELERY_BROKER_URL=redis://redis:6379/1
CELERY_WORKER_CONCURRENCY=2
CELERY_TASK_MAX_RETRIES=3
CELERY_TASK_RETRY_DELAY=5
CELERY_VISIBILITY_TIMEOUT=300
EMAIL_SIMULATION_DELAY=5
"@
Move-Item $prodTemp .env.prod
}

Write-Host "Created missing local configuration files only."
