import json
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

import server
from uteens_analytics import report


class UteensReport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = patch.multiple(server, DB_PATH=Path(tmp.name)/"test.db", BOT_TOKEN="", DEMO_MODE=True,
                                  ADMIN_KEY="test-panel", BASE_PATH="")
        settings.start()
        self.addCleanup(settings.stop)
        server.init_db()

    def test_history(self):
        with server.connect() as db:
            def participant(i, source):
                return server.create_or_touch_user(db, {"id":i, "first_name":"Лена", "username":"demo"+str(i)},
                                                   "s-"+source)[0]["id"]

            def event(uid, key, stamp="2026-12-21T21:15:00+00:00"):
                db.execute("INSERT INTO events(user_id,event,created_at,day) VALUES(?,?,?,1)",(uid,key,stamp))

            a,b,c,d,e,f = [participant(i, s) for i,s in enumerate(["mfs","uteens","bhsad","uu","","music"], 1)]
            db.execute("INSERT INTO funnel_people(uid,track,stage,changed,phone) VALUES(?,'adult','ready',0,'private')",(a,))
            event(a, "calendar_view")
            event(a, "teen_calendar_view")
            event(a, "teen_switch_from_main")
            event(a, "teen_calendar_view")
            event(a, "teen_gift_open")
            event(a, "teen_gift_open")
            db.execute("INSERT INTO teen_claims VALUES(?,1,'2026-12-21T21:30:00+00:00')",(a,))
            event(b, "calendar_view")  # marked Uteens link but no visit
            event(c, "teen_calendar_view","2026-12-21T20:59:59+00:00")
            event(c, "teen_calendar_view")
            event(c, "calendar_view")   # only afterwards
            event(d, "teen_calendar_view")
            event(e, "teen_calendar_view")
            event(f, "calendar_view")
            event(f, "teen_calendar_view","2026-12-21T20:59:59+00:00")
            event(f, "gift_open")
            def run(**params):
                return report(db, params, date(2026,12,22))

            data = run()
            self.assertEqual(data['totals'],dict(visitors=5, other_schools=3, prior=2, switched=1, opened=1, claimed=1, returned=1))
            self.assertNotIn("private",json.dumps(data))
            self.assertEqual(run(source="uteens")["matches"],0)
            self.assertEqual(run(source=":schools",period="1")["matches"],2)
            self.assertEqual(run(route="prior",source=":schools")["matches"],2)
            self.assertEqual(run(period="1")["totals"]["returned"],0)
            self.assertEqual(run(track="adult",route="switch")["people"][0]["telegram_id"],"1")
            self.assertEqual(run(source="")["matches"],1)
            self.assertEqual(run(search="@DEMO3")["matches"],1)
            self.assertEqual(run(search="лЕНА")["matches"],5)
            self.assertEqual(run()["windows"][0]["opened"],1)
            self.assertEqual(run()["windows"][0]["claimed"],1)
            with self.assertRaises(ValueError):
                run(period="invalid")
            for i in range(40,72):
                event(participant(i,"mfs"), "teen_calendar_view")
            data = run(page=2,source="mfs")
            self.assertEqual((data['pages'],len(data['people']),data['matches']), (2,3,33))

    def test_auth_and_switch(self):
        http=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        base="http://127.0.0.1:%s/api/"%http.server_port
        def fetch(path, body=None, admin=False):
            req=Request(base+path,data=body,headers={"X-Admin-Key":"test-panel"} if admin else {})
            with urlopen(req,timeout=5) as response:
                return json.load(response)
        with self.assertRaises(HTTPError) as denied:
            fetch("admin/uteens-analytics", b'{}')
        self.assertEqual(denied.exception.code,401)
        fetch("me")
        fetch("me?branch=uteens&via=main")
        fetch("me?branch=uteens")
        data=fetch("admin/uteens-analytics",b'{}',True)
        self.assertEqual((data["matches"],data["totals"]["switched"],data["totals"]["prior"]),(1,1,1))
        self.assertEqual(fetch("admin/analytics?period=all",admin=True)["calendars"],1)
