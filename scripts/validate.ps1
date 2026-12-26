[CmdletBinding()]
param(
    [switch]$InjectFailures,
    [switch]$DevOrder,
    [ValidateSet('all','fresh','scale','parity','security','regression','failure')]
    [string]$Only = 'all'
)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $python = '.\.venv\Scripts\python.exe'
    if (-not (Test-Path $python)) { throw 'Install the project virtual environment first.' }
    $results = @{}
    $failed = $false
    $partial = $false
    function Invoke-AuditProbe {
        param([string]$Label, [string[]]$Arguments, [int[]]$Factors)
        Write-Host "Running $Label"
        # Each Docker/Compose call, HTTP request and polling loop has its own bound.
        # Python captures tool output and prints only selected fields.
        $output = @()
        $ErrorActionPreference = 'Continue'
        & $python -u @Arguments 2>$null | ForEach-Object {
            Write-Host $_
            if ($_ -match '^F9 PARTIAL') { $output += $_ }
        }
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        Write-Host "$Label exit=$code"
        foreach ($factor in $Factors) {
            if ($code -ne 0) {
                $results[$factor] = 'FAIL'
            } elseif ($results[$factor] -ne 'FAIL') {
                $results[$factor] = 'PASS'
            }
        }
        if ($code -ne 0) {
            $script:failed = $true
            if ($Label -eq 'security') { $results[3] = 'FAIL' }
            if ($Label -eq 'regression') { $results[12] = 'FAIL' }
        }
        if ($Label -eq 'failure' -and $code -eq 0 -and ($output -match 'F9 PARTIAL')) {
            $results[9] = 'PARTIAL'
            $script:partial = $true
        }
    }
    if ($Only -in 'all','regression') {
        Invoke-AuditProbe regression @('scripts/checks6.py','regression') @()
    }
    if ($Only -in 'all','fresh') {
        Invoke-AuditProbe fresh @('scripts/fresh6.py') @(2,5)
    }
    if ($Only -in 'all','scale') {
        Invoke-AuditProbe scale @('scripts/scale6.py') @(4,6,7,8,12)
    }
    if ($Only -in 'all','parity') {
        $options = @('scripts/parity6.py')
        $numbers = @(1,3,10)
        if ($DevOrder) { $options += '--dev-order'; $numbers += 11 }
        Invoke-AuditProbe parity $options $numbers
        if (-not $DevOrder -and $results[10] -eq 'PASS') { $results[10] = 'PARTIAL' }
    }
    if ($Only -in 'all','security') {
        Invoke-AuditProbe security @('scripts/checks6.py','security') @()
    }
    if ($Only -in 'all','failure' -and $InjectFailures) {
        Invoke-AuditProbe failure @('scripts/lab6.py','--inject') @(9)
    }
    if ($Only -eq 'failure' -and -not $InjectFailures) {
        Write-Host 'Failure injection skipped. Use -InjectFailures to opt in.'
        $partial = $true
    }
    if ($Only -eq 'all' -and (-not $InjectFailures -or -not $DevOrder)) { $partial = $true }
    if ($results.Values -contains 'PARTIAL') { $partial = $true }
    foreach ($number in 1..12) {
        $state = if ($results.ContainsKey($number)) { $results[$number] } else { 'NOT TESTED' }
        Write-Host "F$number $state"
    }
} finally {
    Pop-Location
}
if ($failed) { exit 1 }
if ($partial) { exit 2 }
exit 0
