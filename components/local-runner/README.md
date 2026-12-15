# Local Docker release runner

Status: the pinned Linux/amd64 runner image, one-job entrypoint and local
launcher are implemented. The runner is not registered, started or published
by this change. See [the architecture brief](ARCHITECTURE.md) for the trust
boundary and remaining operational risks.

The runner is intentionally bound to the private release repository
`okulewicz/mazowian-highschool-search-release`. It is not for the public source
repository or public pull-request/fork jobs. Only trusted people should have
access to the private release repository and its Actions settings.

## Requirements

- Linux/amd64 Docker Engine with access to `/var/run/docker.sock`; on Windows,
  use WSL2 with Docker Desktop Linux-container integration and the socket
  available inside the distribution.
- Python 3.12 or later and Bash for the local launcher and tests.
- A GitHub self-hosted runner registration token created in the private
  release repository. GitHub tokens are time-limited (one hour); do not create
  one until you are ready to start the runner.

The runner container uses the local Docker daemon through its socket. Docker
socket access grants jobs effective host-level Docker control; the container
does not isolate the host from a malicious or compromised trusted job.

## Build the local image

Run from the repository root. The command builds only a local image; it does
not register a runner or publish the image:

```sh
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
`docker compose --profile jobs` command and checked during image build.
The OCI `org.opencontainers.image.revision` label records the source commit.
The image does not set `org.opencontainers.image.source`: the code commit is from the
public source repository, while GitHub associates GHCR packages with the
private repository whose workflow publishes them. Do not publish until GHCR
visibility is verified as private and package permissions are restricted to
the trusted release audience.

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

3. Start the launcher from Linux/WSL2:

   ```sh
   python3 components/local-runner/run_local.py \
     --token-file "$HOME/.config/local-release-runner/token"
   ```

The launcher verifies the private token-file permissions and local Linux
Docker socket. It resolves the fixed local image tag to a content-addressed
image ID, checks its title, pinned runner version, full commit SHA and omission
of the OCI source-link label, then starts a read-only, non-root, disposable
container. Only a private temporary copy of the token, the local Docker socket
and a temporary work directory are mounted; the operator's original token file
is preserved and not mounted. The entrypoint removes the copy and verifies its
absence before running `config.sh`, so `run.sh` and workflow code cannot read that file. The
launcher removes the temporary token directory and work directory on normal
completion and handled failures. Abrupt termination or host power loss can
prevent cleanup; after an interruption, inspect and remove stale
`/tmp/local-release-token-*` directories before reuse.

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

Runner registration uses GitHub's `--ephemeral` mode and processes one job.
After the job, the runner deregisters and the launcher removes the container
and temporary directories. If the container is stopped before it completes
a job, check the private repository's runner settings and remove any stale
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

The suite requires Python 3.12 or later and Bash. Build-time validation is
separate: `docker build` downloads the pinned GitHub runner release asset and
resolves pinned base images.
