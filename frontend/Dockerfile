FROM node:24.23.0-slim@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f AS build
WORKDIR /app
RUN corepack enable && corepack prepare pnpm@11.17.0 --activate
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY . .
RUN pnpm run generate

# Caddy 2.11.9 is the latest release but its official binary ships vulnerable Go
# libraries: rebuild it with a patched toolchain and modules. Go back to the official
# binary (delete this stage and the COPY below) once a newer Caddy image passes the scan.
FROM golang:1.27.5-alpine@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS caddy
WORKDIR /src
RUN printf '%s\n' \
      'package main' \
      'import (' \
      '  caddycmd "github.com/caddyserver/caddy/v2/cmd"' \
      '  _ "github.com/caddyserver/caddy/v2/modules/standard"' \
      ')' \
      'func main() { caddycmd.Main() }' > main.go \
    && go mod init caddy \
    && go get github.com/caddyserver/caddy/v2@v2.11.9 \
      golang.org/x/net@v0.64.0 github.com/klauspost/compress@v1.20.2 \
    && go mod tidy \
    && CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /caddy .

# Static files only: no Node at runtime. The dev stack stops at the `build` stage.
FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
# `apk upgrade` picks up Alpine security fixes newer than the pinned base image.
RUN apk upgrade --no-cache
COPY --from=caddy /caddy /usr/bin/caddy
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/.output/public /srv
# Unprivileged: port 8080, Caddy's state in /tmp
ENV XDG_DATA_HOME=/tmp XDG_CONFIG_HOME=/tmp
USER 10001:10001
EXPOSE 8080
CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
