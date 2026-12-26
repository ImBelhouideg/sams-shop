[CmdletBinding()]
param(
    [string]$ReleaseDirectory = ".release",
    [string]$ContainerName = "sams-shop",
    [string]$EnvironmentFile = ""
)

$ErrorActionPreference = "Stop"

$releasePath = Join-Path $ReleaseDirectory "release.json"
if (-not (Test-Path $releasePath)) {
    throw "Release metadata not found at $releasePath. Run scripts/release.ps1 first."
}

$release = Get-Content -Raw $releasePath | ConvertFrom-Json
$hostAddress = $release.runtime.hostAddress
$hostPort = [int]$release.runtime.hostPort
$containerPort = [int]$release.runtime.containerPort
$imageId = $release.imageId
if ([string]::IsNullOrWhiteSpace($EnvironmentFile)) {
    $EnvironmentFile = [string]$release.environmentFile
}
if ([string]::IsNullOrWhiteSpace($EnvironmentFile) -or -not (Test-Path $EnvironmentFile)) {
    throw "Environment file not found: $EnvironmentFile"
}

$existingContainer = docker ps -aq --filter "name=^${ContainerName}$"
if ($existingContainer) {
    docker rm -f $ContainerName | Out-Null
}

Write-Host "Running released image $imageId"
$containerId = docker run --detach `
    --name $ContainerName `
    --env-file $EnvironmentFile `
    --publish "${hostAddress}:${hostPort}:${containerPort}" `
    $imageId

if ($LASTEXITCODE -ne 0) {
    throw "Failed to start container $ContainerName."
}

Write-Host "CONTAINER_ID=$($containerId.Trim())"
Write-Host "LOCAL_URL=http://${hostAddress}:${hostPort}"
