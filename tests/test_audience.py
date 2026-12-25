import csv
import io
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import audience
import server


class AudienceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        settings = patch.multiple(server, DB_PATH=Path(tmp.name)/"test.db", BOT_TOKEN="",
                                  ADMIN_KEY="test-panel", BASE_PATH="/advent")
        settings.start()
        cls.addClassCleanup(settings.stop)
        server.init_db()
        with server.connect() as db:
            db.executemany("""INSERT INTO users(telegram_id,first_name,username,source,campaign,
                              started_on,first_seen,last_seen) VALUES(?,?,?,?,?,
                              '2026-12-16','2026-12-10T23:15:00+00:00','2026-12-22T01:00:00Z')""",
                           [(str(1000000000000000+i), 'Юлия; "Тест"\n& <' if i == 1 else 'Тест',
                             f'user{i}', 'Школа' if i <= 1001 else 'Другое', '=1+2' if i == 1 else 'Адвент')
                            for i in range(1,1004)])
            db.execute("""INSERT INTO funnel_people(uid,stage,changed,agreed,phone,policy)
                          VALUES(1,'ready',0,'2026-12-12T10:15:20+03:00','+70000000000','private')""")
        http = server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        cls.addClassCleanup(http.server_close)
        cls.addClassCleanup(http.shutdown)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        cls.base = f"http://127.0.0.1:{http.server_port}/advent/api/admin/"
        cls.token = json.loads(cls.request("login", {"password":"test-panel"}, auth=False)[1])["token"]

    @classmethod
    def request(cls, path, body=None, auth=True):
        headers = {"Authorization":"Bearer "+cls.token} if auth else {}
        data = None if body is None else json.dumps(body).encode()
        with urlopen(Request(cls.base+path, data, headers),timeout=5) as response:
            return response.headers, response.read()

    def test_search_and_display_limit(self):
        for body, count in [(None,1003), ({"search":"шКОЛА"},1001), ({"search":" @USER1 "},115),
                            ({"search":"юЛия"},1), ({"search":"+7000"},1), ({"search":"missing"},0)]:
            data = json.loads(self.request("users",body)[1])
            self.assertEqual(data["total"],count)
            self.assertEqual(len(data["users"]),min(1000,count))

    def test_csv_all_and_filtered(self):
        for term, count in [("",1003), ("школа",1001), ("ЮЛИЯ",1)]:
            headers, raw = self.request("users-export", {"format":"csv","search":term})
            self.assertIn("no-store",headers["Cache-Control"])
            self.assertIn('.csv"',headers["Content-Disposition"])
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig")),delimiter=";"))
            self.assertEqual(len(rows),count+1)
            self.assertEqual(rows[0],audience.HEADERS)
            self.assertEqual(rows[-1][:7],["1000000000000001",'Юлия; "Тест"\n& <',"user1","+70000000000",
                                           "2026-12-12 10:15:20","2026-12-11 02:15:00","2026-12-22 04:00:00"])
            self.assertEqual(rows[-1][8],"'=1+2")
            self.assertNotIn(b"private",raw)
        with server.connect() as db:
            detail = db.execute("SELECT detail FROM panel_audit WHERE action='users-export' ORDER BY id DESC").fetchone()[0]
            self.assertIn("CSV",detail)
            self.assertNotIn("ЮЛИЯ",detail)
        for text in ["  =1+1","\t+1+2","@foo","-1+2","\n＝1+1"]:
            self.assertTrue(audience.csv_value(text).startswith("'"))

    def test_excel_preserves_ids_and_uses_typed_dates(self):
        headers, raw = self.request("users-export", {"format":"xlsx","search":"Школа"})
        self.assertEqual(headers["Content-Type"],audience.MIME_TYPES["xlsx"])
        self.assertIn('.xlsx"',headers["Content-Disposition"])
        with ZipFile(io.BytesIO(raw)) as archive:
            self.assertIsNone(archive.testzip())
            for path in archive.namelist():
                ET.fromstring(archive.read(path))
            sheet = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        ns = {"":audience.MAIN}
        self.assertEqual(len(sheet.findall("sheetData/row",ns)),1002)
        self.assertEqual(sheet.find("autoFilter",ns).get("ref"),"A1:M1002")
        self.assertIsNone(sheet.find(".//f",ns))
        for col, value in [("A","1000000000000001"),("D","+70000000000"),("I","=1+2")]:
            cell = sheet.find(f".//c[@r='{col}1002']",ns)
            self.assertEqual(cell.get("t"),"inlineStr")
            self.assertEqual(cell.findtext("is/t",namespaces=ns),value)
        date = sheet.find(".//c[@r='F1002']",ns)
        self.assertEqual(date.get("s"),"2")
        self.assertAlmostEqual(float(date.findtext("v",namespaces=ns))%1,2.25/24)

    def test_access_and_validation(self):
        for path,body,auth,status in [
            ("users",None,False,401), ("users",{"search":"name"},False,401),
            ("users-export",{"format":"xlsx"},False,401), ("users-export",{"format":"csv"},False,401),
            ("users-export",{"format":"pdf"},True,400), ("users-export",{"format":"csv","search":"missing"},True,400),
            ("users-export",{"format":"xlsx","search":[]},True,400), ("users",{"search":"a"*101},True,400),
        ]:
            with self.assertRaises(HTTPError) as error:
                self.request(path,body,auth)
            self.assertEqual(error.exception.code,status)
