[CmdletBinding()]
param(
    [string]$ImageName = "sams-shop",
    [string]$ReleaseDirectory = ".release",
    [string]$EnvironmentFile = ".env.dev",
    [int]$ContainerPort = 8081,
    [int]$HostPort = 8081
)

$ErrorActionPreference = "Stop"

$status = git status --porcelain --untracked-files=all
if ($LASTEXITCODE -ne 0) {
    throw "Unable to determine Git status."
}
if ($status) {
    throw "Refusing to release: the Git revision is not clean."
}

$commitSha = (git rev-parse HEAD).Trim()
$imageTag = "${ImageName}:${commitSha}"
$imageId = (docker image inspect --format '{{.Id}}' $imageTag).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($imageId)) {
    throw "Released image was not found. Run scripts/build.ps1 first."
}

if (-not (Test-Path $EnvironmentFile)) {
    throw "Environment file not found: $EnvironmentFile"
}

if (-not (Test-Path $ReleaseDirectory)) {
    New-Item -ItemType Directory -Path $ReleaseDirectory | Out-Null
}

$release = [ordered]@{
    imageName = $ImageName
    imageTag = $imageTag
    imageId = $imageId
    commitSha = $commitSha
    environmentFile = $EnvironmentFile
    runtime = [ordered]@{
        gunicornWorkers = 1
        containerPort = $ContainerPort
        hostAddress = "127.0.0.1"
        hostPort = $HostPort
    }
}

$releasePath = Join-Path $ReleaseDirectory "release.json"
$tempPath = Join-Path $ReleaseDirectory ("release.{0}.tmp" -f ([guid]::NewGuid().ToString("N")))
$release | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 $tempPath
Move-Item -Force $tempPath $releasePath

Write-Host "RELEASE_FILE=$releasePath"
Write-Host "RELEASE_IMAGE_TAG=$imageTag"
Write-Host "RELEASE_IMAGE_ID=$imageId"
Write-Host "RELEASE_COMMIT=$commitSha"
