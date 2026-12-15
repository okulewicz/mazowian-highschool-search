[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$docker = (Get-Command docker.exe -ErrorAction Stop).Source
$context = 'desktop-linux'
$image = 'mazowian-local-runner:2.339.0'
$compose = Join-Path $PSScriptRoot 'compose.windows.yml'
$tokenDir = Join-Path $env:LOCALAPPDATA 'mazowian-persistent-runner'
$tokenFile = Join-Path $tokenDir 'runner-registration-token'
$envNames = @('DOCKER_CONTEXT', 'DOCKER_HOST', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH',
    'RUNNER_IMAGE_ID', 'RUNNER_SOCKET_GID', 'RUNNER_TOKEN_DIR')
$saved = @{}
$createdToken = $false

function Invoke-Docker {
    param([string[]]$Arguments)
    $output = & $docker --context $context @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker command failed: $($Arguments[0])" }
    return $output
}

try {
    foreach ($name in $envNames) {
        $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $null, 'Process')
    }
    $endpoint = (Invoke-Docker @('context', 'inspect', $context, '--format={{json .Endpoints.docker}}') |
        ConvertFrom-Json).Host
    if ($endpoint -cne 'npipe:////./pipe/dockerDesktopLinuxEngine' -or
        (Invoke-Docker @('info', '--format={{.OSType}}')) -cne 'linux') {
        throw 'Docker Desktop local Linux engine is required.'
    }
    $inspection = Invoke-Docker @('image', 'inspect', '--format={{.Id}}|{{json .Config.Labels}}', $image)
    $parts = $inspection -split '\|', 2
    if ($parts.Count -ne 2 -or $parts[0] -notmatch '^sha256:[0-9a-f]{64}$') {
        throw 'Runner image ID is invalid.'
    }
    $labels = $parts[1] | ConvertFrom-Json
    if ($labels.'org.opencontainers.image.version' -cne '2.339.0' -or
        $labels.'org.opencontainers.image.revision' -notmatch '^[0-9a-f]{40}$' -or
        $labels.PSObject.Properties.Name -contains 'org.opencontainers.image.source') {
        throw 'Runner image version or provenance is invalid.'
    }
    $existing = Invoke-Docker @('ps', '-a', '--filter', 'name=^/mazowian-persistent-release-runner$', '--format={{.Names}}')
    if ($existing) { throw 'Persistent runner container already exists; do not register it again.' }
    $state = Invoke-Docker @('volume', 'ls', '-q', '--filter', 'name=^mazowian-persistent-runner-state$')
    if ($state) { throw 'Runner state volume already exists; inspect it before reconfiguration.' }
    $gid = Invoke-Docker @('run', '--rm', '--read-only', '--user', '10001:10001',
        '--mount', 'type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock',
        '--entrypoint', '/usr/bin/stat', $parts[0], '-c', '%g', '/var/run/docker.sock')
    if ($gid -notmatch '^[0-9]+$') { throw 'Could not determine Docker socket group ID.' }

    if (Test-Path -LiteralPath $tokenDir) {
        throw "Remove or inspect the existing token directory first: $tokenDir"
    }
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($sid)
    $acl.SetAccessRuleProtection($true, $false)
    $inheritance = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor
        [Security.AccessControl.InheritanceFlags]::ObjectInherit
    foreach ($id in @($sid.Value, 'S-1-5-18', 'S-1-5-32-544')) {
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            [Security.Principal.SecurityIdentifier]::new($id), 'FullControl',
            $inheritance, 'None', 'Allow')
        $acl.AddAccessRule($rule)
    }
    [IO.Directory]::CreateDirectory($tokenDir, $acl) | Out-Null
    $secure = Read-Host 'Short-lived GitHub runner registration token' -AsSecureString
    $pointer = [IntPtr]::Zero
    try {
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        $token = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
        if ([string]::IsNullOrWhiteSpace($token) -or $token.Contains("`n") -or $token.Contains("`r")) {
            throw 'Token must be a single non-empty line.'
        }
        $createdToken = $true
        [IO.File]::WriteAllText($tokenFile, $token, [Text.UTF8Encoding]::new($false))
    } finally {
        if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
        $secure.Dispose()
        $token = $null
    }
    $env:RUNNER_IMAGE_ID = $parts[0]
    $env:RUNNER_SOCKET_GID = $gid
    $env:RUNNER_TOKEN_DIR = $tokenDir
    Invoke-Docker @('compose', '-p', 'mazowian-persistent-runner', '-f', $compose, 'up', '-d') | Out-Host
    $deadline = (Get-Date).AddSeconds(90)
    do {
        Start-Sleep -Seconds 2
        $status = Invoke-Docker @('inspect', '--format={{.State.Status}}', 'mazowian-persistent-release-runner')
        if ($status -eq 'running' -and -not (Test-Path -LiteralPath $tokenFile)) {
            Write-Output 'Container started and token copy consumed. Verify the runner is online in GitHub settings.'
            return
        }
    } while ((Get-Date) -lt $deadline)
    throw 'Runner did not consume the token and remain running; inspect container logs and GitHub runner settings.'
} finally {
    if ($createdToken -and (Test-Path -LiteralPath $tokenFile)) {
        Remove-Item -LiteralPath $tokenFile -Force
    }
    foreach ($name in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
    }
}
