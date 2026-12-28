"""Railway deployment verification.

Checks the zero-config behaviours Railway relies on:

1. ``PORT`` is honoured when ``GATEWAY_PORT`` is not set.
2. ``RAILWAY_PUBLIC_DOMAIN`` becomes the public gateway URL.
3. Explicit env vars still win over Railway's injected values.
4. ``DATABASE_PATH`` parent directories are created on demand (volume mount).
5. Deployment config files exist and describe the right commands.
6. A real subprocess boots on an injected ``PORT`` and shuts down cleanly on
   ``SIGTERM`` (what Railway sends during a redeploy), leaving a consistent
   SQLite file with no WAL sidecars.

Run:  python scripts/deploy_test.py
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append(name)
    print(f"  {'✅' if cond else '❌'} {name} {'' if cond else detail}")


def fresh_settings(env: dict[str, str]):
    """Build a Settings instance from an explicit env dict (no .env file)."""
    saved = {k: os.environ.get(k) for k in env}
    for key, value in env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    try:
        from app.config import Settings

        return Settings(_env_file=None)
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def main() -> int:
    print("\n=== 1. Local defaults (no Railway variables) ===")
    local = fresh_settings(
        {
            "PORT": None,
            "RAILWAY_PUBLIC_DOMAIN": None,
            "RAILWAY_ENVIRONMENT": None,
            "GATEWAY_PORT": None,
            "GATEWAY_PUBLIC_URL": None,
            "GATEWAY_HOST": None,
            "DATABASE_PATH": None,
        }
    )
    check("default port is 8080", local.gateway_port == 8080, str(local.gateway_port))
    check("default host is 0.0.0.0", local.gateway_host == "0.0.0.0", local.gateway_host)
    check(
        "default public url is local",
        local.gateway_public_url == "http://0.0.0.0:8080",
        local.gateway_public_url,
    )
    check(
        "default database path is gateway.db",
        local.database_path == "gateway.db",
        local.database_path,
    )
    check("not detected as Railway", not local.running_on_railway)

    print("\n=== 2. Railway PORT injection ===")
    railway = fresh_settings(
        {
            "PORT": "9876",
            "RAILWAY_PUBLIC_DOMAIN": "my-gateway.up.railway.app",
            "RAILWAY_ENVIRONMENT": "production",
            "GATEWAY_PORT": None,
            "GATEWAY_PUBLIC_URL": None,
            "GATEWAY_HOST": None,
            "DATABASE_PATH": None,
        }
    )
    check("PORT becomes gateway_port", railway.gateway_port == 9876, str(railway.gateway_port))
    check("host stays 0.0.0.0", railway.gateway_host == "0.0.0.0", railway.gateway_host)
    check(
        "RAILWAY_PUBLIC_DOMAIN becomes https URL",
        railway.gateway_public_url == "https://my-gateway.up.railway.app",
        railway.gateway_public_url,
    )
    check("detected as Railway", railway.running_on_railway)

    print("\n=== 3. Explicit env still wins over Railway ===")
    explicit = fresh_settings(
        {
            "PORT": "9876",
            "RAILWAY_PUBLIC_DOMAIN": "my-gateway.up.railway.app",
            "GATEWAY_PORT": "3000",
            "GATEWAY_PUBLIC_URL": "https://custom.example.com",
            "GATEWAY_HOST": None,
            "DATABASE_PATH": None,
        }
    )
    check("GATEWAY_PORT beats PORT", explicit.gateway_port == 3000, str(explicit.gateway_port))
    check(
        "GATEWAY_PUBLIC_URL beats domain",
        explicit.gateway_public_url == "https://custom.example.com",
        explicit.gateway_public_url,
    )

    print("\n=== 4. Malformed Railway values are ignored ===")
    bad_port = fresh_settings(
        {
            "PORT": "not-a-number",
            "GATEWAY_PORT": None,
            "RAILWAY_PUBLIC_DOMAIN": None,
            "GATEWAY_PUBLIC_URL": None,
            "GATEWAY_HOST": None,
            "DATABASE_PATH": None,
        }
    )
    check("invalid PORT falls back to 8080", bad_port.gateway_port == 8080, str(bad_port.gateway_port))

    out_of_range = fresh_settings(
        {
            "PORT": "99999",
            "GATEWAY_PORT": None,
            "RAILWAY_PUBLIC_DOMAIN": None,
            "GATEWAY_PUBLIC_URL": None,
            "GATEWAY_HOST": None,
            "DATABASE_PATH": None,
        }
    )
    check(
        "out-of-range PORT falls back to 8080",
        out_of_range.gateway_port == 8080,
        str(out_of_range.gateway_port),
    )

    messy_domain = fresh_settings(
        {
            "PORT": "8080",
            "RAILWAY_PUBLIC_DOMAIN": "https://my-gw.up.railway.app/",
            "GATEWAY_PORT": None,
            "GATEWAY_PUBLIC_URL": None,
            "GATEWAY_HOST": None,
            "DATABASE_PATH": None,
        }
    )
    check(
        "domain with scheme/slash is normalized",
        messy_domain.gateway_public_url == "https://my-gw.up.railway.app",
        messy_domain.gateway_public_url,
    )

    print("\n=== 5. DATABASE_PATH directory creation (volume mount) ===")
    volume_dir = Path(tempfile.mkdtemp(prefix="aigw-vol-")) / "data" / "nested"
    volume_db = volume_dir / "gateway.db"
    volume = fresh_settings(
        {
            "DATABASE_PATH": str(volume_db),
            "PORT": None,
            "GATEWAY_PORT": None,
            "RAILWAY_PUBLIC_DOMAIN": None,
            "GATEWAY_PUBLIC_URL": None,
            "GATEWAY_HOST": None,
        }
    )
    check("directory does not exist yet", not volume_dir.exists())
    created = volume.ensure_database_directory()
    check("parent directory created", volume_dir.exists(), str(volume_dir))
    check("returns the database file path", created == volume_db, str(created))
    check(
        "database_url points at the volume",
        volume.database_url.endswith(str(volume_db)),
        volume.database_url,
    )

    print("\n=== 6. Deployment config files ===")
    railway_toml = (ROOT / "railway.toml").read_text(encoding="utf-8")
    check("railway.toml exists", True)
    check("railway.toml sets start command", 'startCommand = "python main.py"' in railway_toml)
    check("railway.toml sets healthcheck path", 'healthcheckPath = "/health"' in railway_toml)
    check("railway.toml sets healthcheck timeout", "healthcheckTimeout" in railway_toml)
    check("railway.toml sets restart policy", 'restartPolicyType = "ON_FAILURE"' in railway_toml)
    check("railway.toml binds 0.0.0.0", 'GATEWAY_HOST = "0.0.0.0"' in railway_toml)

    procfile = (ROOT / "Procfile").read_text(encoding="utf-8").strip()
    check("Procfile runs the app", procfile == "web: python main.py", procfile)

    runtime = (ROOT / "runtime.txt").read_text(encoding="utf-8").strip()
    check("runtime.txt pins Python 3.12", runtime.startswith("python-3.12"), runtime)

    nixpacks = (ROOT / "nixpacks.toml").read_text(encoding="utf-8")
    check("nixpacks.toml pins python312", "python312" in nixpacks)
    check("nixpacks.toml installs requirements", "requirements.txt" in nixpacks)
    check("nixpacks.toml starts main.py", 'cmd = "python main.py"' in nixpacks)

    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", "*.db", "*.db-wal", "*.db-shm", "__pycache__/", ".venv/"):
        check(f".gitignore ignores {pattern}", pattern in gitignore)

    print("\n=== 7. Real subprocess: PORT injection + SIGTERM shutdown ===")
    run_dir = Path(tempfile.mkdtemp(prefix="aigw-deploy-"))
    db_path = run_dir / "volume" / "gateway.db"
    port = 8991

    env = dict(os.environ)
    env.update(
        {
            "PORT": str(port),
            "DATABASE_PATH": str(db_path),
            "TELEGRAM_BOT_TOKEN": "",
            "RAILWAY_PUBLIC_DOMAIN": "deploy-test.up.railway.app",
            "RAILWAY_ENVIRONMENT": "production",
        }
    )
    # Remove explicit overrides so Railway's injected values are used.
    for key in ("GATEWAY_PORT", "GATEWAY_PUBLIC_URL", "GATEWAY_HOST"):
        env.pop(key, None)

    log_path = run_dir / "app.log"
    with open(log_path, "wb") as log_file:
        process = subprocess.Popen(
            [sys.executable, "main.py"],
            cwd=str(ROOT),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )

    started = False
    for _ in range(120):
        time.sleep(0.25)
        if process.poll() is not None:
            break
        try:
            import urllib.request

            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/health", timeout=1
            ) as response:
                if response.status == 200:
                    started = True
                    break
        except Exception:
            continue

    check("service boots on the injected PORT", started, f"port={port}")
    check("volume directory created by the app", db_path.parent.exists(), str(db_path.parent))

    if started:
        import urllib.request

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as response:
            body = response.read().decode()
        check("health endpoint returns ok", '"status":"ok"' in body, body[:80])

        # Railway sends SIGTERM on redeploy.
        process.send_signal(signal.SIGTERM)
        try:
            exit_code = process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            exit_code = -9
        check("process exits on SIGTERM", exit_code is not None and exit_code >= 0, f"code={exit_code}")

        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        check("shutdown logged", "Shutdown complete" in log_text, log_text[-200:])
        check("no traceback on shutdown", "Traceback" not in log_text, log_text[-300:])
        check("no CancelledError traceback", "CancelledError" not in log_text, log_text[-300:])

        check("database file created on the volume", db_path.exists(), str(db_path))
        check("WAL checkpointed (no -wal sidecar)", not Path(f"{db_path}-wal").exists())
        check("no -shm sidecar left", not Path(f"{db_path}-shm").exists())

        import sqlite3

        conn = sqlite3.connect(str(db_path))
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
            tables = [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            ]
            admins = conn.execute(
                "SELECT telegram_id FROM admin_users"
            ).fetchall()
        finally:
            conn.close()
        check("database integrity ok", integrity == "ok", integrity)
        check("journal mode is wal", journal == "wal", journal)
        check("all tables present", len(tables) >= 7, str(len(tables)))
        check("super-admin seeded", any(row[0] == 6508129575 for row in admins), str(admins))
    else:
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
        print("    --- app log ---")
        print("   ", log_text[-800:].replace("\n", "\n    "))

    print("\n" + "=" * 60)
    print(f"PASSED: {len(PASS)}   FAILED: {len(FAIL)}")
    for name in FAIL:
        print("  -", name)
    print("=" * 60)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
