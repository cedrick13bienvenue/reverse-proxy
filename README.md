# Configure a Reverse Proxy using Nginx

## Overview

This lab sets up a production-ready Nginx reverse proxy that routes incoming HTTP traffic to a Flask backend application. Both services run in isolated Docker containers and communicate over a private Docker network — no host-level routing required. The setup uses Docker Compose for orchestration, includes health checks, security headers, rate limiting, and gzip compression. A multi-stage Docker build keeps the Flask image minimal.

---

## Objectives

- Build a Flask backend served by Gunicorn (WSGI production server)
- Configure Nginx as a reverse proxy with upstream keepalive connections
- Isolate services on a private Docker network (no `host.docker.internal` dependency)
- Apply HTTP security headers, rate limiting, and gzip compression in Nginx
- Use Docker Compose `depends_on: condition: service_healthy` to enforce startup order
- Use multi-stage Docker builds to produce a minimal, non-root Flask image
- Verify the proxy forwards real client IP via `X-Forwarded-For` and `X-Real-IP`

---

## Tools & Versions

| Tool           | Version         |
|----------------|-----------------|
| Docker         | 28.x            |
| Docker Compose | v2.x            |
| Nginx          | nginx:alpine    |
| Python         | 3.12-alpine     |
| Flask          | 3.1.0           |
| Gunicorn       | 23.0.0          |
| OS             | macOS           |

---

## Project Structure

```
reverse-proxy/
├── flask-app/
│   ├── app.py              # Flask application (3 routes)
│   ├── requirements.txt    # Flask + Gunicorn dependencies
│   └── Dockerfile          # Multi-stage build, non-root user
├── nginx-proxy/
│   ├── nginx.conf          # Reverse proxy config (rate limit, headers, gzip)
│   └── Dockerfile          # nginx:alpine, default config removed
├── docker-compose.yml      # Orchestrates both services on a private network
├── screenshoots/           # Evidence screenshots
├── .gitignore
└── README.md
```

![Project structure](screenshoots/01-project-structure.png)

---

## Architecture

```
Browser / curl
     │
     ▼
┌─────────────────────────────┐
│   nginx-proxy (port 8080)   │  ← public-facing, rate-limited
│   Nginx reverse proxy       │
└──────────┬──────────────────┘
           │  private Docker network (backend-net)
           ▼
┌──────────────────────────────┐
│   flask-app (port 5000)      │  ← never exposed to host
│   Gunicorn + Flask           │
└──────────────────────────────┘
```

Nginx resolves `flask-app` by Docker's internal DNS. The Flask container publishes no host ports — it is only reachable through the proxy.

---

## Prerequisites

1. **Docker** >= 24.0 installed and running
2. **Docker Compose** v2.x (bundled with Docker Desktop)

---

## Usage

### 1. Build images

```bash
docker compose build
```

Builds both images:
- `reverse-proxy-flask-app` — multi-stage Python 3.12-alpine, runs as `appuser`
- `reverse-proxy-nginx-proxy` — nginx:alpine with custom config, default config removed

![docker compose build](screenshoots/02-docker-compose-build.png)

---

### 2. Start containers

```bash
docker compose up -d
docker compose ps
```

Docker Compose starts `flask-app` first and waits for its health check to pass before starting `nginx-proxy`. Both containers show `(healthy)` when ready.

![docker compose ps — both healthy](screenshoots/03-docker-compose-up-healthy.png)

---

### 3. Test via browser

Open `http://localhost:8080` in your browser — the root endpoint returns the Flask JSON response including the forwarded client IP.

![Browser — root endpoint](screenshoots/04-browser-root.png)

Open `http://localhost:8080/health` — confirms the backend is reachable through the proxy.

![Browser — health endpoint](screenshoots/05-browser-health.png)

Open `http://localhost:8080/api/data` — returns the API response from Flask.

![Browser — api/data endpoint](screenshoots/07-browser-api-data.png)

---

### 4. Test via curl

```bash
curl http://localhost:8080/
curl http://localhost:8080/health
curl http://localhost:8080/api/data
```

All three endpoints respond through Nginx. The `forwarded_for` and `real_ip` fields in the root response confirm Nginx correctly passes the client IP to Flask.

![curl all endpoints](screenshoots/06-curl-all-endpoints.png)

---

### 5. Verify security headers

```bash
curl -sI http://localhost:8080/
```

Nginx injects the following headers on every response:

```
X-Frame-Options: SAMEORIGIN
X-Content-Type-Options: nosniff
X-XSS-Protection: 1; mode=block
Referrer-Policy: no-referrer-when-downgrade
```

The Nginx version is suppressed (`server_tokens off`).

![Security headers](screenshoots/08-security-headers.png)

---

### 6. Teardown

```bash
docker compose down
```

Stops and removes both containers and the private network.

![docker compose down](screenshoots/09-teardown.png)

---

## Nginx Configuration Highlights

> Reference: [Nginx Docs — ngx_http_proxy_module](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)

| Feature              | Configuration                                       | Why                                                   |
|----------------------|-----------------------------------------------------|-------------------------------------------------------|
| `server_tokens off`  | Hides Nginx version in headers and error pages      | Reduces information exposure to attackers             |
| `proxy_set_header`   | Forwards `X-Real-IP`, `X-Forwarded-For`, `Host`     | Backend sees real client IP, not the proxy IP         |
| `upstream` keepalive | `keepalive 32`                                      | Reuses connections to Flask, reducing latency         |
| `proxy_http_version` | 1.1 + `Connection ""`                               | Required for HTTP keepalive to upstream               |
| Rate limiting        | `limit_req_zone` — 20 req/s with burst 40           | Protects backend from request floods                  |
| Gzip                 | `gzip on`, `gzip_types application/json text/plain` | Reduces response payload size                         |
| Security headers     | `X-Frame-Options`, `X-Content-Type-Options`, etc.   | Mitigates clickjacking, MIME sniffing, XSS            |
| `/health` bypass     | `access_log off` on health route                    | Keeps access logs clean; health polls are noise       |

---

## Flask Dockerfile Highlights

> Reference: [Docker multi-stage builds](https://docs.docker.com/build/building/multi-stage/)

| Decision              | Detail                                                                                      |
|-----------------------|---------------------------------------------------------------------------------------------|
| Multi-stage build     | `builder` installs deps to `/install`, runtime copies only that — no pip/build tools in final image |
| Non-root user         | `appuser` in `appgroup` — container cannot write outside `/app`                             |
| Gunicorn over dev server | 2 sync workers, proper WSGI production server                                            |
| Health check          | Uses `127.0.0.1` explicitly — avoids IPv6 loopback ambiguity on Alpine/musl libc           |

---

## Challenges and How They Were Solved

### 1. `host.docker.internal` is platform-specific

The lab's starter config uses `proxy_pass http://host.docker.internal:5000`, which routes through the host machine. This is macOS/Windows-specific and breaks on Linux. It also exposes the Flask port to the host.

**Fix:** Both services share a `backend-net` bridge network in `docker-compose.yml`. Nginx resolves `flask-app` via Docker's internal DNS (`server flask-app:5000`). The Flask container publishes no host ports.

### 2. `localhost` does not resolve to `127.0.0.1` in Alpine

Alpine uses musl libc, which does not guarantee `localhost` → `127.0.0.1` resolution when IPv6 is present. Docker's health check `wget -qO- http://localhost:5000/health` returned `Connection refused`.

**Fix:** Used explicit `127.0.0.1` in all `HEALTHCHECK` instructions and the Compose `test` command.

### 3. Nginx starting before Flask is ready

Without startup ordering, Nginx can start before Gunicorn finishes booting, causing early requests to fail with `502 Bad Gateway`.

**Fix:** Used `depends_on: flask-app: condition: service_healthy` in the Compose file. Nginx only starts after Flask's health check passes.

### 4. Flask dev server is not suitable for production

Flask's built-in server is single-threaded and not designed for concurrent load.

**Fix:** Replaced with Gunicorn (`gunicorn --workers 2`) as the WSGI entry point, started directly in the container `CMD`.

---

## Security Notes

- Flask container exposes **no host port** — only reachable via Nginx on the internal Docker network
- Nginx suppresses its version (`server_tokens off`) to limit information leakage
- HTTP security headers mitigate XSS, clickjacking, and MIME-type sniffing
- Rate limiting (20 req/s, burst 40) prevents simple request floods
- Flask runs as a non-root user inside the container
- Multi-stage build ensures no pip, build tools, or cache are present in the final image
