"""Run with python3 -m unittest discover -s tests on a disposable database."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import gift_choices
import server


class LocalHandler(server.Handler):
    def user(self, db):
        return server.create_or_touch_user(db, {"id": self.headers["Test-User"]}, "")[0]

    def log_message(self, *args):
        pass


class DaySeven(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        settings = patch.multiple(server, DB_PATH=Path(temp.name) / "test.db", BASE_PATH="", BOT_TOKEN="")
        settings.start()
        self.addCleanup(settings.stop)
        with patch.object(gift_choices, 'install'):
            server.init_db()
        with server.connect() as db:
            uid = server.create_or_touch_user(db, {"id": "10"}, "")[0]["id"]
            db.execute("UPDATE gifts SET gift_dm='on',reward='Old',action_url='https://example.org/old' WHERE day=7")
            db.execute("INSERT INTO claims VALUES(?,7,?)", (uid, server.iso_now()))
            db.execute("UPDATE teen_gifts SET task_mode='direct', active=1, reward='Teen gift' WHERE day=7")
        server.init_db()
        self.day(7)
        http = server.ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        self.base = "http://127.0.0.1:%s/api/" % http.server_port
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)

    def day(self, n):
        start = server.now_msk().date() - timedelta(days=n-1)
        with server.connect() as db:
            db.execute("UPDATE settings SET value=? WHERE key='campaign_start'", (start.isoformat(),))

    def request(self, path, data=None, user=1):
        req = Request(self.base + path, data=None if data is None else json.dumps(data).encode(),
                      headers={"Test-User": str(user), "Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            return error.code, json.load(error)

    def gift(self, user=1, suffix=""):
        return next(item for item in self.request("me"+suffix, user=user)[1]["gifts"] if item["day"] == 7)

    def claim(self, choice, user=1):
        return self.request("tasks/submit", {"day": 7, "choice": choice}, user)[0]

    def test_eligibility(self):
        self.day(6)
        self.assertNotIn('choices', self.gift())
        self.assertEqual(self.claim("lecture"), 403)
        self.day(7)
        self.assertEqual(self.request("event", {"event":"gift_open", "day":7})[0], 200)
        # Move both campaign start and recorded opening back a day.
        self.day(8)
        with server.connect() as db:
            db.execute("UPDATE events SET created_at=? WHERE event='gift_open'",
                       ((server.now_msk()-timedelta(days=1)).isoformat(),))
        self.assertEqual(self.claim("lecture"), 200)
        self.assertEqual(self.claim("guide", 2), 403)

    def test_choices(self):
        gift = self.gift()
        self.assertEqual(gift["task_mode"], "direct")
        self.assertEqual(len(gift["choices"]), 2)
        self.assertNotIn("disk.", json.dumps(gift))
        for bad in (None, [], "wrong", "legacy"):
            self.assertEqual(self.claim(bad), 400)
        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(self.claim, ["lecture", "guide"]))
        self.assertEqual(sorted(codes), [200, 409])
        picked = self.gift()["selected"]
        other = "guide" if picked == "lecture" else "lecture"
        self.assertEqual(self.claim(picked), 200)
        server.init_db()
        self.assertEqual(self.gift()["action_url"], gift_choices.OPTIONS[picked]["action_url"])
        self.assertNotIn(gift_choices.OPTIONS[other]["action_url"], json.dumps(self.gift()))
        with server.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE event='gift_claim'").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE event='task_complete'").fetchone()[0], 0)
            messages = db.execute("SELECT body FROM funnel_notices WHERE kind LIKE 'gift:%'").fetchall()
            self.assertEqual(len(messages), 1)
            self.assertIn(gift_choices.OPTIONS[picked]["action_url"], messages[0][0])
            self.assertNotIn('example.org', messages[0][0])

    def test_lecture_url_upgrade(self):
        old = "https://disk.yandex.ru/i/TibAubs8H-kTQw"
        new = "https://youtu.be/J1l4Fk-x7x8"
        with patch.dict(gift_choices.OPTIONS["lecture"], action_url=old):
            self.assertEqual(self.claim("lecture", 1), 200)
            self.assertEqual(self.claim("lecture", 2), 200)
        self.assertEqual(self.claim("guide", 3), 200)
        with server.connect() as db:
            db.execute("""UPDATE funnel_notices SET status='sent' WHERE kind='gift:7'
                          AND uid=(SELECT id FROM users WHERE telegram_id='2')""")
        server.init_db()
        server.init_db()
        self.assertEqual(self.claim("lecture", 4), 200)
        for user in (1, 2, 4):
            self.assertEqual(self.gift(user)["action_url"], new)
        self.assertEqual(self.gift(3)["action_url"], "https://disk.360.yandex.ru/d/r-EmIiw_0lT2zQ")
        with server.connect() as db:
            messages = dict(db.execute("""SELECT u.telegram_id,n.body FROM funnel_notices n
                                         JOIN users u ON u.id=n.uid WHERE n.kind='gift:7'"""))
        self.assertIn(new, messages["1"])
        self.assertIn(old, messages["2"])
        self.assertIn(new, messages["4"])

    def test_preserve_previous_gift_and_other_branch(self):
        self.assertEqual(self.gift(10)["action_url"], "https://example.org/old")
        self.assertEqual(self.claim("guide", 10), 409)
        teen = "?branch=uteens"
        self.assertNotIn("choices", self.gift(1, teen))
        self.assertEqual(self.request("tasks/submit"+teen, {"day":7})[0], 200)
        self.assertEqual(self.gift(1, teen)["reward"], "Teen gift")
        self.assertEqual(self.claim("guide"), 200)
        self.assertEqual(self.gift()["selected"], "guide")
