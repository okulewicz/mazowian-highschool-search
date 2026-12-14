FROM node:22.15.0-alpine AS build
WORKDIR /app
COPY components/frontend/package.json components/frontend/package-lock.json ./
RUN npm ci
COPY components/frontend/ ./
RUN npm run build

FROM mcr.microsoft.com/playwright:v1.66.0-noble AS e2e
WORKDIR /app
COPY components/frontend/package.json components/frontend/package-lock.json ./
RUN npm ci
COPY components/frontend/ ./
CMD ["npm", "run", "test:e2e"]

FROM nginx:1.28.0-alpine
ARG REVISION=unknown
LABEL org.opencontainers.image.revision=$REVISION
COPY components/frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
