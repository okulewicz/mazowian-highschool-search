# Trusted local runner for release operations

Status: the Linux/amd64 runner image supports both one-job ephemeral use and a
persistent service mode. No runner is registered or running; no workflow uses
this runner and no image or release is published. Read
[the main architecture](../../ARCHITECTURE.md) first.

The owner decided on 15 Dec 2026 that a Dockerized self-hosted runner will use
the separate private release repository `okulewicz/mazowian-highschool-search-release`,
accessible only to trusted people, and the operator's local Docker daemon.
This keeps runner eligibility and release workflow access outside the public
source repository. It is a GitHub access-control boundary, not host isolation:
Docker socket access still grants jobs effective control of the host.

## Responsibility and boundary

The `local-runner` component is the trusted execution environment for
release jobs manually initiated in the private repository with
`workflow_dispatch`. Once dispatched, an online persistent runner accepts an
eligible job automatically; it does not wait for local queue inspection or a
second operator approval. Jobs:

- run against a verified commit on this repository;
- build versioned container images, including the indexed geocoder image;
- verify the built revision and image contents before publication;
- publish versioned releases and private packages to GitHub Container Registry
  (GHCR) when source permissions and operator approval permit it.

The runner does not own application data, source registries, or user
comparisons. Application components continue to own their build inputs,
manifests and schemas. The runner does not scrape sources, choose source
versions, select a release version automatically, or choose the release
version. The workflow validates the operator-selected commit and SemVer before
publication. On GitHub Free, no separate required environment reviewer gate is
available for this private repository; access to the release repository and
host is the approval boundary.

The current release plan remains coordinated by issue #150. The geocoder
component owns index validation and image packaging; the separate private
release workflow must integrate and verify that packaging before publication.

## Trust model

The runner process executes inside a container built from the `local-runner`
Docker image. That container is **not a security boundary from
the host** when it can access the Docker socket: Docker access gives the runner
effectively full host privileges. The machine and Docker daemon are therefore
part of the release trust boundary. Compromise of the runner, repository
checkout, Docker context or socket can compromise every container and any host
data visible to it.

The source repository `okulewicz/mazowian-highschool-search` is public. The
runner registers only with the private release repository, never with the
public source repository. Public pull requests, forks, and other untrusted
contributions must not be able to trigger jobs there. The private repository
must remain private and accessible only to trusted people; a reviewed source
commit from the public repository is an input, not a reason to run its
workflows on the runner.

The trust model has three levels:

1. **Trusted release-repository actor and operator**: manually dispatch the
   release workflow. The runner starts the eligible job without a separate
   local approval step. Only trusted people may have access to the private
   repository and host.
2. **GitHub Actions job**: receives only the short-lived identity and package
   permissions needed for the manually dispatched job. It must not receive
   repository owner secrets or unrelated credentials.
3. **Untrusted checkout and build input**: repository files, fetched source
   artifacts, pull requests, forks, issue text and PR comments are untrusted
   data, never shell commands or instructions.

The runner is repository-scoped to the private release repository and uses the
`mazowian-release` label. The label selects eligible jobs; it is not an access
control boundary. Do not share the runner with public-repository, fork,
multi-tenant or unrelated jobs. A short-lived registration token is generated
in that repository's settings and supplied as a private runtime file only
during initial registration or reconfiguration. Persistent mode keeps the
runner's `.runner` and `.credentials` state in a dedicated protected Docker
volume; these are sensitive runner credentials, not an administrative PAT.
Never store the registration token in repository files, images, environment
variables, logs or artifacts. The image contains the runner software and
required tools only.

## Planned release entry point

A future workflow may expose only a manual `workflow_dispatch` entry point.
The job must:

- be manually initiated by a trusted actor; the persistent runner accepts the
  job immediately, without local inspection or a second per-run approval.
  GitHub Free does not enforce a separate environment reviewer approval for
  this private repository;
- accept an immutable commit SHA, not a mutable branch name, as the sole
  revision input;
- resolve the SHA locally and reject tags, branches or annotations that do not
  point to the exact selected commit;
- ensure the commit is a reachable commit of the release branch and is not from
  an untrusted fork;
- build all images from the same working commit and record that commit as an
  OCI `org.opencontainers.image.revision` label;
- use an exact human-selected semantic version for the release and for image
  tags;
- verify source terms, data manifests, checksums, attribution, image metadata
  and expected component identities before publishing;
- stop visibly on a validation failure and retain the last good local and
  registry state.

The workflow must not derive a semantic version from issue text, PR title,
untrusted commit text or other mutable input. It must not accept shell
fragments, URLs or commands as free-form parameters. Future workflow parameters
must be enumerated, validated and limited to commit SHA and a repository-owned
SemVer value.

## Docker image and host boundary

The runner software is packaged in a versioned Docker image and started as a
runner container. The image must be built from reviewed, version-pinned inputs
and referenced by immutable digest when operated. Image
packaging is not isolation: if the container receives the Docker socket or
equivalent privileged Docker access, any job in it can effectively control the
host, start privileged containers, mount host paths and replace running
containers.

Ubuntu package installation remains version-pinned, including Python 3.12.3.
The image uses `archive.ubuntu.com` for `noble-security`: CI received 404s for
package versions listed by `security.ubuntu.com`, while the same packages
installed successfully from the archive mirror.

The selected control-plane isolation is the separate private release
repository and its trusted membership. It does not isolate the host from a
trusted or compromised job. The runner service scopes the socket to its
dedicated container and does not expose it to application containers or public
repository jobs. A persistent runner automatically accepts every eligible job
from the private repository; matching labels do not restrict which workflow
can request it. Additional safeguards:

- no runner or application container is allowed to publish itself;
- no rootless false assumption is made: Docker socket access is treated as
  host-level trust;
- host data paths are allowlisted and bind-mounted read-only unless a build
  explicitly needs a dedicated writable output directory;
- the runner host exposes no Docker API outside the local machine;
- remote shell access, unattended logins and interactive debugging are disabled
  unless the operator deliberately enables them outside the release workflow;
- the checkout, build cache and release output use dedicated volumes or
  directories with known ownership and retention;
- stale build caches are disposable and are never used as evidence of source
  provenance or source permission.

Docker socket access, privileged build features or external build runtimes
must be declared as a limitation of every release run. The runner must not
promise isolation comparable to a hosted ephemeral runner.

## GHCR trust and authentication

The future workflow must publish to GHCR through the job's short-lived
`GITHUB_TOKEN`. Package publication permissions must be restricted to the
minimum repository and package scope required for the release.

Before a package exists, the workflow must obtain or define access through
repository/package settings so that:

- the package is private;
- publication is allowed only to the repository's package namespace;
- package access is private by default;
- access to pull/read or re-use images is explicitly granted by package
  permissions;
- no personal access token, registry password or long-lived GHCR credential is
  stored on the runner or in repository variables.

The job identity must have `packages: read` only when verification needs to
inspect a package and `packages: write` only for the explicitly approved
publication step. Pull access for a runtime environment must use the job or
deployment identity with least privilege; a maintainer's personal credentials
must not be baked into setup scripts or artifacts.

GitHub automatically associates a GHCR package with the repository whose
workflow publishes it. Keep that association private: verify package
visibility is private and limit package permissions to the trusted release
audience before publication. Do not set `org.opencontainers.image.source` to
the public source repository, which could link the package to that repository
and inherit public access. Do not mislabel the private workflow repository as
the source either. Record the true source repository
(`okulewicz/mazowian-highschool-search`) and exact commit in release
provenance outside that OCI source label; the image's `revision` label remains
the commit SHA.

The GHCR package must carry provenance that identifies:

- registry and repository;
- immutable image digest;
- exact source commit SHA;
- exact semantic version;
- component name;
- build timestamp;
- OCI revision label for the exact source commit;
- any approved source/data edition relevant to the image.

## Input validation and data permissions

Only a validated commit is eligible for release. Repository code is code:
script text, Docker build arguments and workflow values are executed or passed
according to the pinned implementation, but are never an authorization to
bypass source terms.

Before publication, the release operator must verify the source permissions
for every data artifact included or derived in an image. This component
records no exemption and makes no silent redistribution approval. Planned
checks include:

- transport source and attribution manifests retain source URL, retrieval,
  edition, licence/terms status and approval state;
- OSM-derived data retains ODbL attribution and share-alike notices;
- GTFS provider terms remain separately classified; the 1.0.0 plan does not
  override existing unapproved redistribution decisions;
- the geocoder index edition and its OSM snapshot provenance are recorded
  when that future integration is supplied;
- school catalog data is published only after the applicable source
  permissions and attribution checks from issue #150 and related issues are
  satisfied;
- data manifests match image contents and immutable snapshot identities;
- no personal project export, browser-local project, home location, reviewer
  annotation or credential is present in the build context or image.

The release job must fail rather than publish if required approval, attribution
or manifest validation is missing. It must not infer permission from a
downloaded file or from source data.

## Prohibited work

The runner must never accept or execute:

- pull-request or fork text as a shell command;
- PR comments, issue bodies, commit messages or branch names as shell
  arguments;
- generated build scripts influenced directly by untrusted issue or PR content;
- untrusted pull-request or fork code that has not passed repository and
  maintainer trust boundaries;
- workflows triggered by `pull_request`, `pull_request_target`,
  `issue_comment`, `workflow_run` or untrusted fork events;
- secrets through build arguments, image labels, Docker environment or logs;
- the one-time registration token anywhere except its runtime secret file and
  the official runner `config.sh --token` argument during configuration;
- a mutable `latest`, branch name or unspecified commit as a release target;
- publication when source permissions, source evidence or data validation is
  unresolved.

The runner must not be granted permission to modify repository branches,
release notes or workflow files unless a separately reviewed future component
explicitly requires it. Publication must not use a maintainer PAT.

## Privacy and log safety

The release workflow must not collect or publish personal project data.
Address searches, route coordinates, browser-local projects and reviewer
comments remain outside this release process.

Logs must not contain:

- GitHub registration or job tokens;
- GHCR credentials or package pull credentials;
- personal access tokens or cloud keys;
- `.env` contents;
- arbitrary source pages or scraped text;
- home addresses or route coordinates;
- browser-local projects or reviewer annotations;
- private source payloads or data records not authorized for redistribution.

The implementation should emit only a release identifier, commit SHA,
component/build status, immutable digests, source permission status and
attribution checks needed for operator review. The operator may retain local
Docker build logs for troubleshooting, but they must be access-controlled and
purged according to host policy.

## Reproducibility and versioning

For a release:

- the Git tag and all related package/image tags must use the exact approved
  SemVer, for example `1.0.0`;
- component image tags should share the release SemVer and may add a stable
  component prefix only if collision is avoided;
- OCI revision labels and Git release provenance must identify the same commit;
- dependencies, base images and build tools must be digest-pinned or resolved
  to an exact reproducible lock;
- package and image tags are mutable references; record the immutable manifest
  digest as the identity of each published image;
- a release tag must never be deleted or repointed to conceal an invalid result.

Never move an existing SemVer tag to different content. On retry, inspect the
existing tag and report its digest only if the commit and expected image
contents match; otherwise stop. A digest identifies content and is immutable.
A failed or invalid build may receive no tag and may be removed locally as an
operator cleanup action.

SemVer 1.0.0 is a fixed release boundary. A patch, minor or major change
requires a new SemVer decision and a new commit/provenance record. Data refresh
editions do not replace application release SemVer unless the release is
explicitly rebuilt and re-approved.

## Implemented container and launcher

The implementation in this component consists of `Dockerfile`,
`runner-entrypoint.sh`, `run_local.py`, `run_local_windows.ps1`, and
`test_runner.py`.

- The image is Linux/amd64, built from digest-pinned Ubuntu/.NET runtime and
  Docker CLI images. The Actions runner release is pinned to 2.339.0 and
  verified against GitHub's published SHA-256 digest. Git, curl, libatomic and
  Python 3 package versions are pinned.
- The runner image carries `org.mazowian.runner.persistent-contract=1` to
  identify this entrypoint's persistent-state contract. `/runner-state` is
  created in the image as UID/GID 10001 with mode 0700; CI verifies a newly
  created Docker volume is writable by that UID.
- The image includes the official Actions runner, Git, Docker CLI, Buildx and
  Compose v5.1.4 copied from the digest-pinned CLI image and Python 3.12.3; the
  Dockerfile checks both runtime versions during build. It runs as a non-root
  user by default; the Linux launcher uses the invoking non-root Linux user,
  while the Windows launcher uses image UID 10001. Both add the Docker socket's
  group ID.
- The launcher is fixed to
  `https://github.com/okulewicz/mazowian-highschool-search-release`. It rejects
  a non-private-repository target in the entrypoint, requires a regular
  registration-token file with no group/other access, and does not pass the
  token as a Docker environment variable.
- The Linux launcher forces Docker to use `/var/run/docker.sock`, not a remote
  Docker context. The Windows launcher requires Docker Desktop's local
  `desktop-linux` named-pipe context, verifies its endpoint and Linux engine,
  and does not require a user-installed WSL distribution. It determines the
  socket's group ID in a disposable probe and adds that GID to the runner
  container without changing daemon permissions (Docker Desktop on this host
  uses GID 0).
- Both launchers resolve the local image tag to its immutable image ID, check
  the expected version/full revision and reject an OCI source-link label. They
  copy the operator's token file into a private temporary directory, mount that
  directory instead of the original file, and remove the copy before
  `config.sh`. Windows file modes on Docker Desktop mounts are not a reliable
  representation of Windows ACLs: the entrypoint copies that ACL-protected
  source to a new mode-0600 file in `/run` tmpfs, removes and verifies the
  removal of the mounted copy, and then consumes and removes the tmpfs copy.
  Any failure aborts before configuration. The runner process and workflow code
  cannot access either copy. A `finally` cleanup removes the temporary token
  directory after normal completion and handled errors. Abrupt host termination
  or power loss can prevent that cleanup; stale copies must be removed by the
  operator before reuse.
  It runs with a read-only root filesystem, dropped Linux capabilities,
  `no-new-privileges`, temporary `/run` and `/tmp`, and `--rm`. The `/run`
  tmpfs explicitly allows execution for the runner binaries copied there. Only the
  temporary token-copy directory, Docker socket and temporary workspace are
  mounted.
- A fixed Docker container name prevents launching concurrent runner
  containers against the same local daemon.
- `RUNNER_MODE=ephemeral` remains the default for the local launchers and
  configures one `--ephemeral` job. `RUNNER_MODE=persistent` requires an
  explicitly configured `RUNNER_RUNTIME_DIR` backed by a dedicated writable
  persistent volume mounted at `/runner-state`. Initial registration consumes
  the short-lived token, then saves the runner state in that volume. On
  container restart, the entrypoint validates and reuses the saved registration
  without a token, refreshing runner files from the pinned image while
  preserving registration credentials; all three registration files
  (`.runner`, `.credentials`, `.credentials_rsaparams`) are required and
  incomplete state fails closed rather than registering a duplicate.
  Persistent mode omits `--ephemeral` and stays
  online for future jobs. The private release repository owns the deployment
  Compose file and host bootstrap. Its Compose service must set
  `restart: unless-stopped`, mount `/runner-state` as a dedicated writable
  volume, set a valid `RUNNER_NAME`, and provide `RUNNER_WORK_DIR` as an
  existing writable absolute path backed by a volume or tmpfs. It must mount
  the one-time token through a protected runtime directory.
  The token must never be embedded in the image or passed as an environment
  value. On Windows, Docker Desktop runs this Linux container after user
  sign-in and local engine startup; pre-login availability is not promised.
  Host autostart and runner registration are not installed by this application
  repository.
- The token is not baked into the image or printed; the official config
  process can expose its argument to host-level administrators while it runs.
  Persistent `.credentials` state remains sensitive and can be accessed by
  jobs running as the same runner user; only trusted release workflows may run.
  The runner must be updated on a controlled schedule and within GitHub's
  63-day update window when automatic updates are disabled.
- `org.opencontainers.image.revision` is required to be a full Git commit SHA.
  `org.opencontainers.image.source` is deliberately omitted. The public source
  repository and source commit belong in out-of-band release provenance, not a
  label that could link the GHCR package to the public repository.
- Synthetic tests use fake runner scripts and mocked Docker calls. They cover
  one-job and persistent restart behavior, but do not contact GitHub, register
  a runner, start Docker jobs or publish an image.
- `run_local_windows.ps1 -VerifyOnly` accepts only the synthetic token fixture
  and runs the actual entrypoint with synthetic configuration and runner
  scripts to verify Windows mounts, token deletion and Docker socket access
  without GitHub registration.

Build and test instructions are in [README.md](README.md). Local image build
and OCI-label inspection are validation only; the image remains local.

## Planned verification

A future 1.0.0 workflow should verify at minimum:

1. commit SHA belongs to an approved release branch and matches the dispatch
   input;
2. Git working tree and submodules, if any, contain no unresolved or unexpected
   source changes;
3. source terms and data manifests are present and approved for distribution;
4. geocoder integration is supplied, index provenance is present and image
   compatibility is verified, if included in that release;
5. each image build has the exact source revision label and component metadata;
6. no private package, secret, personal project or coordinate-bearing payload
   is detectable in the image or logs;
7. image digests and metadata match the release manifest;
8. private GHCR publication succeeds only after all checks pass;
9. a post-publish pull/inspection uses a least-privilege read identity and
   verifies digest and expected manifest;
10. an operator-visible release record links Git commit, SemVer, package digest
    and source/data approval status.

This brief documents both implemented local safeguards and future release
workflow acceptance criteria. It does not claim that the release workflow or
GHCR publication exists.

## Operator requirements

Before a future 1.0.0 run, the operator must:

- control and patch the machine, Docker Engine, Docker Desktop/daemon and OS;
- build, review, pin and operate the runner container image as an immutable
  versioned artifact;
- keep `okulewicz/mazowian-highschool-search-release` private and grant access
  only to trusted people;
- create a short-lived repository-level registration token in that private
  repository only for initial persistent-runner registration or
  reconfiguration; never use a token for the public source repository;
- keep persistent runner credentials in the protected, dedicated runner-state
  volume; never back them up to repository files, logs or images;
- use persistent mode only for the dedicated private release repository; keep
  the one-job ephemeral launchers for isolated operator checks;
- keep untrusted public-source events from triggering private release jobs;
- treat all private-repository workflows that can request the runner as trusted
  host-level code; runner labels are routing metadata, not authorization;
- enforce a private, access-controlled checkout and Docker cache directory;
- restrict repository and workflow-write access to trusted operators. GitHub
  Free does not provide an enforceable separate environment-review gate here;
  a trusted actor's manual dispatch starts the eligible job automatically;
- restrict repository and workflow permissions to the minimum needed;
- configure private GHCR packages and explicit package permissions;
- review source/data terms and attribution for the exact release contents;
- select the immutable commit SHA and SemVer manually in the workflow and
  retain its release record;
- verify that no personal or credential-bearing build context is attached;
- retain or securely discard local build logs according to host policy;
- take a backup or preserve the last known good deployment before an approved
  migration or release operation.

Runner updates, OS updates and Docker updates require operator review because
they can change release behavior and provenance. A release must not silently
use a changed runner binary or Docker engine as if it were reproducible.

## Limitations

- This architecture assumes a trusted operator and a trusted machine. A runner
  container is not host isolation when Docker socket access is available.
- Docker socket access gives full host-level capabilities to build jobs;
  containerization does not remove that risk.
- The source repository is public; runner access is separated into the private
  release repository. Any workflow or access-control mistake that lets
  untrusted code reach that runner can expose the host and its data.
- GitHub Free does not provide a separate required environment reviewer
  approval for the private release repository. Any person with sufficient
  access to dispatch or change a runner-eligible workflow can cause it to run;
  a manual dispatch is not a second approval gate.
- The persistent registration credential is stored in the dedicated runner
  state volume and is available to code running as the runner user. A job may
  compromise that credential and the host; containerization and runner labels
  do not prevent this.
- On Windows, Docker Desktop's sign-in startup means the runner is not
  available before the trusted user's session and Docker daemon are running.
- A checkout or build tool compromise can compromise host state reachable by
  Docker.
- A dedicated runner cannot prevent a maintainer-approved malicious commit
  from publishing data. Approval and source review remain mandatory.
- GitHub Actions only supplies short-lived GHCR/job identities; it cannot
  provide host integrity, source permission clearance or a private source-data
  license.
- A private GHCR package is not an automatic publication exemption for source
  licensing, distribution terms or public attribution obligations.
- The initial 1.0.0 plan is not a reusable CI runner for forks or untrusted
  pull requests.
- The geocoder image packager is implemented separately; integration into the
  private release workflow is not yet complete.
- No live runner registration, hosted workflow integration or GHCR publication
  is part of this round.

## References

- [Adding self-hosted runners](https://docs.github.com/actions/how-tos/manage-runners/self-hosted-runners/add-runners)
- [Managing access to self-hosted runners](https://docs.github.com/actions/how-tos/manage-runners/self-hosted-runners/manage-access)
- [Self-hosted runners reference: ephemeral runners and updates](https://docs.github.com/actions/reference/runners/self-hosted-runners)
- [GitHub Actions secure use reference](https://docs.github.com/actions/reference/security/secure-use)
