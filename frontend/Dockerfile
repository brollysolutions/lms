FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG VITE_BASE_PATH=/skillforge/
ARG VITE_PUBLIC_SITE_ORIGIN
RUN VITE_BASE_PATH="$VITE_BASE_PATH" VITE_PUBLIC_SITE_ORIGIN="$VITE_PUBLIC_SITE_ORIGIN" npm run build -- --outDir /app/dist-gateway

FROM ghcr.io/nginx/nginx-unprivileged:stable-alpine
ARG GATEWAY_CONFIG=nginx.conf
ARG GATEWAY_WEB_ROOT=/usr/share/nginx/html/skillforge
COPY infra/docker/${GATEWAY_CONFIG} /etc/nginx/nginx.conf
COPY --from=build /app/dist-gateway ${GATEWAY_WEB_ROOT}
EXPOSE 8080
# No template rewriting is needed on the read-only container filesystem.
ENTRYPOINT ["nginx"]
CMD ["-g", "daemon off;"]
