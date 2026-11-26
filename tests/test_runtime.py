import http.client
import json
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from goalmachine.agent import layers, LAYER_CAPS, Model, parse_local
from goalmachine.reminders import tick
from goalmachine.server import handler_for, Runtime
from goalmachine.store import (
    change_goal,
    database,
    initialize,
    install_owner,
    save_goal,
    InputError,
)


class Workspace(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.sqlite3"
        initialize(self.path)
        self.now = int(datetime(2030, 2, 1, 10).timestamp())

    def goal(self, title, due=None, recurrence="once"):
        with database(self.path) as con:
            return save_goal(
                con, dict(title=title, due=due, recurrence=recurrence), self.now
            )

    def query(self, sql):
        with database(self.path) as con:
            return [tuple(row) for row in con.execute(sql)]


class CaptureTests(Workspace):
    def test_relative_and_iso_preview_without_commit(self):
        expected = int(datetime(2030, 2, 2, 16).timestamp())
        for text in (
            "Send outline tomorrow at 16:00",
            "明天16:00 提交草稿",
            "Send draft 2030-02-02T16:00",
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_local(text, self.now)["due"], expected)
        self.assertEqual(self.query("SELECT COUNT(*) FROM goals"), [(0,)])

    def test_invalid_ambiguous_and_missing_dates(self):
        for text in (
            "draft 2026-02-30",
            "tomorrow at 25:00 send it",
            "draft today or tomorrow",
            "snack tomorrow at 4 pm",
            "Send by Friday",
            "Plan tomorrow at 16:00Z",
        ):
            with self.subTest(text=text):
                draft = parse_local(text, self.now)
                self.assertIsNone(draft["due"])
                self.assertEqual(draft["title"], text)

    def test_budget_on_long_utf8(self):
        with database(self.path) as con:
            con.execute("UPDATE notes SET body=?", ("🚦白板" * 1800,))
            for _ in range(30):
                con.execute(
                    "INSERT INTO messages(role,body) VALUES('user',?)",
                    ("写作🌊" * 200,),
                )
                save_goal(con, {"title": "任务🚲" * 70}, self.now)
            context = layers(con, self.now)
        self.assertEqual(len(context), 6)
        self.assertEqual([r["limit"] for r in context], list(LAYER_CAPS))
        self.assertTrue(all(len(r["body"].encode()) <= r["limit"] for r in context))
        self.assertTrue(all(context[i]["trimmed"] for i in (2, 3, 4)))
        self.assertTrue(all("�" not in r["body"] for r in context))

    def test_resubmitted_draft_and_stale_recurring_action(self):
        draft = {
            "title": "Review",
            "due": self.now,
            "recurrence": "daily",
            "draft_id": str(uuid.uuid4()),
        }
        with database(self.path) as con:
            ident = save_goal(con, draft, self.now)
        with database(self.path) as con:
            self.assertEqual(save_goal(con, draft, self.now), ident)
            previous = dict(con.execute("SELECT * FROM goals").fetchone())
        with database(self.path) as con:
            change_goal(con, ident, "done", self.now, previous)
        with self.assertRaises(InputError), database(self.path) as con:
            change_goal(con, ident, "done", self.now, previous)
        self.assertEqual(self.query("SELECT COUNT(*) FROM events"), [(2,)])

    def test_recurring_completion_after_downtime(self):
        first = self.now - 10 * 86400
        ident = self.goal("Read", first, "daily")
        with database(self.path) as con:
            change_goal(con, ident, "done", self.now)
        self.assertEqual(
            self.query("SELECT status,due FROM goals"),
            [
                (
                    "active",
                    int(
                        (
                            datetime.fromtimestamp(self.now) + timedelta(days=1)
                        ).timestamp()
                    ),
                )
            ],
        )


class ScheduleTests(Workspace):
    def test_same_minute_merge_across_stages_and_restarts(self):
        near = self.goal("Draft", self.now)
        self.goal("Review", self.now + 600)
        self.goal("Next minute", self.now + 660)
        tick(self.path, None, self.now)
        tick(self.path, None, self.now)
        self.assertEqual(
            self.query("SELECT body FROM inbox"),
            [("Due · Draft\nIn 10 minutes · Review",)],
        )
        tick(self.path, None, self.now + 60)
        self.assertEqual(self.query("SELECT COUNT(*) FROM inbox"), [(2,)])
        with database(self.path) as con:
            change_goal(con, near, "done", self.now)
        tick(self.path, None, self.now + 900)
        self.assertFalse(
            any(
                "Overdue · Draft" in body
                for (body,) in self.query("SELECT body FROM inbox")
            )
        )

    def test_overdue_catchup_and_reschedule(self):
        ident = self.goal("Outline", self.now - 7200)
        tick(self.path, None, self.now)
        self.assertEqual(self.query("SELECT body FROM inbox"), [("Overdue · Outline",)])
        with database(self.path) as con:
            save_goal(
                con, dict(id=ident, title="Outline", due=self.now + 600), self.now
            )
        tick(self.path, None, self.now)
        self.assertEqual(
            self.query("SELECT body FROM inbox ORDER BY id DESC LIMIT 1"),
            [("In 10 minutes · Outline",)],
        )

    def test_pause_resume(self):
        self.goal("Outline", self.now)
        runtime = Runtime(self.path, Model())
        runtime.mutate("/api/pause", {"paused": True})
        tick(self.path, None, self.now)
        self.assertFalse(self.query("SELECT * FROM inbox"))
        runtime.mutate("/api/pause", {"paused": False})
        tick(self.path, None, self.now)
        self.assertEqual(self.query("SELECT body FROM inbox"), [("Due · Outline",)])

    def test_adapter_retry_uses_stable_id(self):
        class Adapter:
            def __init__(self):
                self.calls = []

            def deliver(self, delivery_id, text):
                self.calls.append((delivery_id, text))
                if len(self.calls) == 1:
                    raise OSError()

        sink = Adapter()
        self.goal("Outline", self.now)
        for offset in (0, 1, 15, 16):
            tick(self.path, sink, self.now + offset)
        self.assertEqual(sink.calls, [("1", "Due · Outline"), ("1", "Due · Outline")])
        self.assertEqual(self.query("SELECT delivered,attempts FROM inbox"), [(1, 1)])


class HttpTests(Workspace):
    def serve(self, handler):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def start(self, model):
        with database(self.path) as con:
            install_owner(con, "unit-test passphrase")
        self.port = self.serve(handler_for(Runtime(self.path, model)))
        self.cookie = ""

    def request(self, path, body=None, headers=None):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            hdr = {"Content-Type": "application/json", "Cookie": self.cookie}
            hdr.update(headers or {})
            con.request(
                "GET" if body is None else "POST",
                path,
                None if body is None else json.dumps(body),
                hdr,
            )
            response = con.getresponse()
            cookie = response.getheader("Set-Cookie")
            if cookie:
                self.cookie = cookie.partition(";")[0]
            raw = response.read()
            return response.status, json.loads(raw) if path.startswith("/api/") else raw
        finally:
            con.close()

    def test_auth_lifecycle_and_workflow(self):
        self.start(Model())
        self.assertIn(b"Goal desk", self.request("/")[1])
        self.assertEqual(self.request("/api/state")[0], 401)
        self.assertEqual(self.request("/api/login", {"passphrase": "wrong"})[0], 401)
        self.assertEqual(
            self.request("/api/login", {"passphrase": "unit-test passphrase"})[0], 200
        )
        status, draft = self.request("/api/preview", {"text": "Demo tomorrow at 11:00"})
        self.assertEqual(status, 200)
        self.assertFalse(self.request("/api/state")[1]["goals"])
        status, saved = self.request("/api/goal", draft)
        self.assertEqual(status, 200)
        ident = saved["id"]
        for action in ("snooze", "pause", "resume", "done"):
            self.assertEqual(
                self.request("/api/action", {"id": ident, "action": action})[0], 200
            )
        self.assertEqual(
            self.request("/api/board", {"body": "Need paper", "previous": ""})[0], 200
        )
        self.assertEqual(
            self.request("/api/board", {"body": "Stale text", "previous": ""})[0], 400
        )
        state = self.request("/api/state")[1]
        self.assertEqual(state["board"], "Need paper")
        self.assertEqual(state["goals"][0]["status"], "done")
        self.assertTrue(any("Completed · Demo" in e["body"] for e in state["events"]))
        original = self.cookie
        self.request("/api/logout", {})
        self.cookie = original
        self.assertEqual(self.request("/api/state")[0], 401)

    def test_origin_and_content_type(self):
        self.start(Model())
        self.assertEqual(
            self.request("/api/login", {}, {"Origin": "https://example.invalid"})[0],
            403,
        )
        self.assertEqual(
            self.request("/api/login", {}, {"Host": "example.invalid"})[0], 403
        )
        self.assertEqual(
            self.request("/api/login", {}, {"Content-Type": "text/plain"})[0], 415
        )

    def test_model_gateway_roundtrip_and_invalid_draft(self):
        captured = []
        outcomes = [
            '{"title":"Outline","due":"2030-02-02T16:00"}',
            "Keep the first hour free.",
            "non-JSON",
        ]

        class FakeModel(BaseHTTPRequestHandler):
            def do_POST(self):
                captured.append(
                    (
                        self.path,
                        self.headers.get("Authorization"),
                        json.loads(
                            self.rfile.read(int(self.headers["Content-Length"]))
                        ),
                    )
                )
                body = json.dumps(
                    {
                        "choices": [{"message": {"content": outcomes.pop(0)}}],
                        "usage": {"total_tokens": 17},
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        port = self.serve(FakeModel)
        model = Model(f"http://127.0.0.1:{port}/v1", "fixture-model", "fixture-value")
        self.start(model)
        self.request("/api/login", {"passphrase": "unit-test passphrase"})
        status, draft = self.request(
            "/api/preview", {"text": "Write an outline", "mode": "model"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(draft["title"], "Outline")
        self.assertFalse(self.request("/api/state")[1]["goals"])
        self.request("/api/goal", draft)
        status, answer = self.request("/api/chat", {"text": "How do I start?"})
        self.assertEqual(status, 200)
        self.assertEqual(answer["reply"], "Keep the first hour free.")
        self.assertIn("Outline", captured[1][2]["messages"][1]["content"])
        self.assertEqual(
            self.request("/api/preview", {"text": "Bad draft", "mode": "model"})[0], 502
        )
        fresh = self.request("/api/state")[1]
        self.assertEqual(len(fresh["goals"]), 1)
        self.assertEqual(len(fresh["calls"]), 3)
        self.assertEqual(fresh["calls"][0]["outcome"], "invalid draft")
        self.assertEqual(len(fresh["messages"]), 2)
        self.assertEqual(
            captured[0][:2], ("/v1/chat/completions", "Bearer fixture-value")
        )
        log = self.request("/api/call/1")[1]
        self.assertNotIn("fixture-value", json.dumps(log))
        self.assertEqual(log["answer"], '{"title":"Outline","due":"2030-02-02T16:00"}')


if __name__ == "__main__":
    unittest.main()
