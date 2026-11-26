import argparse
import getpass
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
from http.server import ThreadingHTTPServer

from .agent import Model
from .reminders import load_adapter, tick
from .server import handler_for, Runtime
from .store import database, initialize, install_owner


def main():
    parser = argparse.ArgumentParser(
        description="GoalMachine single-user local workspace"
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--data-dir", type=Path, default=Path.home() / ".local/share/goalmachine-open"
    )
    parser.add_argument(
        "--adapter",
        help="Trusted local Python notification adapter, e.g. mymodule:Adapter",
    )
    args = parser.parse_args()
    os.umask(0o077)
    args.data_dir.mkdir(parents=True, exist_ok=True)
    db = args.data_dir / "workspace.sqlite3"
    adapter = load_adapter(args.adapter)
    model = Model(
        os.getenv("GOALMACHINE_BASE_URL", ""),
        os.getenv("GOALMACHINE_MODEL", ""),
        os.getenv("GOALMACHINE_API_KEY", ""),
    )
    initialize(db)
    with database(db) as con:
        if not con.execute("SELECT id FROM owner WHERE id=1").fetchone():
            secret = os.environ.pop("GOALMACHINE_INIT_PASSWORD", None)
            if secret is None:
                secret = getpass.getpass("Choose a local passphrase (10+ characters): ")
                if secret != getpass.getpass("Confirm passphrase: "):
                    raise ValueError(
                        "The two passphrases differ. Run the command again."
                    )
            install_owner(con, secret)
    runtime = Runtime(db, model, adapter)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(runtime))
    stop = threading.Event()

    def worker():
        while not stop.is_set():
            try:
                tick(db, adapter, int(time.time()))
            except sqlite3.Error:
                print(
                    "Reminder tick could not access SQLite; retrying.", file=sys.stderr
                )
            stop.wait(5)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    print(f"GoalMachine Open · http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
        thread.join(timeout=3)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, ImportError) as exc:
        sys.exit(str(exc))
