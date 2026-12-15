[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$TokenFile,
    [switch]$VerifyOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$DockerContext = "desktop-linux"
$RunnerImage = "mazowian-local-runner:2.339.0"
$RunnerVersion = "2.339.0"
$DockerSocket = "/var/run/docker.sock"
$TokenFileName = "runner-registration-token"
$CurrentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
$SystemSid = [System.Security.Principal.SecurityIdentifier]::new("S-1-5-18")
$AdministratorsSid = [System.Security.Principal.SecurityIdentifier]::new("S-1-5-32-544")
$AllowedSids = @($CurrentSid.Value, $SystemSid.Value, $AdministratorsSid.Value)
$DockerExe = (Get-Command docker.exe -ErrorAction Stop).Source
$EnvironmentOverrides = @{}
$TempRoot = $null
$OriginalTokenHash = $null

function Get-AclOwnerSid {
    param([System.Security.AccessControl.ObjectSecurity]$Acl)

    return $Acl.GetOwner(
        [System.Security.Principal.SecurityIdentifier]
    ).Value
}

function Assert-PrivateAcl {
    param(
        [string]$Path,
        [string]$ExpectedOwnerSid
    )

    $acl = Get-Acl -LiteralPath $Path
    if ((Get-AclOwnerSid $acl) -ne $ExpectedOwnerSid) {
        throw "Owner of '$Path' must be the current Windows user."
    }

    foreach ($rule in $acl.Access) {
        if ($rule.AccessControlType -ne [System.Security.AccessControl.AccessControlType]::Allow) {
            continue
        }

        try {
            $sid = $rule.IdentityReference.Translate(
                [System.Security.Principal.SecurityIdentifier]
            ).Value
        }
        catch {
            throw "Could not verify an access-control entry on '$Path'."
        }

        if ($AllowedSids -notcontains $sid) {
            throw "ACL on '$Path' grants access to an untrusted principal."
        }
    }
}

function Assert-PrivateTokenFile {
    param([string]$Path)

    if (-not [System.IO.Path]::IsPathRooted($Path)) {
        throw "Token file path must be absolute."
    }

    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -or
        ($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "Token file must be a regular, non-reparse file."
    }
    if ($item.Length -le 0) {
        throw "Token file must be non-empty."
    }

    $fullPath = $item.FullName
    $parentPath = [System.IO.Directory]::GetParent($fullPath).FullName
    Assert-PrivateAcl -Path $parentPath `
        -ExpectedOwnerSid $CurrentSid.Value
    Assert-PrivateAcl -Path $fullPath -ExpectedOwnerSid $CurrentSid.Value
    return $fullPath
}

function New-PrivateDirectory {
    param([string]$Path)

    [System.IO.Directory]::CreateDirectory($Path) | Out-Null
    $acl = [System.Security.AccessControl.DirectorySecurity]::new()
    $acl.SetOwner($CurrentSid)
    $acl.SetAccessRuleProtection($true, $false)
    $inheritance = [System.Security.AccessControl.InheritanceFlags]::ContainerInherit `
        -bor [System.Security.AccessControl.InheritanceFlags]::ObjectInherit
    foreach ($sid in @($CurrentSid, $SystemSid, $AdministratorsSid)) {
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
            $sid,
            [System.Security.AccessControl.FileSystemRights]::FullControl,
            $inheritance,
            [System.Security.AccessControl.PropagationFlags]::None,
            [System.Security.AccessControl.AccessControlType]::Allow
        )
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
}

function Set-PrivateFileAcl {
    param([string]$Path)

    $acl = [System.Security.AccessControl.FileSecurity]::new()
    $acl.SetOwner($CurrentSid)
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in @($CurrentSid, $SystemSid, $AdministratorsSid)) {
        $rule = [System.Security.AccessControl.FileSystemAccessRule]::new(
            $sid,
            [System.Security.AccessControl.FileSystemRights]::FullControl,
            [System.Security.AccessControl.InheritanceFlags]::None,
            [System.Security.AccessControl.PropagationFlags]::None,
            [System.Security.AccessControl.AccessControlType]::Allow
        )
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
}

function Invoke-DockerCaptured {
    param([string[]]$Arguments)

    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & $DockerExe --context $DockerContext @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }

    if ($exitCode -ne 0) {
        $message = ($output | ForEach-Object { $_.ToString() }) -join "`n"
        throw "Docker Desktop command failed ($exitCode): $message"
    }
    return (($output | ForEach-Object { $_.ToString() }) -join "`n").Trim()
}

function Invoke-DockerStreaming {
    param([string[]]$Arguments)

    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $DockerExe --context $DockerContext @Arguments
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }

    if ($exitCode -ne 0) {
        throw "Docker Desktop container exited with code $exitCode."
    }
}

try {
    if ([System.Environment]::OSVersion.Platform -ne [System.PlatformID]::Win32NT) {
        throw "Run this launcher from Windows PowerShell on the Windows host."
    }

    $TokenFile = Assert-PrivateTokenFile -Path $TokenFile
    if ($VerifyOnly) {
        if ([System.IO.File]::ReadAllText($TokenFile) -cne "synthetic-only-token") {
            throw "-VerifyOnly accepts only the exact synthetic-only-token fixture."
        }
        $OriginalTokenHash = (Get-FileHash -LiteralPath $TokenFile -Algorithm SHA256).Hash
    }

    foreach ($name in @("DOCKER_CONTEXT", "DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH")) {
        $EnvironmentOverrides[$name] = [System.Environment]::GetEnvironmentVariable(
            $name,
            [System.EnvironmentVariableTarget]::Process
        )
        [System.Environment]::SetEnvironmentVariable(
            $name,
            $null,
            [System.EnvironmentVariableTarget]::Process
        )
    }

    $endpointJson = Invoke-DockerCaptured @(
        "context", "inspect", $DockerContext, "--format={{json .Endpoints.docker}}"
    )
    $endpoint = $endpointJson | ConvertFrom-Json
    if ($endpoint.Host -cne "npipe:////./pipe/dockerDesktopLinuxEngine") {
        throw "The desktop-linux context must use Docker Desktop's local Linux named pipe."
    }

    $operatingSystem = Invoke-DockerCaptured @("info", "--format={{.OSType}}")
    if ($operatingSystem -cne "linux") {
        throw "The desktop-linux Docker context must run Linux containers."
    }

    $inspect = Invoke-DockerCaptured @(
        "image", "inspect", "--format={{.Id}}|{{json .Config.Labels}}", $RunnerImage
    )
    $parts = $inspect -split "\|", 2
    if ($parts.Count -ne 2 -or $parts[0] -notmatch "^sha256:[0-9a-f]{64}$") {
        throw "Pinned local runner image did not resolve to an immutable image ID."
    }
    $labels = $parts[1] | ConvertFrom-Json
    $revision = $labels.'org.opencontainers.image.revision'
    if ($labels.'org.opencontainers.image.title' -cne "Mazowian local release runner" -or
        $labels.'org.opencontainers.image.version' -cne $RunnerVersion -or
        $revision -notmatch "^[0-9a-f]{40}$" -or
        $labels.PSObject.Properties.Name -contains "org.opencontainers.image.source") {
        throw "Local runner image title, version, revision or provenance labels are invalid."
    }
    $imageId = $parts[0]

    $socketMount = "type=bind,source=$DockerSocket,target=$DockerSocket"
    $socketGid = Invoke-DockerCaptured @(
        "run", "--rm", "--read-only", "--user", "10001:10001",
        "--mount", $socketMount, "--entrypoint", "/usr/bin/stat",
        $imageId, "-c", "%g", $DockerSocket
    )
    if ($socketGid -notmatch "^[0-9]+$") {
        throw "Could not determine the Docker Desktop socket group ID."
    }

    $id = [guid]::NewGuid().ToString("N")
    $TempRoot = Join-Path $env:TEMP "local-release-$id"
    New-PrivateDirectory -Path $TempRoot
    $secretDir = Join-Path $TempRoot "secrets"
    $workDir = Join-Path $TempRoot "work"
    New-PrivateDirectory -Path $secretDir
    New-PrivateDirectory -Path $workDir
    $tokenCopy = Join-Path $secretDir $TokenFileName
    [System.IO.File]::Copy($TokenFile, $tokenCopy, $false)
    Set-PrivateFileAcl -Path $tokenCopy

    $containerWorkDir = "/tmp/local-release-runner-$id"
    foreach ($path in @($secretDir, $workDir)) {
        if ($path.Contains(",") -or $path.Contains("`n") -or $path.Contains("`r")) {
            throw "Temporary mount paths cannot contain commas or newlines."
        }
    }

    $secretMount = "type=bind,source=$secretDir,target=/run/windows-secrets"
    $workMount = "type=bind,source=$workDir,target=$containerWorkDir"
    $arguments = @(
        "run", "--rm", "--init", "--read-only",
        "--name", "mazowian-local-release-runner",
        "--user", "10001:10001",
        "--group-add", $socketGid,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs", "/run:rw,exec,nosuid,nodev,size=768m,uid=10001,gid=10001,mode=0755",
        "--tmpfs", "/tmp:rw,nosuid,nodev,mode=1777,size=64m",
        "--mount", $secretMount,
        "--mount", $socketMount,
        "--mount", $workMount,
        "--env", "RUNNER_WINDOWS_TOKEN_DIRECTORY=/run/windows-secrets",
        "--env", "RUNNER_NAME=local-release-$id",
        "--env", "RUNNER_WORK_DIR=$containerWorkDir"
    )

    if ($VerifyOnly) {
        $fakeDir = Join-Path $workDir "fake-runner"
        New-PrivateDirectory -Path $fakeDir
        $fakeConfig = @'
#!/usr/bin/env bash
set -euo pipefail
test ! -e /run/windows-secrets/runner-registration-token
test ! -e /run/secrets/runner-registration-token
test "$1" = --url
test "$3" = --token
test "$4" = synthetic-only-token
docker info --format={{.OSType}} | grep -Fxq linux
printf ok > "$RUNNER_WORK_DIR/config-ok"
'@
        $fakeRun = @'
#!/usr/bin/env bash
set -euo pipefail
test ! -e /run/windows-secrets/runner-registration-token
test ! -e /run/secrets/runner-registration-token
test -s "$RUNNER_WORK_DIR/config-ok"
printf ok > "$RUNNER_WORK_DIR/run-ok"
'@
        $utf8 = [System.Text.UTF8Encoding]::new($false)
        [System.IO.File]::WriteAllText(
            (Join-Path $fakeDir "config.sh"), ($fakeConfig -replace "`r`n", "`n") + "`n", $utf8
        )
        [System.IO.File]::WriteAllText(
            (Join-Path $fakeDir "run.sh"), ($fakeRun -replace "`r`n", "`n") + "`n", $utf8
        )
        $arguments += @("--env", "RUNNER_APP_SOURCE=$containerWorkDir/fake-runner")
    }

    $arguments += $imageId
    Invoke-DockerStreaming -Arguments $arguments

    if ($VerifyOnly) {
        if (Test-Path -LiteralPath $tokenCopy) {
            throw "Verification container did not delete the runtime token copy."
        }
        if (-not (Test-Path -LiteralPath $TokenFile)) {
            throw "Verification changed the operator's original token file."
        }
        if ((Get-FileHash -LiteralPath $TokenFile -Algorithm SHA256).Hash -cne $OriginalTokenHash) {
            throw "Verification modified the operator's original token file."
        }
        if (-not (Test-Path -LiteralPath (Join-Path $workDir "run-ok"))) {
            throw "Synthetic runner did not complete."
        }
        Write-Output "Windows Docker Desktop verification passed with a fake runner; no GitHub registration occurred."
    }
}
finally {
    try {
        if ($TempRoot -and (Test-Path -LiteralPath $TempRoot)) {
            Remove-Item -LiteralPath $TempRoot -Recurse -Force
            if (Test-Path -LiteralPath $TempRoot) {
                throw "Temporary Windows runner directory cleanup failed."
            }
        }
    }
    finally {
        foreach ($name in $EnvironmentOverrides.Keys) {
            [System.Environment]::SetEnvironmentVariable(
                $name,
                $EnvironmentOverrides[$name],
                [System.EnvironmentVariableTarget]::Process
            )
        }
    }
}
