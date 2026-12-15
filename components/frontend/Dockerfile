FROM node:22.15.0-alpine AS build
WORKDIR /app
COPY components/frontend/package.json components/frontend/package-lock.json ./
RUN npm ci
COPY components/frontend/ ./
RUN npm run build

FROM golang:1.25.5-alpine@sha256:ac09a5f469f307e5da71e766b0bd59c9c49ea460a528cc3e6686513d64a6f1fb AS routing-queue-build
WORKDIR /app
COPY components/frontend/routing-queue/ ./
RUN GO111MODULE=off go test ./... && CGO_ENABLED=0 GO111MODULE=off go build -trimpath -o /routing-queue .

FROM mcr.microsoft.com/playwright:v1.66.0-noble AS e2e
WORKDIR /app
COPY components/frontend/package.json components/frontend/package-lock.json ./
RUN npm ci
COPY components/frontend/ ./
CMD ["npm", "run", "test:e2e"]

FROM nginx:1.28.0-alpine
ARG REVISION=unknown
LABEL org.opencontainers.image.revision=$REVISION \
      org.mazowian.source_repository="https://github.com/okulewicz/mazowian-highschool-search"
COPY components/frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY components/frontend/graph-manifest.sh /docker-entrypoint.d/40-graph-manifest.sh
COPY components/frontend/routing-queue.sh /docker-entrypoint.d/50-routing-queue.sh
COPY --from=routing-queue-build /routing-queue /usr/local/bin/routing-queue
RUN sed -i 's/\r$//' /docker-entrypoint.d/40-graph-manifest.sh /docker-entrypoint.d/50-routing-queue.sh \
    && chmod 755 /docker-entrypoint.d/40-graph-manifest.sh /docker-entrypoint.d/50-routing-queue.sh \
    && touch /etc/nginx/tls.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080 8443
