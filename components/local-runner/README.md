# Local Docker release runner

Status: the pinned Linux/amd64 runner image supports one-job ephemeral use and
persistent service mode, with Linux and Windows launchers for one-job checks
and an installable Windows Docker Desktop persistent service.
The runner is not registered, started or published by this change. See
[the architecture brief](ARCHITECTURE.md) for the trust boundary and remaining
operational risks.

The runner is intentionally bound to the private release repository
`okulewicz/mazowian-highschool-search-release`. It is not for the public source
repository or public pull-request/fork jobs. Only trusted people should have
access to the private release repository and its Actions settings.

## Requirements

- Linux/amd64 Docker Engine with access to `/var/run/docker.sock`, Python 3.12
  or later and Bash; or Windows with Docker Desktop's local `desktop-linux`
  context and Windows PowerShell 5.1. The native Windows launcher does not need
  a user-installed WSL distribution or host Python.
- A GitHub self-hosted runner registration token created in the private
  release repository for initial persistent registration or reconfiguration.
  GitHub tokens are time-limited (one hour); the configured persistent service
  does not need the token on restart.

The runner container uses the local Docker daemon through its socket. Docker
socket access grants jobs effective host-level Docker control; the container
does not isolate the host from a malicious or compromised trusted job.

## Keep the release runner online

The supplied Windows Compose service uses `RUNNER_MODE=persistent`
and mounts a dedicated writable Docker volume at `/runner-state`, configured
as `RUNNER_RUNTIME_DIR=/runner-state`. It mounts the local Docker socket and
uses the `mazowian-release` label for job selection. The label is not an
authorization boundary: any eligible workflow in the private release
repository can request the runner, so only trusted people may access or change
that repository's workflows and settings.

On the first start, supply a short-lived registration token through the
private runtime token directory. The entrypoint removes its mounted token copy
before configuring the runner and stores the runner's registration state in
the protected `/runner-state` volume. The token must not be baked into an
image, stored in Compose environment values, or written to logs. Subsequent
container starts refresh runner files from the pinned image and reuse that
state without a registration token. If state is missing or incomplete, startup
fails instead of silently creating another registration. The state volume
contains sensitive runner credentials; it is not an administrative PAT, but
jobs running as the same runner user may access it. Protect the volume and
remove the GitHub runner registration before discarding or replacing its
state.
On Windows, mount the private token directory at `/run/windows-secrets` and
set `RUNNER_WINDOWS_TOKEN_DIRECTORY=/run/windows-secrets`; the entrypoint
copies the token into `/run` tmpfs and removes the Windows bind-mounted copy
before configuration.

### Install on Windows after integration

These are operator instructions; this change does not install or register the
runner. Use a trusted Windows account, local Docker Desktop Linux engine and a
local checkout with the image built as described below. Keep Docker Desktop
configured to start on sign-in (Settings > General > Start Docker Desktop when
you sign in). Once the container has been created, its
`restart: unless-stopped` policy restarts it when Docker Desktop restarts; no
scheduled task, administrative PAT or token is needed on subsequent starts.
Stopping the container explicitly suppresses automatic restart until manually
started. Docker Desktop is user-level: do not expect availability before
interactive Windows sign-in. Actual startup on the target machine has not
been verified.

1. In GitHub settings for the **private release repository**, generate a
   short-lived repository runner registration token. Do not paste it in chat.
2. In Windows PowerShell, from the checkout, run:

   ```powershell
   powershell.exe -NoProfile -File components\local-runner\install_persistent_windows.ps1
   ```

   Paste the token into the hidden prompt. The installer refuses an existing
   container or state volume, pins the verified local image ID, checks the local
   Docker Desktop endpoint and socket GID, and creates a private NTFS token
   directory limited to the current user, SYSTEM and Administrators. The
   entrypoint deletes the token before configuring the runner. The directory
   remains empty and must remain in place for container restarts. An abrupt
   interruption may leave a token file; inspect and remove it immediately.
3. Check GitHub repository settings show `mazowian-windows-release` online.
   The installer confirms only container startup and token consumption; it
   cannot confirm GitHub connectivity. If startup fails, inspect
   `docker --context desktop-linux logs mazowian-persistent-release-runner`
   and GitHub runner settings before any recovery. A failed configuration may
   leave a registered runner or incomplete state. Do not blindly retry,
   discard the volume, or delete an unknown runner registration.
4. After a normal Windows sign-in and Docker Desktop startup, verify the same
   runner comes online again. This is a real-host acceptance check, not covered
   by synthetic tests.

The named state volume is initialized from the image with UID 10001 and mode
0700; persistent state files are restricted to mode 0600. These permissions do
not protect credentials from the runner user, workflow jobs, Docker
administrators or host administrators. The separate work volume can contain
checkout artifacts and must also remain private. Docker Desktop's VM storage
and backups require host-level access controls. Never run untrusted jobs on
this runner. If Docker Desktop's socket GID changes, the container must be
recreated with the new GID while preserving and verifying the existing state;
do not rerun the first-install bootstrap or register a duplicate.

Only a trusted actor's manual `workflow_dispatch` starts a release, but the
runner accepts an eligible job automatically: there is no local queue
inspection or separate per-run approval. GitHub Free cannot enforce a
separate required environment reviewer for this private repository. Keep
release-repository access restricted to trusted people and treat every workflow
that can select this runner as host-level code.

## Build the local image

Run from the repository root. The command builds only a local image; it does
not register a runner or publish the image:

```sh
status=$(git status --porcelain --untracked-files=normal) || exit 1
if [ -n "$status" ]; then
  echo "Commit or remove worktree changes before building the runner" >&2
  exit 1
fi
docker build \
  --platform linux/amd64 \
  --build-arg SOURCE_REVISION="$(git rev-parse HEAD)" \
  --tag mazowian-local-runner:2.339.0 \
  --file components/local-runner/Dockerfile \
  components/local-runner
```

The GitHub runner asset and both base images are pinned by digest in the
Dockerfile. Git and curl package versions are pinned. Docker Compose v5.1.4 is
copied from the digest-pinned Docker CLI image for the release workflow's
`docker compose --profile jobs` command and checked during image build. Python
3.12.3 is installed from the pinned Ubuntu package and checked during build for
the release workflow's test and GHCR validation commands.
The OCI `org.opencontainers.image.revision` label records the source commit.
The image does not set `org.opencontainers.image.source`: the code commit is from the
public source repository, while GitHub associates GHCR packages with the
private repository whose workflow publishes them. Do not publish until GHCR
visibility is verified as private and package permissions are restricted to
the trusted release audience.

On Windows PowerShell, build the same local-only image with:

```powershell
$status = @(git status --porcelain --untracked-files=normal)
if ($LASTEXITCODE -ne 0) { throw 'Could not check the worktree' }
if ($status.Count -gt 0) { throw 'Commit or remove worktree changes before building the runner' }
$revision = (git rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0) { throw 'Could not resolve the source revision' }
docker build --platform linux/amd64 --build-arg "SOURCE_REVISION=$revision" `
  --tag mazowian-local-runner:2.339.0 `
  --file components\local-runner\Dockerfile components\local-runner
if ($LASTEXITCODE -ne 0) { throw 'Runner image build failed' }
```

## Run one job

This is an operator procedure, not part of this implementation or a command
executed during its tests.

1. In the **private release repository** settings, create a repository-level
   self-hosted runner registration token and verify that the page is for
   `okulewicz/mazowian-highschool-search-release`. Never use a token generated
   for the public source repository.
2. Save the one-time token to a private file, without putting it in shell
   history or command arguments:

   ```sh
   umask 077
   mkdir -p "$HOME/.config/local-release-runner"
   chmod 700 "$HOME/.config/local-release-runner"
   read -rsp "GitHub runner registration token: " RUNNER_TOKEN
   printf '\n'
   printf '%s' "$RUNNER_TOKEN" > "$HOME/.config/local-release-runner/token"
   unset RUNNER_TOKEN
   chmod 600 "$HOME/.config/local-release-runner/token"
   ```

3. Start the launcher on Linux:

   ```sh
   python3 components/local-runner/run_local.py \
     --token-file "$HOME/.config/local-release-runner/token"
   ```

   On Windows, create the original token file in a private NTFS directory.
   The launcher requires its owner to be the current user and rejects any
   allow-ACL entry except that user, SYSTEM and local Administrators. For
   example, use this PowerShell procedure to save a token without echoing it
   or placing it in command history:

   ```powershell
   $tokenDir = Join-Path $env:LOCALAPPDATA 'local-release-runner'
   New-Item -ItemType Directory -Force $tokenDir | Out-Null
   $account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
   icacls $tokenDir /inheritance:r /grant:r `
     "$($account):(OI)(CI)F" '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F'
   if ($LASTEXITCODE -ne 0) { throw 'Could not secure the token directory' }
   $tokenFile = Join-Path $tokenDir 'token'
   if (Test-Path $tokenFile) { throw 'Remove the old token file first' }
   $secureToken = Read-Host 'GitHub runner registration token' -AsSecureString
   $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
   try {
     $plainToken = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
     [IO.File]::WriteAllText($tokenFile, $plainToken, [Text.UTF8Encoding]::new($false))
   } finally {
     if ($pointer -ne [IntPtr]::Zero) {
       [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
     }
     $secureToken.Dispose()
     $plainToken = $null
   }
   icacls $tokenFile /inheritance:r /grant:r `
     "$($account):F" '*S-1-5-18:F' '*S-1-5-32-544:F'
   if ($LASTEXITCODE -ne 0) { throw 'Could not secure the token file' }
   ```

   Start one job using the native Windows launcher:

   ```powershell
   powershell.exe -NoProfile -File components\local-runner\run_local_windows.ps1 `
     -TokenFile "$env:LOCALAPPDATA\local-release-runner\token"
   ```

The launcher verifies the private token-file permissions and local Linux
Docker socket. The Windows launcher requires Docker Desktop's local Linux
named-pipe context, checks it resolves to Linux, and determines the socket's
group ID without changing daemon permissions. Both launchers resolve the fixed
local image tag to a content-addressed image ID, check its title, pinned runner
version, full commit SHA and omission of the OCI source-link label, then start
a read-only, non-root, disposable container. Only a private temporary copy of
the token, the local Docker socket and a temporary work directory are mounted;
the operator's original token file is preserved and not mounted. The entrypoint
removes the copy and verifies its absence before running `config.sh`. On
Windows, the mounted copy may appear as mode 0777 to Linux despite private
Windows ACLs: the entrypoint first copies it to a new mode-0600 file in the
private `/run` tmpfs, then removes the mounted copy. It removes the tmpfs copy
before configuration, so `run.sh` and workflow code cannot read either file.
Any failed copy or removal stops startup. The launcher removes its
temporary token and work directories on normal completion and handled
failures. Abrupt termination or host power loss can prevent cleanup; after an
interruption, inspect and remove stale `local-release-*` temporary directories
before reuse.

To create the `-VerifyOnly` fixture (never use a real registration token for
this mode), save the exact synthetic value in the protected token directory:

```powershell
$syntheticFile = Join-Path $tokenDir 'synthetic-token'
[IO.File]::WriteAllText(
  $syntheticFile,
  'synthetic-only-token',
  [Text.UTF8Encoding]::new($false)
)
icacls $syntheticFile /inheritance:r /grant:r `
  "$($account):F" '*S-1-5-18:F' '*S-1-5-32-544:F'
if ($LASTEXITCODE -ne 0) { throw 'Could not secure the synthetic fixture' }
```

The Windows verification mode tests the local Docker Desktop socket,
temporary Windows-path bind mounts, token-copy deletion and workspace writes.
It executes the image's actual entrypoint with synthetic `config.sh` and
`run.sh`, checks both token copies are gone before either fake script runs,
preserves the original fixture byte-for-byte, and never registers a runner:

```powershell
powershell.exe -NoProfile -File components\local-runner\run_local_windows.ps1 `
  -TokenFile "$env:LOCALAPPDATA\local-release-runner\synthetic-token" `
  -VerifyOnly
```

The token is read at runtime and passed only to GitHub's official `config.sh`;
it is not stored in the image, launcher command-line options, Docker
environment, labels or logs. `config.sh` requires a `--token` argument, so the
token is transiently visible in that configuration process's arguments to
host-level administrators. The host must therefore remain trusted.
The launcher uses a fixed container name to prevent concurrent runner
containers on the same host.

Verify Compose is available to the invoking UID without starting a runner:

```sh
docker run --rm \
  --user "$(id -u):$(id -g)" \
  --entrypoint docker \
  mazowian-local-runner:2.339.0 \
  compose version
```

The one-job launcher uses GitHub's `--ephemeral` mode and processes one job.
After the job, the runner deregisters and the launcher removes the container
and temporary directories. If that container is stopped before it completes a
job, check the private repository's runner settings and remove any stale
offline runner record. Remove the local token file after use; unused GitHub
registration tokens expire.

The image uses `--disableupdate` so its runner version remains fixed. Rebuild
and review the image on runner releases; GitHub warns that disabled automatic
updates require operators to update within 63 days of a newer version being
available.

## Synthetic tests

The tests use a synthetic token, fake runner scripts and mocked Docker calls.
They do not contact GitHub, register a runner, start Docker jobs or publish
images:

```sh
python3 -m unittest discover -s components/local-runner -p 'test_*.py' -v
```

On Windows, run those tests using Python in the built runner image:

```powershell
docker run --rm `
  --user 10001:10001 `
  --env HOME=/home/runner `
  --tmpfs /run:rw,nosuid,nodev,size=768m,uid=10001,gid=10001,mode=0755 `
  --volume "${PWD}:/workspace:ro" `
  --workdir /workspace `
  --entrypoint python3 `
  mazowian-local-runner:2.339.0 `
  -m unittest discover -s components/local-runner -p 'test_*.py' -v
```

The runner image can also execute the geocoder's offline synthetic tests as
UID 10001, the Windows launcher UID:

```powershell
docker run --rm `
  --user 10001:10001 `
  --tmpfs /run:rw,nosuid,nodev,size=768m,uid=10001,gid=10001,mode=0755 `
  --volume "${PWD}:/workspace:ro" `
  --workdir /workspace `
  --entrypoint python3 `
  mazowian-local-runner:2.339.0 `
  -m unittest discover -s components/geocoder -p 'test_*.py' -v
```

On Linux, use the invoking UID and GID instead:

```sh
docker run --rm \
  --user "$(id -u):$(id -g)" \
  --volume "$PWD:/workspace:ro" \
  --workdir /workspace \
  --entrypoint python3 \
  mazowian-local-runner:2.339.0 \
  -m unittest discover -s components/geocoder -p 'test_*.py' -v
```

The suite requires Python 3.12 or later and Bash. Build-time validation is
separate: `docker build` downloads the pinned GitHub runner release asset and
resolves pinned base images.
