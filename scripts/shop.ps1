[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('dev','prod')][string]$Stage,
    [Parameter(Mandatory)][ValidateSet('deploy','migrate','seed','status','logs','restart-web')][string]$Action,
    [int]$Port = 0
)
$ErrorActionPreference = 'Stop'
if (-not $env:SAM_SHOP_IMAGE) { throw 'Set SAM_SHOP_IMAGE to the versioned release tag' }
if (-not $Port) { $Port = if ($Stage -eq 'dev') { 18091 } else { 18092 } }
$env:SHOP_CONFIG = ".env.$Stage"
$env:SHOP_PORT = "$Port"
$project = "shop5$Stage"
function Invoke-ShopCompose {
    docker-compose --env-file $env:SHOP_CONFIG -p $project -f compose.yaml @args
    if ($LASTEXITCODE) { throw "Compose failed ($LASTEXITCODE)" }
}
switch ($Action) {
    'deploy' {
        Invoke-ShopCompose up -d --wait postgres redis
        Invoke-ShopCompose run --rm migrate
        Invoke-ShopCompose run --rm seed
        Invoke-ShopCompose up -d --scale web=2 --scale worker=1
    }
    'migrate' { Invoke-ShopCompose run --rm migrate }
    'seed' { Invoke-ShopCompose run --rm seed }
    'status' { Invoke-ShopCompose ps }
    'logs' { Invoke-ShopCompose logs --no-color --no-log-prefix web nginx dispatcher worker }
    'restart-web' { Invoke-ShopCompose restart web }
}
