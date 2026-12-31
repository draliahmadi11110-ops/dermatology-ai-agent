# Deployment Guide — راهنمای استقرار

This service is deployment-ready, not deployed. Choosing hosting and
publishing publicly are the owner's decisions. The service itself does
not terminate TLS and does not rate-limit; both belong in a reverse
proxy in front of it.

این سرویس آمادهٔ استقرار است، نه مستقرشده. انتخاب میزبانی و انتشار
عمومی تصمیم مالک است. خود سرویس TLS و محدودیت نرخ ندارد؛ هر دو باید
در reverse proxy جلوی آن باشند.

## 1. Local (no Docker) — اجرای محلی

```sh
git clone https://github.com/draliahmadi11110-ops/dermatology-ai-agent.git
cd dermatology-ai-agent
cp .env.example .env   # then edit .env and replace every placeholder
set -a; . ./.env; set +a
PYTHONPATH=src python3 -m dermatology_agent
```

Open `http://127.0.0.1:8000/` for the dashboard and enter the service
and approval keys from your `.env`. Generate each key with:

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

## 2. Docker Compose — داکر

```sh
cp .env.example .env   # replace every placeholder first
docker compose up -d --build
docker compose ps      # healthcheck should report healthy
curl http://127.0.0.1:8000/health
```

Compose publishes on `127.0.0.1:8000` only, runs read-only with all
capabilities dropped, `no-new-privileges`, PID/memory/CPU limits, and
named volumes for `/data` (SQLite) and `/workspace` (approved writes).

## 3. systemd — سرویس سیستمی

See `deploy/dermatology-agent.service`. Create a dedicated user, put
secrets in `/etc/dermatology-agent/agent.env` (mode `0600`), keep the
SQLite parent directory owner-only (`0700`), then
`systemctl enable --now dermatology-agent`.

## 4. Reverse proxy: TLS + rate limiting — پروکسی معکوس

Before any non-loopback exposure, terminate HTTPS and rate-limit at a
trusted proxy (Caddy, nginx, or your platform ingress). Example Caddy:

```caddyfile
agent.example.com {
    rate_limit {
        zone dashboard { key {remote_host} events 120 window 1m }
    }
    reverse_proxy 127.0.0.1:8000
}
```

Keep both bearer keys required, do not expose `/health` publicly if you
can avoid it, and review the model provider's data-handling terms
before sending task or health information.

## 5. Keys and secrets — کلیدها

- Service, approval, provider, memory-encryption keys and the GitHub
  token must all differ; the service refuses to start otherwise.
- Store them only in the environment/secret store — never in git, chat,
  or the dashboard URL. The dashboard keeps typed keys in tab memory
  only.
- Rotate a key by changing the environment value and restarting;
  rotating the memory-encryption key makes previously encrypted rows
  unreadable, so re-encrypt or start a fresh database deliberately.

## 6. Backup — پشتیبان‌گیری

Back up the SQLite file while the service is stopped, or with
`sqlite3 project-memory.sqlite3 ".backup backup.sqlite3"`. Back up the
workspace volume separately. Test restores; a backup that also holds
the encryption key is not a backup of secrets — store them apart.

## 7. Honest limits — محدودیت‌های صادقانه

No per-user authorization (keys are the boundary), heuristic medical
and privacy filters, no unsupervised clinical decision-making, and CI
still needs the owner's **Approve and run** in GitHub Actions before it
can pass or fail.
