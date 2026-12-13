param([string]$SnapshotId = "", [string]$FrontendImage = "mazowian-highschool-local-frontend:latest", [string]$E2eImage = "mazowian-highschool-local-e2e:latest", [string]$UpdateImage = "mazowian-highschool-local-update:latest")
$ErrorActionPreference = "Stop"
$suffix = [guid]::NewGuid().ToString("N").Substring(0, 12)
$volume = "highschool-fixture-$suffix"
$network = "highschool-fixture-$suffix"
$volumeCreated = $false
$networkCreated = $false
try {
    docker volume create $volume | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Cannot create test volume" }
    $volumeCreated = $true
    docker network create --internal $network | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Cannot create test network" }
    $networkCreated = $true
    $common = @("--rm", "--network", $network,
        "--mount", "type=volume,source=$volume,target=/data",
        "--mount", "type=bind,source=$PSScriptRoot,target=/tests,readonly",
        "--mount", "type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock",
        "-e", "DATA_VOLUME=$volume", "-e", "OTP_SMOKE_NETWORK=$network",
        "-e", "FRONTEND_IMAGE=$FrontendImage", "-e", "E2E_IMAGE=$E2eImage",
        "--entrypoint", "python")
    if ($SnapshotId) {
        if ($SnapshotId -notmatch '^[a-f0-9]{32}$') { throw "Invalid snapshot ID" }
        docker volume inspect mazowian-highschool-data | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Local snapshot volume not found" }
        docker run @common --mount "type=volume,source=mazowian-highschool-data,target=/cache,readonly" `
            -e "TEST_SNAPSHOT_ID=$SnapshotId" $UpdateImage /tests/cached.py
    } else {
        docker run @common $UpdateImage /tests/fixture.py
        if ($LASTEXITCODE -ne 0) { throw "Cannot create synthetic fixture" }
        docker run @common $UpdateImage /tests/run.py
        if ($LASTEXITCODE -ne 0) { throw "Integration test failed" }
        docker run @common $UpdateImage /tests/otp_reuse.py
    }
    if ($LASTEXITCODE -ne 0) { throw "Integration test failed" }
} finally {
    if ($networkCreated) { docker network rm $network | Out-Null }
    if ($volumeCreated) { docker volume rm $volume | Out-Null }
}
