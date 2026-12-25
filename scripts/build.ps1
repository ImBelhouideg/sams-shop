[CmdletBinding()]
param(
    [string]$ImageName = "sams-shop"
)

$ErrorActionPreference = "Stop"

function Require-CleanGitRevision {
    $status = git status --porcelain --untracked-files=all
    if ($LASTEXITCODE -ne 0) {
        throw "Unable to determine Git status."
    }
    if ($status) {
        throw "Refusing to build: tracked or untracked source files have uncommitted changes. Commit them first."
    }
}

Require-CleanGitRevision

$commitSha = (git rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($commitSha)) {
    throw "Unable to determine the full Git commit SHA."
}

$imageTag = "${ImageName}:${commitSha}"
Write-Host "Building image $imageTag from commit $commitSha"

docker build `
    --pull `
    --tag $imageTag `
    --build-arg "SOURCE_REVISION=$commitSha" `
    --build-arg "VERSION=$commitSha" `
    .

if ($LASTEXITCODE -ne 0) {
    throw "Docker build failed."
}

$imageId = (docker image inspect --format '{{.Id}}' $imageTag).Trim()
Write-Host "BUILD_IMAGE=$imageTag"
Write-Host "BUILD_IMAGE_ID=$imageId"
Write-Host "BUILD_COMMIT=$commitSha"
