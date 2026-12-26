[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

function New-RandomSecret {
    $parts = 1..6 | ForEach-Object { [Guid]::NewGuid().ToString("N") }
    return ($parts -join "")
}

$devSecret = New-RandomSecret
$prodSecret = New-RandomSecret

Set-Content -Encoding UTF8 .env.dev @"
APP_ENV=dev
SECRET_KEY=$devSecret
PORT=8081
DATABASE_URL=sqlite:////tmp/sams-shop-dev.db
EMAIL_HOST=EMAIL_HOST_PLACEHOLDER
EMAIL_USERNAME=EMAIL_USERNAME_PLACEHOLDER
EMAIL_PASSWORD=EMAIL_PASSWORD_PLACEHOLDER
LOG_LEVEL=DEBUG
"@

Set-Content -Encoding UTF8 .env.prod @"
APP_ENV=prod
SECRET_KEY=$prodSecret
PORT=8082
DATABASE_URL=sqlite:////tmp/sams-shop-prod.db
EMAIL_HOST=EMAIL_HOST_PLACEHOLDER
EMAIL_USERNAME=EMAIL_USERNAME_PLACEHOLDER
EMAIL_PASSWORD=EMAIL_PASSWORD_PLACEHOLDER
LOG_LEVEL=INFO
"@

Write-Host "Generated untracked .env.dev and .env.prod files with distinct random secrets."
