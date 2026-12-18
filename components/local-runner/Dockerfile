FROM docker:29.5.3-cli@sha256:546033fd280c01d350b2f6f9f885dc3cf3dc9ac6efd9683055a726af22fd6b54 AS docker-cli

FROM ubuntu:24.04@sha256:b7521181b30c566b297c6b60a0a59124213353c05552c67c76285ffef2866486 AS runner-download
ADD --checksum=sha256:f0838d46be1acab720e7d01fdb60ff7b3b5b6c763c3de9d045aadfcbbb4a1599 \
    https://github.com/actions/runner/releases/download/v2.339.0/actions-runner-linux-x64-2.339.0.tar.gz \
    /tmp/actions-runner.tar.gz
RUN mkdir -p /actions-runner \
    && tar -xzf /tmp/actions-runner.tar.gz -C /actions-runner \
    && rm /tmp/actions-runner.tar.gz

FROM mcr.microsoft.com/dotnet/runtime-deps:8.0-noble@sha256:24f3e6fcca8dd5dd145efd55bfa97d6c9d4931b332fdf32e109373d158e1c0da

ARG SOURCE_REVISION
LABEL org.opencontainers.image.title="Mazowian local release runner" \
      org.opencontainers.image.version="2.339.0" \
      org.opencontainers.image.revision="${SOURCE_REVISION}" \
      org.mazowian.runner.persistent-contract="1"

ENV DEBIAN_FRONTEND=noninteractive \
    DOCKER_HOST=unix:///var/run/docker.sock \
    HOME=/run/home \
    RUNNER_REPOSITORY_URL=https://github.com/okulewicz/mazowian-highschool-search-release

RUN sed -i 's|http://security.ubuntu.com/ubuntu/|http://archive.ubuntu.com/ubuntu/|' \
        /etc/apt/sources.list.d/ubuntu.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        curl=8.5.0-2ubuntu10.17 \
        git=1:2.43.0-1ubuntu7.5 \
        libatomic1=14.2.0-4ubuntu2~24.04.2 \
        python3=3.12.3-0ubuntu2.1 \
    && rm -rf /var/lib/apt/lists/*

RUN printf '%s' "${SOURCE_REVISION}" | grep -Eq '^[0-9a-f]{40}$' \
    || { echo "SOURCE_REVISION must be a full Git commit SHA" >&2; exit 1; }

COPY --from=runner-download /actions-runner /opt/actions-runner-image
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-buildx \
    /usr/local/libexec/docker/cli-plugins/docker-buildx
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-compose \
    /usr/local/libexec/docker/cli-plugins/docker-compose
COPY runner-entrypoint.sh /usr/local/bin/runner-entrypoint
RUN test "$(python3 --version)" = "Python 3.12.3" \
    && test "$(docker compose version --short)" = "5.1.4" \
    && sed -i 's/\r$//' /usr/local/bin/runner-entrypoint \
    && chmod 0755 /usr/local/bin/runner-entrypoint \
    && groupadd --gid 10001 runner \
    && useradd --uid 10001 --gid 10001 --create-home --shell /bin/bash runner \
    && mkdir -p /runner-state \
    && chmod 0700 /runner-state \
    && chown 10001:10001 /runner-state

USER 10001:10001
WORKDIR /opt/actions-runner-image
ENTRYPOINT ["/usr/local/bin/runner-entrypoint"]
