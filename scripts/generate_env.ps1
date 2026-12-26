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

Set-Content -Encoding UTF8 .env.dev @"
APP_ENV=dev
SECRET_KEY=$devSecret
PORT=8081
DATABASE_URL=postgresql://sams_shop:$devPostgresPassword@postgres:5432/sams_shop
REDIS_URL=redis://redis:6379/0
POSTGRES_PASSWORD=$devPostgresPassword
CACHE_TTL=60
EMAIL_HOST=EMAIL_HOST_PLACEHOLDER
EMAIL_USERNAME=EMAIL_USERNAME_PLACEHOLDER
EMAIL_PASSWORD=EMAIL_PASSWORD_PLACEHOLDER
LOG_LEVEL=DEBUG
"@

Set-Content -Encoding UTF8 .env.prod @"
APP_ENV=prod
SECRET_KEY=$prodSecret
PORT=8082
DATABASE_URL=postgresql://sams_shop:$prodPostgresPassword@postgres:5432/sams_shop
REDIS_URL=redis://redis:6379/0
POSTGRES_PASSWORD=$prodPostgresPassword
CACHE_TTL=60
EMAIL_HOST=EMAIL_HOST_PLACEHOLDER
EMAIL_USERNAME=EMAIL_USERNAME_PLACEHOLDER
EMAIL_PASSWORD=EMAIL_PASSWORD_PLACEHOLDER
LOG_LEVEL=INFO
"@

Write-Host "Generated untracked .env.dev and .env.prod files with distinct random local secrets."
