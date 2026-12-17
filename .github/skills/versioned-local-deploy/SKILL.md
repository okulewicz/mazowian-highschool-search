---
name: versioned-local-deploy
description: Tag the exact Git commit and Docker images consistently for a verified local deployment.
---

# Versioned local deployment

1. Select the release version from the accumulated `CHANGELOG.md` entries using
   SemVer: increment MAJOR (reset MINOR and PATCH) for incompatible changes,
   increment MINOR (reset PATCH) for backward-compatible functionality, and
   increment PATCH for backward-compatible fixes. The first stable release is
   `1.0.0`. Select the verified integrated commit to deploy and use its exact
   `X.Y.Z` version as the Git tag; publish the tag as a GitHub release
   (`gh release create`) whenever the changelog gained that section, and
   never move an existing version tag.
2. Build each changed application image from that committed tree, not from a
   dirty worktree. Give the images the same `X.Y.Z` version tag as Git and
   record the full commit in `org.opencontainers.image.revision`.
3. Preserve previous version tags. Deploy the tagged images only when
   authorized, retaining the intended binding, volumes and configuration.
   Upstream pinned images need not be rebuilt when unchanged.
4. Verify the Git tag resolves to the intended commit, image labels and
   running containers match the version, and the service responds. Report the
   deployment address and version. Graphs and downloaded feeds in volumes are
   separate versioned data, not implied by an image tag.
