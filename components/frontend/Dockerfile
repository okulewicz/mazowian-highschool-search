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

FROM nginx:1.28.0-alpine@sha256:30f1c0d78e0ad60901648be663a710bdadf19e4c10ac6782c235200619158284
ARG REVISION=unknown
LABEL org.opencontainers.image.revision=$REVISION \
      org.mazowian.source_repository="https://github.com/okulewicz/mazowian-highschool-search"
COPY components/frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY components/frontend/graph-manifest.sh /docker-entrypoint.d/40-graph-manifest.sh
COPY components/frontend/routing-queue.sh /docker-entrypoint.d/50-routing-queue.sh
COPY --from=routing-queue-build /routing-queue /usr/local/bin/routing-queue
RUN sed -i 's/\r$//' /docker-entrypoint.d/40-graph-manifest.sh /docker-entrypoint.d/50-routing-queue.sh \
    && chmod 755 /docker-entrypoint.d/40-graph-manifest.sh /docker-entrypoint.d/50-routing-queue.sh \
    && touch /etc/nginx/tls.conf \
    && mkdir -p /var/cache/nginx/tiles && chown nginx:nginx /var/cache/nginx/tiles
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080 8443
