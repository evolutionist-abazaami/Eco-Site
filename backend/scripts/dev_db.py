"""Portable local PostgreSQL + PostGIS for Windows development (no admin rights).

    python scripts/dev_db.py start | stop | status

Files live in <repo>/.local. On other systems use docker-compose.yml instead.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[2] / ".local"
PG, DATA, DL = LOCAL / "pgsql", LOCAL / "pgdata", LOCAL / "dl"
PORT = "54329"
SOURCES = {
    "pg.zip": "https://get.enterprisedb.com/postgresql/postgresql-16.14-1-windows-x64-binaries.zip",
    "gis.zip": "https://download.osgeo.org/postgis/windows/pg16/postgis-bundle-pg16-3.7.0x64.zip",
}
# Development-only credentials; the server listens on localhost only.
ROLES = """
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='ecosite_app') THEN
    CREATE ROLE ecosite_app LOGIN PASSWORD 'ecosite_app' NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;
"""


def pg(tool: str, *args: str, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([str(PG / "bin" / f"{tool}.exe"), *args], check=kw.pop("check", True), **kw)


def install() -> None:
    if (PG / "share/extension/postgis.control").exists():
        return
    DL.mkdir(parents=True, exist_ok=True)
    for name, url in SOURCES.items():
        if not (DL / name).exists():
            print("Downloading", url)
            urllib.request.urlretrieve(url, DL / f"{name}.part")
            (DL / f"{name}.part").rename(DL / name)
    with zipfile.ZipFile(DL / "pg.zip") as z:
        z.extractall(LOCAL, [n for n in z.namelist() if n.startswith(("pgsql/bin/", "pgsql/lib/", "pgsql/share/"))])
    with zipfile.ZipFile(DL / "gis.zip") as z:
        z.extractall(LOCAL / "gis")
    bundle = next((LOCAL / "gis").iterdir())
    for part in ("bin", "lib", "share"):
        shutil.copytree(bundle / part, PG / part, dirs_exist_ok=True)


def start() -> None:
    install()
    if not (DATA / "PG_VERSION").exists():
        pg("initdb", "-D", str(DATA), "-U", "postgres", "-A", "trust", "-E", "UTF8", "--locale=C")
    if pg("pg_ctl", "-D", str(DATA), "status", check=False, capture_output=True).returncode:
        pg("pg_ctl", "-D", str(DATA), "-w", "-l", str(LOCAL / "pg.log"),
           "-o", f"-p {PORT} -c listen_addresses=127.0.0.1", "start", stdout=subprocess.DEVNULL)
    base = ("-h", "127.0.0.1", "-p", PORT, "-U", "postgres", "-q", "-v", "ON_ERROR_STOP=1")
    pg("psql", *base, "-d", "postgres", "-c", ROLES)
    exists = pg("psql", *base, "-d", "postgres", "-tAc", "SELECT 1 FROM pg_database WHERE datname='ecosite'",
                capture_output=True, text=True).stdout.strip()
    if not exists:
        pg("createdb", "-h", "127.0.0.1", "-p", PORT, "-U", "postgres", "ecosite")
    print(f"PostgreSQL is running on 127.0.0.1:{PORT}")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "start"
    if command == "start":
        start()
    elif command == "stop":
        pg("pg_ctl", "-D", str(DATA), "-m", "fast", "stop")
    elif command == "status":
        sys.exit(pg("pg_ctl", "-D", str(DATA), "status", check=False).returncode)
    else:
        sys.exit(__doc__)
