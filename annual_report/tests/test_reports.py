import base64
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from annual_report.ai import Provider, facts
from annual_report.export import pdf
from annual_report.model import ValidationError, build_view, catalog, default_config, import_sqlite, normalize, validate_config
from annual_report.render import document
from annual_report.server import Application, make_server
from annual_report.store import ConflictError, Store
from annual_report.templates import TemplateDefinition, discover

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT.parent / "data" / "fitness.sqlite"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3ioAAAAASUVORK5CYII=")


def fixture():
    return {"sessions": [
        {"date": "2024-12-31", "exercises": [{"name": "深蹲", "weight_kg": 999}]},
        {"date": "2025-01-01", "exercises": [
            {"name": "卧推", "weight_kg": 60, "weight_lb": 132, "reps": 8, "sets": 3, "note": "PRIVATE-RAW-NOTE"},
            {"name": "卧推", "weight_kg": 65, "reps": "8", "sets": 1},
            {"name": "深蹲", "weight_kg": 200, "skipped": True}]},
        {"date": "2025-01-01", "exercises": [{"name": "卧推别名", "weight_kg": 70, "reps": 8}]},
        {"date": "2025-01-08", "exercises": [{"name": "卧推", "weight_kg": 72.5, "reps": 8, "sets": 3}]},
        {"date": "2025-03-01", "exercises": [
            {"name": "卧推", "weight_kg": 80, "reps": 5},
            {"name": "卧推", "weight_kg": 900, "uncertain": True},
            {"name": "卧推", "weight_lb": 180, "reps": 8},
            {"name": "卧推", "weight_kg": 999, "weight_basis": "per_hand", "reps": 8}]}]}


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.data = normalize(fixture())
        self.config = default_config(self.data)
        self.config["year"] = 2025
        self.config["highlights"] = [dict(name="卧推", unit="kg", basis="total", excluded_ids=[])]

    def test_sessions_days_weeks_missing_and_ranking(self):
        v = build_view(self.data, self.config)
        self.assertEqual((v["session_count"], v["training_days"], v["longest_weeks"]), (4, 3, 2))
        self.assertEqual((v["completed_entries"], v["recorded_sets"], v["missing_sets"], v["skipped"]), (8, 7, 5, 1))
        self.assertEqual(v["months"][:3], [3, 0, 1])
        self.assertEqual(v["top"][0]["count"], 3)
        self.config["aliases"] = {"卧推别名": "卧推"}
        self.assertEqual(catalog(self.data, self.config)[0]["count"], 4)

    def test_weight_units_gaps_basis_and_exclusion(self):
        s = build_view(self.data, self.config)["strength"][0]
        self.assertEqual(s["monthly"][0]["weight"], 72.5)
        self.assertIsNone(s["monthly"][1])
        self.assertEqual(s["monthly"][2]["weight"], 80)
        self.assertFalse(s["comparable"])
        self.assertIsNone(s["difference"])
        last = next(r for r in s["records"] if r["weight"] == 80)
        self.config["highlights"][0]["excluded_ids"] = [last["id"]]
        s = build_view(self.data, self.config)["strength"][0]
        self.assertTrue(s["comparable"])
        self.assertEqual(s["difference"], 12.5)
        self.config["highlights"][0]["unit"] = "lb"
        s = build_view(self.data, self.config)["strength"][0]
        self.assertEqual(s["count"], 2)
        self.assertEqual(s["monthly"][0]["weight"], 132)
        self.assertEqual(s["monthly"][2]["weight"], 180)

    def test_empty_year_and_new_year_week(self):
        self.config["year"] = 2026
        v = build_view(self.data, self.config)
        self.assertEqual(v["session_count"], 0)
        self.assertIsNone(v["first"])
        self.assertEqual(v["months"], [0] * 12)
        self.assertEqual(v["longest_weeks"], 0)
        self.assertEqual(v["strength"][0]["count"], 0)

    def test_json_validation_and_preserved_extras(self):
        for value, expected in (({"sessions":[{"date":"2025-02-30"}]}, "sessions[0].date"),
                                ({"sessions":[{"date":"2025-01-01","exercises":[{"name":""}]}]}, "name"),
                                ({"sessions":[{"date":"2025-01-01","exercises":[{"name":"动作","sets":-1}]}]}, "sets")):
            with self.subTest(value=value), self.assertRaisesRegex(ValidationError, expected.replace("[", "\[").replace("]", "\]")):
                normalize(value)
        data = normalize({"sessions":[{"id":42,"date":"2025-01-01","exercises":[{"name":"动作","detail":"保留","reps_scheme":[8,6],"skipped":"0"}]}]})
        self.assertEqual(data["sessions"][0]["source_id"], 42)
        self.assertEqual(data["sessions"][0]["exercises"][0]["detail"], "保留")
        self.assertFalse(data["sessions"][0]["exercises"][0]["skipped"])

    @unittest.skipUnless(DB.is_file(), "workspace database unavailable")
    def test_real_database_and_source_not_modified(self):
        before = hashlib.sha256(DB.read_bytes()).digest()
        data = import_sqlite(DB)
        self.assertEqual({y:sum(s["date"].startswith(str(y)) for s in data["sessions"]) for y in (2023,2024,2025,2026)},
                         {2023:28,2024:88,2025:90,2026:46})
        cfg = default_config(data)
        self.assertEqual(cfg["year"], 2026)
        self.assertEqual(build_view(data,cfg)["last"], "2026-09-04")
        cfg["year"] = 2025
        view = build_view(data,cfg)
        self.assertEqual((view["completed_entries"],view["recorded_sets"],view["missing_sets"]),(658,1889,38))
        self.assertEqual(hashlib.sha256(DB.read_bytes()).digest(), before)


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = Application(self.tmp.name)
        self.id = self.app.store.create(json.dumps(fixture()).encode(), "sample.json")

    def test_photo_save_reopen_and_revision_conflict(self):
        p, _ = self.app.store.read(self.id)
        photo = self.app.store.upload_photo(self.id, PNG)
        photo.update(date="2025-01-01", caption="认真训练", x=25, y=70)
        p["config"]["photos"] = dict(before=photo, after=photo, gallery=[photo])
        p["config"]["reflection"] = "保持自己的节奏。"
        self.app.store.save(self.id,p["config"],0)
        reopened = Application(self.tmp.name)
        p, _ = reopened.store.read(self.id)
        self.assertEqual(p["revision"],1)
        self.assertEqual(p["config"]["photos"]["gallery"][0]["x"],25)
        self.assertEqual(reopened.store.asset(self.id,photo["asset_id"])[0],PNG)
        with self.assertRaises(ConflictError):
            reopened.store.save(self.id,p["config"],0)
        html = reopened.html(self.id,inline=True)
        self.assertEqual(html.count("data:image/png;base64,"),3)
        self.assertNotIn("/api/projects/",html)
        self.assertNotIn("<script",html)
        self.assertIn("保持自己的节奏。",html)
        self.assertIn("起点",html)

    def test_sections_escaping_and_photo_limits(self):
        p, _ = self.app.store.read(self.id)
        c=p["config"];c["title"]="<script>alert(1)</script>";c["sections"]["rhythm"]=False
        self.app.store.save(self.id,c,0)
        html=self.app.html(self.id)
        self.assertNotIn("<script>",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertNotIn("训练日历",html)
        c["photos"]["gallery"]=[{}]*13
        with self.assertRaisesRegex(ValidationError,"12"):
            self.app.store.save(self.id,c,1)
        with self.assertRaises(ValidationError):
            self.app.store.asset(self.id,"../project.json")

    def test_sqlite_minimal_schema_and_bad_relationship(self):
        path=Path(self.tmp.name)/"tiny.sqlite"
        with sqlite3.connect(path) as db:
            db.executescript("CREATE TABLE sessions(id INTEGER,date TEXT); CREATE TABLE exercises(session_id INTEGER,name TEXT); INSERT INTO sessions VALUES(7,'2025-01-01'); INSERT INTO exercises VALUES(7,'引体向上');")
        data=import_sqlite(path)
        self.assertEqual(data["sessions"][0]["exercises"][0]["weight_kg"],None)
        with sqlite3.connect(path) as db:
            db.execute("INSERT INTO exercises VALUES(8,'动作')")
        with self.assertRaisesRegex(ValidationError,"未关联"):
            import_sqlite(path)

    def test_second_template_uses_same_view(self):
        p,d=self.app.store.read(self.id)
        v=build_view(d,p["config"])
        css=Path(self.tmp.name)/"other.css";css.write_text("body{color:black}")
        other=TemplateDefinition("minimal","测试",lambda v,img:f'<main>{v["year"]}: {v["session_count"]}</main>',css)
        self.app.templates[other.id]=other
        self.app.store.template_ids.add(other.id)
        p["config"]["template_id"]=other.id;self.app.store.save(self.id,p["config"],0)
        self.assertIn(f'{v["year"]}: {v["session_count"]}',self.app.html(self.id))

    @unittest.skipUnless(os.environ.get("RUN_PDF_TESTS"),"set RUN_PDF_TESTS=1 for Chrome integration")
    def test_actual_chrome_pdf(self):
        p,_=self.app.store.read(self.id)
        photo=self.app.store.upload_photo(self.id,PNG)
        p["config"]["photos"]={"before":photo,"after":photo,"gallery":[{**photo,"caption":"训练照片"} for _ in range(12)]}
        p["config"]["reflection"]="这一年，保持自己的节奏。"*120
        self.app.store.save(self.id,p["config"],0)
        raw=pdf(self.app.html(self.id,inline=True))
        self.assertTrue(raw.startswith(b"%PDF"))
        self.assertGreater(len(raw),10000)
        (Path(self.tmp.name)/"checked.pdf").write_bytes(raw)


class APITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.server=make_server(0,cls.tmp.name)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()

    def request(self,path,method="GET",data=None,headers=None):
        h={"Content-Type":"application/json"};h.update(headers or {})
        req=Request(self.base+path,json.dumps(data).encode() if data is not None else None,h,method=method)
        try:
            with urlopen(req,timeout=10) as response:
                raw=response.read();return response.status,json.loads(raw) if response.headers.get_content_type()=="application/json" else raw
        except HTTPError as e:
            return e.code,json.loads(e.read())

    def test_complete_api_and_invalid_inputs(self):
        status,s=self.request("/api/projects/import","POST",{"filename":"fitness.json","data":base64.b64encode(json.dumps(fixture()).encode()).decode()})
        self.assertEqual(status,201);project_id=s["project"]["id"];base="/api/projects/"+project_id
        c=s["project"]["config"];c["reflection"]="自己的节奏"
        self.assertEqual(self.request(base,"PUT",{"revision":0,"config":c})[0],200)
        self.assertEqual(self.request(base,"PUT",{"revision":0,"config":c})[0],409)
        self.assertIn("自己的节奏".encode(),self.request(base+"/export.html")[1])
        self.assertEqual(self.request(base+"/ai-draft","POST",{})[0],400)
        self.assertEqual(self.request(base+"/photos","POST",{"data":base64.b64encode(PNG).decode()})[0],201)
        self.assertEqual(self.request("/api/projects/import","POST",{"filename":"bad.json","data":"%%%"})[0],400)
        self.assertEqual(self.request("/api/health",headers={"Origin":"https://unrelated.example"})[0],403)
        with patch("annual_report.server.pdf",side_effect=RuntimeError("测试：Chrome 不可用")):
            status,value=self.request(base+"/export.pdf")
        self.assertEqual(status,502);self.assertIn("Chrome",value["error"])
        self.assertEqual(self.request(base)[0],200)

    def test_ai_draft_privacy_success_and_failure(self):
        received=[]
        class MockModel(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                raw=json.dumps({"choices":[{"message":{"content":"这一年，我保持自己的训练节奏。"}}]}).encode()
                self.send_response(200);self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
            def log_message(self,*args):
                pass
        mock=ThreadingHTTPServer(("127.0.0.1",0),MockModel)
        thread=threading.Thread(target=mock.serve_forever,daemon=True);thread.start()
        try:
            provider=Provider();provider.configure({"base_url":f"http://127.0.0.1:{mock.server_address[1]}/v1","model":"test","api_key":"SECRET-KEY"})
            data=normalize(fixture());cfg=default_config(data);cfg["highlights"]=[dict(name="卧推",unit="kg",basis="unknown",excluded_ids=[])]
            v=build_view(data,cfg);v["photos"]["before"]={"asset_id":"PHOTO-PRIVATE","caption":"PRIVATE-CAPTION"}
            self.assertIn("自己的训练节奏",provider.draft(v))
            sent=json.dumps(received[0],ensure_ascii=False)
            for private in ("PRIVATE-RAW-NOTE","PHOTO-PRIVATE","PRIVATE-CAPTION","SECRET-KEY","session_id"):
                self.assertNotIn(private,sent)
            self.assertNotIn("api_key",provider.public())
            with patch("annual_report.ai.urlopen",side_effect=TimeoutError):
                with self.assertRaisesRegex(RuntimeError,"连接失败或超时"):
                    provider.draft(v)
            with patch("annual_report.ai.urlopen") as opener:
                opener.return_value.__enter__.return_value.read.return_value=b"{}"
                with self.assertRaisesRegex(RuntimeError,"格式无效"):
                    provider.draft(v)
        finally:
            mock.shutdown();mock.server_close();thread.join()


if __name__ == "__main__":
    unittest.main()
