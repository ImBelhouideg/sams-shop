[CmdletBinding()]
param(
    [ValidateSet('all','catalog','scaling','constant','arrival','ramp','smoke','stress','checkout')]
    [string]$Scenario = 'all',
    [ValidateRange(1,100)][int]$VUs = 25,
    [ValidateRange(3,120)][int]$Seconds = 10,
    [ValidateRange(1,30)][int]$Orders = 10,
    [ValidateRange(1,500)][int]$Rate = 40,
    [string]$Target = 'http://nginx:8080',
    [int]$CatalogP95 = 500,
    [int]$CheckoutP95 = 1000,
    [double]$ErrorRate = 0.01,
    [string]$Output = "test-results/load-$(Get-Date -Format yyyyMMdd-HHmmss).json"
)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $rateLimit = $ErrorRate.ToString([Globalization.CultureInfo]::InvariantCulture)
    & .\.venv\Scripts\python.exe -u scripts/performance7.py --scenario $Scenario --vus $VUs `
        --seconds $Seconds --orders $Orders --rate $Rate --target $Target --p95 $CatalogP95 `
        --checkout-p95 $CheckoutP95 --error-rate $rateLimit --output $Output
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
