# AutoLead AI — Production Deployment & Hardening Guide

## 1. Architecture Overview

The production Docker Compose stack (`docker-compose.prod.yml`) runs 9 long-lived services plus a one-shot database migration job (`migrate`):

| Service | Image / Build | Port | Purpose |
| :--- | :--- | :--- | :--- |
| `postgres` | `postgres:16-alpine` | internal (`5432`) | Primary PostgreSQL database with persistent `postgres_data` volume |
| `redis` | `redis:7-alpine` (AOF enabled) | internal (`6379`) | Cache, Celery broker & result backend with `redis_data` volume |
| `migrate` | `backend/Dockerfile.prod` | — | One-shot `python manage.py migrate --noinput` before app startup |
| `backend` | `backend/Dockerfile.prod` (Gunicorn + WhiteNoise) | `8000` | Django REST API (`config.settings.production`) |
| `celery_worker` | `backend/Dockerfile.prod` | — | Asynchronous workflow & AI task worker |
| `celery_beat` | `backend/Dockerfile.prod` | — | Periodic scheduler (`django-celery-beat`) |
| `frontend` | `frontend/Dockerfile.prod` (Vite + Nginx) | `80` | Serves React SPA and proxies `/api/` to `backend:8000` |
| `otel-collector` | `otel/opentelemetry-collector-contrib:0.114.0` | `4317`, `4318` | OpenTelemetry trace/metric ingestion & Prometheus exporter (`8889`) |
| `prometheus` | `prom/prometheus:v2.55.1` | `9090` | Scrapes Django metrics & OTel Collector (`prometheus_data` volume) |
| `grafana` | `grafana/grafana:11.3.0` | `3000` | Pre-provisioned AgentOps & dealership dashboards (`grafana_data` volume) |

---

## 2. Local Production-Like Deployment (Docker Compose)

1. **Create your production environment file** from `.env.prod.example`:
   ```bash
   cp .env.prod.example .env.prod
   ```
   Generate a strong `SECRET_KEY` (minimum 32 bytes) and strong passwords for `POSTGRES_PASSWORD` and `GRAFANA_ADMIN_PASSWORD`:
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
   > **Note:** For local HTTP testing on `http://localhost`, keep `SECURE_SSL_REDIRECT=False`, `SESSION_COOKIE_SECURE=False`, `CSRF_COOKIE_SECURE=False`. Behind a TLS-terminating reverse proxy/load balancer in production, set all three to `True`.

2. **Build and start the stack**:
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
   ```

3. **Verify all services & health checks**:
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.prod ps
   curl -fsS http://localhost:8000/api/v1/health/
   curl -fsS http://localhost:8000/api/v1/health/ready/
   curl -fsS http://localhost/nginx-health
   ```

4. **Optionally seed demo data** (non-destructive, idempotent — only for staging/demo environments):
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.prod exec backend python manage.py seed_demo_data
   ```

---

## 3. Safe Database Migration Procedure

Never run `flush`, `reset_db`, or `down -v` against a production database.

1. **Take a pre-migration backup** (see Section 4).
2. **Check pending migrations** without modifying the database:
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.prod run --rm migrate python manage.py showmigrations
   ```
3. **Apply migrations** (idempotent):
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.prod run --rm migrate python manage.py migrate --noinput
   ```
4. **Roll out updated application containers**:
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.prod up -d --no-deps backend celery_worker celery_beat
   ```

---

## 4. Backup and Restore Procedures

### Backup PostgreSQL (`pg_dump` custom format)
```bash
mkdir -p backups
docker-compose -f docker-compose.prod.yml --env-file .env.prod exec -T postgres \
  pg_dump -U "${POSTGRES_USER:-autolead}" -d "${POSTGRES_DB:-autolead_ai}" -Fc \
  > "backups/autolead_$(date +%Y%m%d_%H%M%S).dump"
```

### Restore PostgreSQL (`pg_restore`)
1. Stop application writers (`backend`, `celery_worker`, `celery_beat`) so no writes occur during restore:
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.prod stop backend celery_worker celery_beat
   ```
2. Restore into the target database:
   ```bash
   cat backups/autolead_YYYYMMDD_HHMMSS.dump | \
     docker-compose -f docker-compose.prod.yml --env-file .env.prod exec -T postgres \
     pg_restore -U "${POSTGRES_USER:-autolead}" -d "${POSTGRES_DB:-autolead_ai}" --clean --if-exists --no-owner
   ```
3. Restart application services:
   ```bash
   docker-compose -f docker-compose.prod.yml --env-file .env.prod up -d backend celery_worker celery_beat
   ```

---

## 5. Cloud Deployment Architecture (AWS / GCP Reference)

For managed cloud deployment:
- **Compute**: Deploy `backend` (Gunicorn), `celery_worker`, `celery_beat`, and `frontend` (Nginx) containers on **AWS ECS Fargate** or **Google Cloud Run + GKE**.
- **Database**: **Amazon RDS for PostgreSQL 16** or **Cloud SQL for PostgreSQL 16** with automated daily snapshots, Multi-AZ failover, TLS (`sslmode=require`), and least-privilege roles provisioned using `infra/postgres/init-roles.sql`.
- **Cache & Broker**: **Amazon ElastiCache (Redis)** or **Google Cloud Memorystore**.
- **TLS & Ingress**: Terminate HTTPS at **AWS ALB** / **Cloud Load Balancing** with ACM / managed TLS certificates, forwarding `X-Forwarded-Proto: https` to `backend` (`SECURE_PROXY_SSL_HEADER` is already configured in `config.settings.production`).
- **Secrets Management**: Store `SECRET_KEY`, `POSTGRES_PASSWORD`, `GEMINI_API_KEY`, and `OPENAI_API_KEY` in **AWS Secrets Manager** or **GCP Secret Manager** — never in Docker images or Git.
- **Observability**: Route `OTEL_EXPORTER_OTLP_ENDPOINT` to a managed OTel Collector / Grafana Cloud / Cloud Trace, and scrape `/api/v1/monitoring/metrics/` with Prometheus.

---

## 6. Security Hardening & Dependency Checks

- `DEBUG = False` enforced in `config/settings/production.py`.
- `SECRET_KEY` must be at least 32 bytes (`ImproperlyConfigured` raised on startup otherwise).
- `ALLOWED_HOSTS` must be explicitly configured without `*`.
- `CORS_ALLOW_ALL_ORIGINS = False` with explicit `CORS_ALLOWED_ORIGINS`.
- `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`, `SECURE_CONTENT_TYPE_NOSNIFF`, `X_FRAME_OPTIONS = "DENY"`.
- Non-root container execution (`appuser` in `backend/Dockerfile.prod`).
- Sensitive log redaction via `config.logging.TraceAndRedactionFilter`.
- Run dependency vulnerability checks before release:
  ```bash
  # Frontend
  docker-compose exec -T frontend npm audit --audit-level=high
  # Backend (when pip-audit is installed in CI)
  pip-audit -r backend/requirements.txt
  ```
