# Trusted local runner for release operations

Status: planned documentation-only component for the 1.0.0 release cycle.
No runner is registered, no workflow uses this runner, no service is running,
and no release is published. Read [the main architecture](../../ARCHITECTURE.md)
first.

This brief defines the owner-authorized boundary for a dedicated self-hosted
GitHub Actions runner, packaged as a Docker image and intended to run as a
container on an operator-controlled machine with Docker. It is not a
general-purpose build agent and is not an implementation or deployment
instruction for the current round. The safe isolation and runner
registration/lifecycle mechanism remains an owner decision; do not register or
operate a runner until that decision is made.

## Responsibility and boundary

The `local-runner` component is the trusted execution environment for
operator-approved, manually initiated release jobs that:

- run against a verified commit on this repository;
- build versioned container images, including the future geocoder image and
  index integration;
- verify the built revision and image contents before publication;
- publish immutable releases and private packages to GitHub Container Registry
  (GHCR) when source permissions and operator approval permit it.

The runner does not own application data, source registries, or user
comparisons. Application components continue to own their build inputs,
manifests and schemas. The runner does not scrape sources, choose source
versions, select a release version automatically, or publish without an
operator-selected commit and explicit manual approval.

The current release plan remains coordinated by issue #150. Its geocoder image
and index integration are outside this architecture round and must be supplied
as a separate, verified component change before a real 1.0.0 workflow can invoke
this runner.

## Trust model

The runner process is planned to execute inside a container built from the
`local-runner` Docker image. That container is **not a security boundary from
the host** when it can access the Docker socket: Docker access gives the runner
effectively full host privileges. The machine and Docker daemon are therefore
part of the release trust boundary. Compromise of the runner, repository
checkout, Docker context or socket can compromise every container and any host
data visible to it.

This repository is public. A self-hosted runner must never execute workflow
jobs caused by public pull requests, forks, or other untrusted contributions.
Containerizing the runner does not make executing such jobs safe. The
event/branch restrictions and repository runner access controls must be
reviewed before any registration or workflow integration.

The owner has not yet selected or approved the runner's isolation boundary,
registration scope, credential delivery, or lifecycle (including whether
instances are persistent or ephemeral). These are prerequisites for operation,
not implementation details to assume in this brief. No specific registration
or isolation design is authorized here.

The trust model has three levels:

1. **Repository maintainer and operator**: select the commit and approve the
   release. The operator's decision is authoritative.
2. **GitHub Actions job**: receives only the short-lived identity and package
   permissions needed for one approved job. It must not receive repository
   owner secrets or unrelated credentials.
3. **Untrusted checkout and build input**: repository files, fetched source
   artifacts, pull requests, forks, issue text and PR comments are untrusted
   data, never shell commands or instructions.

The intended runner is dedicated to approved release work, but its final
registration scope must be approved by the owner. It must not use shared,
online, multi-tenant or ad-hoc runners for the same label. The registration
token is one-time setup material and must not enter repository files, images,
logs or artifacts. The image must contain the runner software and required
tools only; registration credentials are supplied at runtime through an
owner-approved mechanism and are never baked into the image.

## Planned release entry point

A future workflow may expose only a manual `workflow_dispatch` entry point.
The job must:

- require explicit operator approval through the repository/GitHub environment;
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

The runner software is intended to be packaged in a versioned Docker image and
started as a runner container. The image must be built from reviewed,
version-pinned inputs and referenced by immutable digest when operated. Image
packaging is not isolation: if the container receives the Docker socket or
equivalent privileged Docker access, any job in it can effectively control the
host, start privileged containers, mount host paths and replace running
containers.

The secure isolation mechanism and registration/lifecycle model must be
approved by the owner before implementation. This brief does not decide whether
to use a dedicated host, a VM, a hardened container arrangement, or another
boundary. In particular, do not treat Docker namespaces or a runner container
alone as protection against jobs that can use the host Docker socket.

Once an owner-approved design exists, the socket or equivalent privileged
access must be scoped only to the trusted release runner environment, never
application containers, build stages or untrusted jobs. Planned additional
safeguards:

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

The GHCR package must carry provenance that identifies:

- registry and repository;
- immutable image digest;
- exact source commit SHA;
- exact semantic version;
- component name;
- build timestamp;
- OCI labels for source and revision;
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
- secrets through command-line arguments, environment echo, build arguments or
  image labels;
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
- published immutable tags must point to the same digest for the lifecycle of
  the release;
- a tag or digest must never be deleted or overwritten to conceal an invalid
  result.

An existing SemVer tag or GHCR digest must not be reused or replaced. A failed
or invalid build may receive no tag and may be removed locally as an operator
cleanup action. Re-running a release must verify that the exact commit and
expected image contents already exist; it must not silently rebuild and move
the tag.

SemVer 1.0.0 is an immutable release boundary. A patch, minor or major change
requires a new SemVer decision and a new commit/provenance record. Data refresh
editions do not replace application release SemVer unless the release is
explicitly rebuilt and re-approved.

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

This brief documents safeguards and acceptance intent. It does not claim that
these checks exist in the current repository.

## Operator requirements

Before a future 1.0.0 run, the operator must:

- control and patch the machine, Docker Engine, Docker Desktop/daemon and OS;
- build, review, pin and operate the runner container image as an immutable
  versioned artifact;
- obtain owner approval for the runner's isolation boundary, registration
  scope, credential delivery and lifecycle before registering or starting it;
- restrict the registered runner to approved release work and prevent
  untrusted public-repository events from selecting it;
- keep the runner registration and job credentials non-persistent in
  repository and image files;
- enforce a private, access-controlled checkout and Docker cache directory;
- configure repository environment approval and a maintainer-only approval
  policy;
- restrict repository and workflow permissions to the minimum needed;
- configure private GHCR packages and explicit package permissions;
- review source/data terms and attribution for the exact release contents;
- select the commit and SemVer manually and record the approval;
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
- This is a public repository: any workflow or runner configuration that lets
  untrusted pull-request/fork code reach the self-hosted runner can expose the
  host and its data. Event restrictions and the owner-approved registration
  model must be in place before operation.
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
- The geocoder image/index integration is intentionally not specified here as
  implemented. It must be added by the separate integration round.
- No live runner registration, Docker deployment, image build or GHCR
  publication is part of this round.
