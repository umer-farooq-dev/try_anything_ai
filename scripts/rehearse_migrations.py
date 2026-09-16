"""Rehearse rollback/reapply on a fresh temporary SQLite DB, never the user's DB."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

project = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="tryanything-migrations-") as folder:
    database = Path(folder) / "rehearsal.sqlite3"
    environment = {
        **os.environ,
        "ENVIRONMENT": "local",
        "DJANGO_SETTINGS_MODULE": "root.settings.local",
        "DATABASE_URL": f"sqlite:///{database.as_posix()}",
        "USE_S3": "False",
        "DEBUG": "False",
    }
    commands = [
        ["migrate", "--noinput"],
        ["migrate", "configuration", "0001", "--noinput"],
        ["migrate", "--noinput"],
        ["seed_configuration"],
        ["seed_roles"],
        ["check"],
    ]
    for command in commands:
        subprocess.run(  # noqa: S603  # nosec B603 - fixed commands, no shell
            [sys.executable, "manage.py", *command], cwd=project,
            env=environment, check=True, timeout=90,
        )
print("PASS: disposable SQLite rollback and reapply; not a production restore rehearsal.")
