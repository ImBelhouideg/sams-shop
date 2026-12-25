[CmdletBinding()]
param(
    [string]$ReleaseDirectory = ".release",
    [string]$ContainerName = "sams-shop"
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

$existing = docker container inspect $ContainerName 2>$null
if ($LASTEXITCODE -eq 0) {
    docker rm -f $ContainerName | Out-Null
}

Write-Host "Running released image $imageId"
$containerId = docker run --detach `
    --name $ContainerName `
    --publish "${hostAddress}:${hostPort}:${containerPort}" `
    $imageId

if ($LASTEXITCODE -ne 0) {
    throw "Failed to start container $ContainerName."
}

Write-Host "CONTAINER_ID=$($containerId.Trim())"
Write-Host "LOCAL_URL=http://${hostAddress}:${hostPort}"
