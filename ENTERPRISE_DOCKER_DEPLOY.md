# CBE CBS Modernization QA — Enterprise Docker Deployment Guide

This guide deploys the complete custom **CBS Modernization Test Case & Inventory Platform** (including **Project Name** workflows, **Strict 5-Role CBE RBAC**, **Director Executive PDF Reporting**, and **PostgreSQL 16**) on an enterprise Linux or Windows Docker host.

> **Important:** Do **not** use the legacy upstream `docker-compose.yml` image (`pub.kiwitcms.eu/...`), because that image does not contain your CBE customizations. Always use `docker-compose.enterprise.yml` + `Dockerfile.enterprise`.

---

## 1. Prerequisites on the Enterprise Server
- Docker Engine `24+` and Docker Compose v2 (`docker compose version`)
- Ports `80` (and `443` when TLS is enabled) open in the enterprise firewall
- At least `2 vCPU`, `4 GB RAM`, `20 GB` disk (or internal SAN storage for Docker volumes)

---

## 2. Quick Start Deployment

1. **Clone the repository onto the enterprise server:**
   ```bash
   git clone https://github.com/dave1bey/CBS-testcase.git /opt/cbs-qa
   cd /opt/cbs-qa
   mkdir -p deploy/ssl
   ```

2. **Configure Enterprise Secrets & Domain:**
   ```bash
   cp .env.enterprise.example .env.enterprise
   
   nano .env.enterprise
   ```
   Update:
   - `POSTGRES_PASSWORD` & `SECRET_KEY` (strong random values)
   - `ADMIN_PASSWORD` & `DIRECTOR_PASSWORD`
   - `CSRF_TRUSTED_ORIGINS` (add your exact server IP or DNS hostname, e.g. `http://10.10.20.50,https://qa.cbe.com.et`)

3. **Build & Start All Containers (`db`, `web`, `proxy`):**
   ```bash
   docker compose -f docker-compose.enterprise.yml --env-file .env.enterprise up -d --build
   ```
   On first boot, `docker_enterprise_entrypoint.sh` automatically:
   - Waits for PostgreSQL to become healthy
   - Applies all database migrations (including RBAC & Inventory schemas)
   - Syncs the **5 Strict CBE Roles** (`Administrator`, `QA Lead`, `Approver`, `Tester`, `Director`)
   - Creates your initial `admin` (`Administrator`) and `director` (`Director`) accounts
   - Starts Gunicorn behind Nginx

4. **Verify Health & Logs:**
   ```bash
   docker compose -f docker-compose.enterprise.yml ps
   docker compose -f docker-compose.enterprise.yml logs -f web
   ```
   Open `http://<SERVER-IP>/` and sign in with `ADMIN_USERNAME` / `ADMIN_PASSWORD`, then open **Administration -> Role & Tab Governance** (`/inventory/admin-tabs/`) to onboard users and assign Roles & CBE Departments.

---

## 3. Enabling Enterprise HTTPS (Internal CBE SSL Certificate)

1. Place your bank SSL certificate and private key on the server:
   - `deploy/ssl/cbe.crt`
   - `deploy/ssl/cbe.key`
2. Activate the HTTPS Nginx config:
   ```bash
   cp deploy/nginx-enterprise-https.conf.template deploy/nginx-enterprise.conf
   ```
3. Set `SECURE_SSL_REDIRECT=True` and `COOKIE_SECURE=True` in `.env.enterprise` (and include `https://your-domain` in `CSRF_TRUSTED_ORIGINS`), then reload:
   ```bash
   docker compose -f docker-compose.enterprise.yml --env-file .env.enterprise up -d --force-recreate proxy web
   ```

---

## 4. Operations: Updates & Backups

- **Update to latest GitHub code without losing data:**
  ```bash
  git pull origin main
  docker compose -f docker-compose.enterprise.yml --env-file .env.enterprise up -d --build
  ```
- **Daily PostgreSQL Database Backup:**
  ```bash
  docker exec cbe_cbs_qa_db pg_dump -U cbs_qa_user cbs_modernization_qa > backup_$(date +%F).sql
  ```
- **Offline / Air-Gapped Transfer:** Build the image once on a connected machine (`docker build -f Dockerfile.enterprise -t cbe-cbs-modernization-qa:enterprise .`), export via `docker save -o cbe-qa-image.tar cbe-cbs-modernization-qa:enterprise`, and `docker load -i cbe-qa-image.tar` on the restricted bank server.
