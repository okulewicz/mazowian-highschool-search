FROM node:22.15.0-alpine@sha256:ad1aedbcc1b0575074a91ac146d6956476c1f9985994810e4ee02efd932a68fd AS build
WORKDIR /app
COPY components/frontend/package.json components/frontend/package-lock.json ./
RUN npm ci
COPY components/frontend/ ./
ARG APP_VERSION=
ENV VITE_APP_VERSION=$APP_VERSION
RUN npm run build

FROM golang:1.25.5-alpine@sha256:ac09a5f469f307e5da71e766b0bd59c9c49ea460a528cc3e6686513d64a6f1fb AS routing-queue-build
WORKDIR /app
COPY components/frontend/routing-queue/ ./
RUN GO111MODULE=off go test ./... && CGO_ENABLED=0 GO111MODULE=off go build -trimpath -o /routing-queue .

FROM mcr.microsoft.com/playwright:v1.66.0-noble@sha256:34fd38488e4367bb217f88795119f8f07eb2822ee8684d7f24d3430945319bbe AS e2e
WORKDIR /app
COPY components/frontend/package.json components/frontend/package-lock.json ./
RUN npm ci
COPY components/frontend/ ./
CMD ["npm", "run", "test:e2e"]

FROM node:22.15.0-alpine@sha256:ad1aedbcc1b0575074a91ac146d6956476c1f9985994810e4ee02efd932a68fd AS style
WORKDIR /app
COPY components/frontend/src/map-style.ts components/frontend/src/emit-style.ts ./
RUN node --experimental-strip-types emit-style.ts > style.json

FROM alpine:3.21 AS fonts
# Noto Sans (SIL OFL) glyph ranges from openmaptiles/fonts; only the one font stack used by the style is kept.
ADD --checksum=sha256:3a7a6c2dcd940a840aa6ffac8f39758252a667a0b329945b071fb44bf00e7f47 https://github.com/openmaptiles/fonts/releases/download/v2.0/v2.0.zip /fonts.zip
RUN unzip -q /fonts.zip "Noto Sans Regular/*" -d /fonts

# tileserver-gl renders the basemap server-side, so nginx runs in the same image on top of it.
FROM maptiler/tileserver-gl:v5.8.0@sha256:927d17fd850e406a837dfb7ea9028c92ab25acc84a6a9d300a6d2c0fddd32102
ARG REVISION=unknown
LABEL org.opencontainers.image.revision=$REVISION \
      org.mazowian.source_repository="https://github.com/okulewicz/mazowian-highschool-search"
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx wget \
    && rm -rf /var/lib/apt/lists/* /etc/nginx/sites-enabled/default /etc/nginx/conf.d/* \
    && useradd --system --no-create-home --shell /usr/sbin/nologin nginx \
    && sed -i 's/^user .*/user nginx;/' /etc/nginx/nginx.conf \
    && ln -sf /dev/stderr /var/log/nginx/error.log \
    && touch /etc/nginx/tls.conf \
    && mkdir -p /var/cache/nginx/tiles && chown nginx:nginx /var/cache/nginx/tiles
COPY components/frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY components/frontend/graph-manifest.sh /docker-entrypoint.d/40-graph-manifest.sh
COPY components/frontend/routing-queue.sh /docker-entrypoint.d/50-routing-queue.sh
COPY components/frontend/tile-renderer.sh /usr/local/bin/tile-renderer
COPY components/frontend/entrypoint.sh /usr/local/bin/frontend-entrypoint
COPY --from=routing-queue-build /routing-queue /usr/local/bin/routing-queue
COPY --from=style /app/style.json /opt/render/style.json
COPY --from=fonts /fonts /opt/render/fonts
RUN sed -i 's/\r$//' /docker-entrypoint.d/*.sh /usr/local/bin/tile-renderer /usr/local/bin/frontend-entrypoint \
    && chmod 755 /docker-entrypoint.d/*.sh /usr/local/bin/tile-renderer /usr/local/bin/frontend-entrypoint
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080 8443
# The base image probes its own renderer on port 8080, which nginx owns here.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["node", "-e", "fetch('http://127.0.0.1:8080/').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"]
ENTRYPOINT ["/usr/local/bin/frontend-entrypoint"]