"""Same-origin web interface for a loopback-only, single-owner process."""

import json
import mimetypes
import secrets
import sqlite3
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from .agent import chat, layers, ModelError, model_preview, parse_local
from .store import (
    change_goal,
    database,
    event,
    field,
    InputError,
    save_goal,
    snapshot,
    verify_owner,
)

STATIC = Path(__file__).parent / "static"
ASSETS = {
    "/": "index.html",
    "/ui.js": "ui.js",
    "/style.css": "style.css",
    "/icon.svg": "icon.svg",
}


class Runtime:
    def __init__(self, path, model, adapter=None):
        self.path, self.model, self.adapter = path, model, adapter
        self.sessions = {}
        self.lock = threading.Lock()
        self.agent_lock = threading.Lock()

    def session(self, token=None, create=False):
        with self.lock:
            now = time.monotonic()
            self.sessions = {
                key: expires for key, expires in self.sessions.items() if expires > now
            }
            if create:
                key = secrets.token_urlsafe(32)
                self.sessions[key] = now + 43200
                return key
            return token in self.sessions

    def invalidate(self, token):
        with self.lock:
            self.sessions.pop(token, None)

    def state(self):
        with database(self.path) as con:
            result = snapshot(con)
            result["layers"] = layers(con, int(time.time()))
        result.update(
            model=self.model.name,
            adapter=self.adapter.__class__.__name__ if self.adapter else "Local inbox",
        )
        return result

    def mutate(self, route, data):
        now = int(time.time())
        if route == "/api/preview":
            if data.get("mode") == "model":
                return model_preview(self.path, self.model, data.get("text"), now)
            return parse_local(data.get("text"), now)
        if route == "/api/chat":
            if not self.agent_lock.acquire(blocking=False):
                raise InputError("A chat reply is already being generated.")
            try:
                return chat(self.path, self.model, data.get("text"), now)
            finally:
                self.agent_lock.release()
        with database(self.path) as con:
            if route == "/api/goal":
                return {"id": save_goal(con, data, now)}
            if route == "/api/action":
                change_goal(
                    con, data.get("id"), data.get("action"), now, data.get("previous")
                )
            elif route == "/api/board":
                board = field(data.get("body"), "Whiteboard", 6000, empty=True)
                if not con.execute(
                    "UPDATE notes SET body=? WHERE id=1 AND body=?",
                    (board, data.get("previous", "")),
                ).rowcount:
                    raise InputError(
                        "The whiteboard changed in another tab. Reload before saving."
                    )
                event(con, now, "Updated whiteboard")
            elif route == "/api/pause":
                if type(data.get("paused")) is not bool:
                    raise InputError("Choose a reminder setting.")
                con.execute(
                    "UPDATE preferences SET paused=? WHERE id=1", (int(data["paused"]),)
                )
                event(
                    con,
                    now,
                    "Paused reminders" if data["paused"] else "Resumed reminders",
                )
            else:
                raise KeyError(route)
        return {"ok": True}


def handler_for(runtime):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Workspace content and local auth never enter a terminal access log.

        def send_body(self, status, body, content_type, cookie=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
                "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            )
            if cookie is not None:
                self.send_header(
                    "Set-Cookie",
                    "gm_session="
                    + cookie
                    + "; Path=/; HttpOnly; SameSite=Strict; Max-Age="
                    + ("43200" if cookie else "0"),
                )
            self.end_headers()
            self.wfile.write(body)

        def reply(self, status, data, cookie=None):
            self.send_body(
                status,
                json.dumps(data).encode(),
                "application/json; charset=utf-8",
                cookie,
            )

        def valid_origin(self):
            port = self.server.server_port
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if port == 80:
                allowed.update(("127.0.0.1", "localhost"))
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if host not in allowed or (origin and origin != "http://" + host):
                self.reply(403, {"error": "Use the local workspace address."})
                return False
            return True

        def token(self):
            try:
                cookie = SimpleCookie(self.headers.get("Cookie", "")).get("gm_session")
                return cookie.value if cookie else None
            except CookieError:
                return None

        def authorized(self):
            if runtime.session(self.token()):
                return True
            self.reply(401, {"error": "Sign in to open this workspace."})
            return False

        def do_GET(self):
            if not self.valid_origin():
                return
            if self.path in ASSETS:
                filename = ASSETS[self.path]
                self.send_body(
                    200,
                    (STATIC / filename).read_bytes(),
                    mimetypes.guess_type(filename)[0] or "application/octet-stream",
                )
                return
            if not self.authorized():
                return
            if self.path == "/api/state":
                self.reply(200, runtime.state())
            elif self.path == "/api/inbox":
                with database(runtime.path) as con:
                    items = [
                        dict(row)
                        for row in con.execute(
                            "SELECT id,stamp,body FROM inbox ORDER BY id DESC LIMIT 100"
                        )
                    ]
                self.reply(200, {"items": items})
            elif (
                self.path.startswith("/api/call/")
                and self.path[10:].isascii()
                and self.path[10:].isdigit()
                and len(self.path[10:]) < 18
            ):
                with database(runtime.path) as con:
                    row = con.execute(
                        "SELECT prompt,answer FROM calls WHERE id=?",
                        (int(self.path[10:]),),
                    ).fetchone()
                self.reply(
                    200 if row else 404,
                    dict(row) if row else {"error": "Call missing."},
                )
            else:
                self.reply(404, {"error": "Unknown route."})

        def do_POST(self):
            if not self.valid_origin():
                return
            if self.path != "/api/login" and not self.authorized():
                return
            if self.headers.get_content_type() != "application/json":
                self.reply(415, {"error": "Use a JSON request."})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    raise InputError("Request is too large or empty.")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise InputError("Send a JSON object.")
                if self.path == "/api/login":
                    with database(runtime.path) as con:
                        valid = verify_owner(con, data.get("passphrase"))
                    if valid:
                        self.reply(200, {"ok": True}, runtime.session(create=True))
                    else:
                        self.reply(401, {"error": "Passphrase did not match."})
                elif self.path == "/api/logout":
                    runtime.invalidate(self.token())
                    self.reply(200, {"ok": True}, "")
                else:
                    self.reply(200, runtime.mutate(self.path, data))
            except InputError as exc:
                self.reply(400, {"error": str(exc)})
            except (ValueError, UnicodeError):
                self.reply(400, {"error": "Malformed request."})
            except KeyError:
                self.reply(404, {"error": "Unknown route."})
            except ModelError as exc:
                self.reply(502, {"error": str(exc)})
            except sqlite3.Error:
                self.reply(
                    503,
                    {
                        "error": "The local database is unavailable. Check disk space and retry."
                    },
                )

    return Handler
