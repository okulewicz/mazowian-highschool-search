---
name: versioned-local-deploy
description: Tag the exact Git commit and Docker images consistently for a verified local deployment.
---

# Versioned local deployment

1. Select the verified commit to deploy and a unique Docker-compatible version
   tag. Create a Git tag pointing to that exact commit and publish it when
   authorized; do not move an existing version tag.
2. Build each changed application image from that committed tree, not from a
   dirty worktree. Give the images the same version tag as Git and record the
   full commit in `org.opencontainers.image.revision`.
3. Preserve previous version tags. Deploy the tagged images only when
   authorized, retaining the intended binding, volumes and configuration.
   Upstream pinned images need not be rebuilt when unchanged.
4. Verify the Git tag resolves to the intended commit, image labels and
   running containers match the tag, and the service responds. Report the
   deployment address and tag. Graphs and downloaded feeds in volumes are
   separate versioned data, not implied by an image tag.
