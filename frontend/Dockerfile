# ── Build stage ───────────────────────────────────────────────
FROM node:26-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

# ── Serve stage ───────────────────────────────────────────────
# nginxinc/nginx-unprivileged runs the master process as a non-root user
# (uid 101) out of the box, with no extra capabilities required. It works
# unchanged here because nginx.conf already listens on 3000, which is an
# unprivileged port.
FROM nginxinc/nginx-unprivileged:alpine AS runner

COPY --from=builder /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY nginx-hardening.conf /etc/nginx/conf.d/00-hardening.conf

EXPOSE 3000

# wget is provided by busybox in the alpine base image.
# "localhost" can mean ::1 there, but nginx listens on IPv4 only.
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD wget --quiet --spider http://127.0.0.1:3000/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
