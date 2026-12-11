"""Exercise the real ASGI app against an isolated database without provider calls."""
import os
import tempfile
import unittest
from pathlib import Path

tmp = tempfile.TemporaryDirectory()
os.environ.update(LIBRAVOICE_TEST_DIRECTORY=tmp.name,
                  GEMINI_API_KEY="", GROQ_API_KEY="", APP_ENV="test", CORS_ORIGINS="http://localhost:5173")
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from sqlalchemy import create_engine, text
from unittest.mock import patch
from main import app
from auth import hash_password
from database import init_db, engine


class LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if Path(engine.url.database).resolve() != (Path(tmp.name) / "library.db").resolve():
            raise RuntimeError("Test suite requires its isolated temporary database.")
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        engine.dispose()
        tmp.cleanup()

    def test_seed_is_idempotent(self):
        init_db()
        titles = self.client.get("/api/books").json()
        self.assertEqual(len(titles), 48)
        self.assertEqual(sum(b["total_copies"] for b in titles), 193)
        self.assertEqual(len(self.client.get("/api/branches").json()), 8)

    def test_production_health_requires_connected_postgres(self):
        with patch.dict(os.environ, APP_ENV="production"):
            for connected, dialect, expected in [(False,"postgresql",503),(True,"sqlite",503),(True,"postgresql",200)]:
                with self.subTest(connected=connected,dialect=dialect), patch("main.check_database_health",return_value=(connected,dialect)):
                    response = self.client.get("/health")
                    self.assertEqual(response.status_code, expected)
                    self.assertEqual(response.json()["database"]["connected"], connected)

    def test_legacy_data_preserved(self):
        old = create_engine("sqlite://")
        with old.begin() as c:
            c.execute(text("create table books (title text)"))
            c.execute(text("insert into books values ('legacy record')"))
        with patch("database.engine", old), self.assertRaises(RuntimeError):
            init_db()
        with old.connect() as c:
            self.assertEqual(c.scalar(text("select title from books")), "legacy record")
        old.dispose()

    def test_admin_lifecycle(self):
        salt = os.urandom(16)
        password = os.urandom(18).hex()
        with patch.dict(os.environ, ADMIN_PASSWORD_HASH=salt.hex()+"$"+hash_password(password,salt)):
            self.assertEqual(self.client.get("/api/calls").status_code,401)
            self.assertEqual(self.client.post("/api/auth/login",json={"password":password}).status_code,403)
            origin={"origin":"http://localhost:5173"}
            self.assertEqual(self.client.post("/api/auth/login",json={"password":password},headers=origin).status_code,200)
            self.assertEqual(self.client.get("/api/calls").status_code,200)
            self.assertEqual(self.client.post("/api/auth/logout",headers=origin).status_code,200)
            self.assertEqual(self.client.get("/api/analytics/overview").status_code,401)

    def test_registered_student_and_staff_workflow(self):
        from students import provision_students

        temporary = "initial-test-password"
        permanent = "changed-test-password"
        self.assertEqual(provision_students(temporary, ("TESTROLL01", "TESTROLL02")), 2)
        origin = {"origin": "http://localhost:5173"}
        login = "/api/auth/student/login"
        session = "/api/auth/student/session"
        change = "/api/auth/student/change-password"
        suggestions = "/api/student/suggestions"
        first = {"username": "testroll01", "password": temporary}
        proposal = {"title": "  Design Patterns  ", "author": "Erich Gamma",
                    "publisher": "Addison-Wesley", "reason": "A reference for software design."}
        student = TestClient(app, headers=origin)
        other = TestClient(app, headers=origin)
        admin = TestClient(app, headers=origin)
        self.assertEqual(student.get(suggestions).status_code, 401)
        self.assertEqual(student.post(login, json={**first, "username": "NOTENROLLED"}).status_code, 401)
        self.assertTrue(student.post(login, json=first).json()["must_change_password"])
        self.assertTrue(other.post(login, json=first).json()["must_change_password"])
        self.assertEqual(student.get("/api/student/reservations").status_code, 403)
        self.assertEqual(student.post(suggestions, json=proposal).status_code, 403)
        self.assertEqual(student.post(change, json={"current_password": temporary,
                                                   "new_password": temporary}).status_code, 400)
        response = student.post(change, json={"current_password": temporary, "new_password": permanent})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(student.get(session).json()["must_change_password"])
        self.assertEqual(other.get(session).status_code, 401)
        self.assertEqual(provision_students(temporary, ("TESTROLL01", "TESTROLL02")), 0)
        self.assertEqual(other.post(login, json=first).status_code, 401)
        self.assertEqual(student.post(suggestions, json={**proposal, "publisher": " "}).status_code, 422)
        response = student.post(suggestions, json=proposal)
        self.assertEqual(response.status_code, 201, response.text)
        item = response.json()
        self.assertEqual(item["title"], "Design Patterns")
        self.assertEqual(item["status"], "PENDING")
        self.assertEqual(student.get("/api/admin/suggestions").status_code, 401)

        last = {"username": "TESTROLL02", "password": temporary}
        self.assertTrue(other.post(login, json=last).json()["must_change_password"])
        self.assertEqual(other.post(change, json={"current_password": temporary,
                                                 "new_password": permanent}).status_code, 200)
        self.assertEqual(other.get(suggestions).json(), [])
        second = other.post(suggestions, json=proposal).json()
        correction = {"title":second["title"],"reason":"Please add this title for the reading group."}
        endpoint = f"{suggestions}/{second['id']}"
        self.assertEqual(student.patch(endpoint,json=correction).status_code,404)
        self.assertEqual(other.patch(endpoint,json=correction).json()["reason"],correction["reason"])
        self.assertEqual(student.post(f"{suggestions}/{second['id']}/withdraw").status_code, 404)

        salt = os.urandom(16)
        admin_password = "temporary-test-admin"
        with patch.dict(os.environ, ADMIN_PASSWORD_HASH=salt.hex()+"$"+hash_password(admin_password,salt)):
            self.assertEqual(admin.post("/api/auth/login", json={"password": admin_password}).status_code, 200)
        self.assertEqual(len(admin.get("/api/admin/students").json()), 2)
        demand = admin.get("/api/admin/acquisitions/demand").json()
        self.assertEqual((demand[0]["requests"],demand[0]["students"]), (2,2))
        withdrawn = other.post(f"{suggestions}/{second['id']}/withdraw").json()
        self.assertEqual([entry["status"] for entry in withdrawn["history"]], ["PENDING","PENDING","WITHDRAWN"])
        self.assertEqual(other.patch(endpoint,json=correction).status_code,409)
        self.assertEqual(admin.get("/api/admin/acquisitions/demand").json()[0]["students"], 1)
        admin_suggestions = "/api/admin/suggestions"
        self.assertTrue(any(row["registration_number"] == "TESTROLL01" for row in admin.get(admin_suggestions).json()))
        for status in ("APPROVED", "ORDERED", "ADDED", "REJECTED"):
            response = admin.patch(f"{admin_suggestions}/{item['id']}",
                                   json={"status": status, "admin_note": "Reviewed by the library."})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(student.get(suggestions).json()[0]["status"], status)

        book_url = "/api/student/bookmarks/1"
        reading = "/api/student/reading"
        resource = {"title":"Fixture volume","url":"https://openlibrary.org/works/OL1W"}
        for _ in range(2):
            self.assertEqual(student.post(reading,json=resource).status_code,200)
        entries = student.get(reading).json()
        self.assertEqual(len(entries),1)
        entry = f"{reading}/{entries[0]['id']}"
        note = {"collection":"Course texts","status":"Reading","notes":"Private fixture note"}
        self.assertEqual(student.patch(entry,json=note).status_code,200)
        self.assertEqual(student.get(reading).json()[0]["notes"],note["notes"])
        self.assertEqual(other.get(reading).json(),[])
        self.assertEqual(other.patch(entry,json=note).status_code,404)
        self.assertEqual(other.delete(entry).status_code,404)
        self.assertEqual(student.delete(entry).status_code,200)
        self.assertEqual(student.post(reading,json={**resource,"url":"https://example.invalid"}).status_code,422)
        reservation = student.post("/api/student/reservations", json={"book_id":1})
        self.assertEqual(reservation.status_code, 201, reservation.text)
        route = "/api/admin/reservations/" + reservation.json()["reservation_id"]
        self.assertEqual(admin.post(route+"/decision", json={"approve":True}).status_code, 200)
        issue = {"action":"issue","due_at":"2099-01-01T12:00:00Z"}
        self.assertEqual(student.post(route+"/circulate", json=issue).status_code, 401)
        self.assertEqual(admin.post(route+"/circulate", json=issue).json()["status"], "ISSUED")
        self.assertEqual(admin.post(route+"/circulate", json=issue).status_code, 409)
        from datetime import datetime, timedelta
        later=(datetime.fromisoformat(issue["due_at"].replace("Z","+00:00"))+timedelta(days=7)).isoformat()
        self.assertEqual(admin.post(route+"/circulate",json={"action":"renew","due_at":issue["due_at"]}).status_code,422)
        self.assertEqual(admin.post(route+"/circulate",json={"action":"renew","due_at":later}).status_code,200)
        self.assertEqual(admin.get("/api/admin/circulation-summary").json()["issued"],1)
        self.assertEqual(other.get("/api/student/reservations").json(), [])
        self.assertTrue(student.get("/api/student/reservations").json()[0]["due_at"])
        self.assertEqual(admin.post(route+"/circulate", json={"action":"return"}).json()["status"], "RETURNED")
        self.assertEqual(admin.post(route+"/circulate", json={"action":"return"}).status_code, 409)
        self.assertEqual(student.put(book_url).status_code, 200)
        self.assertEqual(student.put(book_url).status_code, 200)
        self.assertEqual(len(student.get("/api/student/bookmarks").json()), 1)
        self.assertEqual(other.get("/api/student/bookmarks").json(), [])
        self.assertEqual(student.delete(book_url).status_code, 200)
        notice = student.get("/api/student/notifications").json()[0]
        url = f"/api/student/notifications/{notice['id']}"
        self.assertEqual(other.patch(url).status_code, 404)
        self.assertFalse(student.patch(url).json()["unread"])

        account = "/api/admin/students/TESTROLL01"
        self.assertEqual(admin.patch(account, json={"is_active": False}).status_code, 200)
        self.assertEqual(student.get(session).status_code, 401)
        self.assertEqual(admin.patch(account, json={"is_active": True}).status_code, 200)
        self.assertEqual(student.get(session).status_code, 401)
        reset = admin.post(account + "/reset-password").json()["temporary_password"]
        self.assertEqual(student.post(login, json={**first, "password": permanent}).status_code, 401)
        self.assertTrue(student.post(login, json={**first, "password": reset}).json()["must_change_password"])

    def test_public_http_contract(self):
        self.assertEqual(self.client.get("/health").json()["database"]["dialect"], "sqlite")
        self.assertEqual(self.client.get("/docs").status_code, 200)
        self.assertEqual(self.client.get("/api/books").status_code, 200)
        preflight = self.client.options("/api/chat", headers={
            "origin": "http://localhost:5173",
            "access-control-request-method": "POST",
            "access-control-request-headers": "content-type",
        })
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(preflight.headers["access-control-allow-origin"], "http://localhost:5173")
        with patch("main.get_gemini_service") as provider:
            from unittest.mock import AsyncMock

            service = provider.return_value
            service.ask_librarian = AsyncMock(return_value="The book is on shelf A.")
            service.model = "test-model"
            response = self.client.post("/api/chat", json={"message": "Where is the book?"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["response"], "The book is on shelf A.")

    def test_exotel_endpoint_discovery(self):
        from types import SimpleNamespace

        with patch.dict(os.environ, EXOTEL_WS_USER="", EXOTEL_WS_PASSWORD=""):
            self.assertEqual(self.client.get("/ws/exotel").status_code, 503)
        with patch.dict(os.environ, EXOTEL_WS_USER="fixture", EXOTEL_WS_PASSWORD="local-only"), \
                patch("main.get_gemini_service", return_value=SimpleNamespace(is_configured=True)):
            public = self.client.get("/ws/exotel")
            self.assertEqual(public.status_code, 426)
            self.assertEqual(public.json(), {"status": "websocket_upgrade_required"})
            self.assertEqual(public.headers["upgrade"], "websocket")

    def test_websocket_access(self):
        for path in ("/ws/voice","/ws/transcripts","/ws/exotel"):
            with self.subTest(path=path), self.assertRaises(WebSocketDisconnect):
                with self.client.websocket_connect(path):
                    pass

    def test_search_and_copy_details(self):
        result=self.client.get("/api/books/search",params={"q":"intelligence"}).json()
        self.assertTrue(result)
        book=self.client.get("/api/books/"+str(result[0]["id"])).json()
        self.assertEqual(book["total_copies"],len(book["copies"]))

    def test_inventory_and_authorization(self):
        import secrets, time
        from auth import sessions
        fields = {"title":"Maintenance test","author":"Test author","branch":"IT","category":"Testing"}
        origin={"origin":"http://localhost:5173"}
        self.assertEqual(self.client.post("/api/admin/books",json=fields,headers=origin).status_code,401)
        cookie=secrets.token_urlsafe()
        sessions[cookie]=time.monotonic()+60
        headers={**origin,"cookie":"lv_admin="+cookie}
        try:
            book=self.client.post("/api/admin/books",json=fields,headers=headers)
            self.assertEqual(book.status_code,201)
            title_id=book.json()["id"]
            endpoint=f"/api/admin/books/{title_id}"
            fields["author"]="Updated"
            self.assertEqual(self.client.put(endpoint,json=fields,headers=headers).json()["author"],"Updated")
            copy={"accession_number":"test-accession","availability_status":"AVAILABLE","floor":"First","shelf_number":"1","rack_number":"1","department":"IT"}
            result=self.client.post(endpoint+"/copies",json=copy,headers=headers)
            self.assertEqual(result.status_code,201)
            self.assertEqual(self.client.post(endpoint+"/copies",json=copy,headers=headers).status_code,409)
            self.assertEqual(self.client.delete(endpoint,headers=headers).status_code,409)
            copy_id=result.json()["copies"][0]["copy_id"]
            copy["availability_status"]="ISSUED"
            self.assertEqual(self.client.put(f"/api/admin/copies/{copy_id}",json=copy,headers=headers).status_code,200)
            self.assertEqual(self.client.get(f"/api/books/{title_id}").json()["available_copies"],0)
        finally:
            sessions.pop(cookie,None)
            from database import SessionLocal
            from models import Book
            with SessionLocal() as db:
                record=db.query(Book).filter_by(title="Maintenance test").one_or_none()
                if record:
                    db.delete(record)
                    db.commit()

    def test_exotel_simulated_call(self):
        import asyncio
        import base64
        from contextlib import asynccontextmanager
        from types import SimpleNamespace

        from google.genai import types
        from main import transcript_manager

        inputs = []

        class Session:
            def __init__(self):
                self.received_audio = asyncio.Event()
                self.replied = False

            async def send_realtime_input(self, **kwargs):
                inputs.append(kwargs)
                if "audio" in kwargs:
                    self.received_audio.set()

            async def receive(self):
                await self.received_audio.wait()
                if self.replied:
                    await asyncio.Event().wait()
                self.replied = True
                yield types.LiveServerMessage(server_content=types.LiveServerContent(
                    input_transcription=types.Transcription(text="Where is the book?"),
                    output_transcription=types.Transcription(text="On the first floor."),
                    model_turn=types.Content(parts=[
                        types.Part(inline_data=types.Blob(data=bytes(9600), mime_type="audio/pcm"))
                    ]),
                    turn_complete=True,
                ))

        @asynccontextmanager
        async def connect(**kwargs):
            assert kwargs["telephone"]
            yield Session()

        provider = SimpleNamespace(is_configured=True, connect_live_session=connect)
        basic = base64.b64encode(b"fixture:local-only").decode()
        with patch.dict(os.environ, EXOTEL_WS_USER="fixture", EXOTEL_WS_PASSWORD="local-only"), \
                patch("exotel.get_gemini_service", return_value=provider):
            with self.client.websocket_connect("/ws/exotel", headers={"authorization": "Basic " + basic}) as ws:
                ws.send_json({"event": "connected"})
                ws.send_json({"event": "start", "stream_sid": "S1", "start": {
                    "call_sid": "UNIT-CALL", "from": "+910000000012", "media_format": {"sample_rate": "8000"},
                }})
                ws.send_json({"event": "media", "media": {"payload": base64.b64encode(bytes(320)).decode()}})
                outbound = ws.receive_json()
                self.assertEqual(outbound["event"], "media")
                self.assertEqual(outbound["stream_sid"], "S1")
                self.assertTrue(base64.b64decode(outbound["media"]["payload"]))
                ws.send_json({"event": "stop"})
                while (frame := ws.receive())["type"] != "websocket.close":
                    pass
                self.assertEqual(frame["code"], 1000)
        self.assertEqual(len([item for item in inputs if "text" in item]), 1)
        self.assertTrue(any("audio" in item for item in inputs))
        events = [event for event in transcript_manager._recent if event["call_id"] == "UNIT-CALL"]
        self.assertEqual([event["speaker"] for event in events if event["type"] == "transcript.final"],
                         ["CALLER", "LIBRAVOICE"])
        self.assertTrue(any(event["type"] == "call.ended" for event in events))

        admin = TestClient(app, headers={"origin": "http://localhost:5173"})
        salt = os.urandom(16)
        password = "test-exotel-admin"
        with patch.dict(os.environ, ADMIN_PASSWORD_HASH=salt.hex() + "$" + hash_password(password, salt)):
            self.assertEqual(admin.post("/api/auth/login", json={"password": password}).status_code, 200)
        history = admin.get("/api/calls/UNIT-CALL/transcript").json()
        self.assertEqual(history["call"]["status"], "COMPLETED")
        self.assertTrue(history["call"]["masked_caller_number"].endswith("12"))
        self.assertEqual([row["transcript_text"] for row in history["transcripts"]],
                         ["Where is the book?", "On the first floor."])

    def test_barge_in_discards_audio_and_resumes(self):
        import asyncio, base64, time
        from types import SimpleNamespace
        from contextlib import asynccontextmanager
        from unittest.mock import AsyncMock
        from google.genai import types
        from main import transcript_manager

        class Session:
            def __init__(self):
                self.greeting = asyncio.Event()
                self.sent = False
            async def send_realtime_input(self, **data):
                if "text" in data:
                    self.greeting.set()
            async def receive(self):
                await self.greeting.wait()
                if self.sent:
                    await asyncio.Event().wait()
                self.sent = True
                for sample, interrupted in [(1800, False),(3100, True),(600, False)]:
                    audio = sample.to_bytes(2,"little",signed=True)*9600
                    content = types.LiveServerContent(
                        interrupted=interrupted, turn_complete=True,
                        model_turn=types.Content(parts=[types.Part(inline_data=types.Blob(data=audio,mime_type="audio/pcm"))]))
                    yield types.LiveServerMessage(server_content=content)

        @asynccontextmanager
        async def connect(**kwargs):
            yield Session()
        provider=SimpleNamespace(is_configured=True,connect_live_session=connect)
        basic=base64.b64encode(b"fixture:local-only").decode()
        with patch.dict(os.environ,EXOTEL_WS_USER="fixture",EXOTEL_WS_PASSWORD="local-only"), patch("exotel.get_gemini_service",return_value=provider):
            with self.client.websocket_connect("/ws/exotel",headers={"authorization":"Basic "+basic}) as ws:
                ws.send_json({"event":"start","stream_sid":"S2","start":{"call_sid":"UNIT-BARGE"}})
                seen_clear=False
                while True:
                    msg=ws.receive_json()
                    if msg["event"]=="clear":
                        seen_clear=True
                    elif msg["event"]=="media":
                        pcm=base64.b64decode(msg["media"]["payload"])
                        value=int.from_bytes(pcm[:2],"little",signed=True)
                        self.assertEqual(value,600 if seen_clear else 1800)
                        if seen_clear:
                            break
                ws.send_json({"event":"stop"})
                for _ in range(100):
                    if any(e["call_id"]=="UNIT-BARGE" and e["type"]=="call.ended" for e in transcript_manager._recent):
                        break
                    time.sleep(.01)
        timings=[e["elapsed_ms"] for e in transcript_manager._recent if e["call_id"]=="UNIT-BARGE" and e["type"]=="audio.first_sent"]
        self.assertEqual(len(timings),1)
        self.assertGreaterEqual(timings[0],0)

    def test_demo_is_reproducible_and_separate(self):
        from demo import demo_report
        from database import SessionLocal
        from models import CallSession
        with SessionLocal() as db:
            before=db.query(CallSession).count()
            report=demo_report()
            self.assertEqual(report,demo_report())
            self.assertTrue(300<=len(report["calls"])<=500)
            self.assertEqual(len({c["started"][:10] for c in report["calls"]}),30)
            self.assertTrue(all(c["id"].startswith("DEMO-") for c in report["calls"]))
            self.assertEqual(db.query(CallSession).count(),before)

    def test_stream_resampling_packet_boundaries(self):
        from audio_utils import StreamResampler
        from array import array
        data=array("h", [2000,-2000]*750).tobytes()
        for rates in [(8000,16000),(24000,8000),(24000,16000)]:
            expected=StreamResampler(*rates).convert(data)
            chunked=StreamResampler(*rates)
            self.assertEqual(expected,b"".join(chunked.convert(data[i:i+73]) for i in range(0,len(data),73)))
            self.assertEqual(len(expected),2*((len(data)//2)*rates[1]//rates[0]))

    def test_insight_review_and_percentiles(self):
        from insights import save_report
        from auth import sessions
        import time,secrets
        token=secrets.token_urlsafe()
        sessions[token]=time.monotonic()+60
        headers={"origin":"http://localhost:5173","cookie":"lv_admin="+token}
        try:
            save_report("UNIT-INSIGHT","COMPLETED",[{"tool":"get_book_availability","title":"Fixture","elapsed_ms":40,"issue":"All copies unavailable"}],350)
            self.assertEqual(self.client.get("/api/admin/insights").status_code,401)
            report=self.client.get("/api/admin/insights",headers=headers).json()
            self.assertTrue(any(i["call_id"]=="UNIT-INSIGHT" for i in report["issues"]))
            self.assertIsNone(report["tools"]["p95"])
            url="/api/admin/insights/UNIT-INSIGHT/review"
            self.assertEqual(self.client.put(url,headers=headers,json={"resolved":True,"note":"Reviewed"}).status_code,200)
            reviews=self.client.get("/api/admin/insights",headers=headers).json()["issues"]
            self.assertTrue(next(i for i in reviews if i["call_id"]=="UNIT-INSIGHT")["resolved"])
        finally:
            sessions.pop(token,None)

    def test_browser_audio_greeting_interrupt_and_input(self):
        import asyncio
        from contextlib import asynccontextmanager
        from types import SimpleNamespace
        from google.genai import types

        inputs = []
        class Session:
            async def send_realtime_input(self, **kwargs):
                inputs.append(kwargs)
            async def receive(self):
                if len(inputs) < 2:
                    await asyncio.sleep(.01)
                    return
                if len(inputs) > 2:
                    await asyncio.Event().wait()
                inputs.append({"finished": True})
                for interrupted, pcm in [(True,b"old!"), (False,b"new!")]:
                    yield types.LiveServerMessage(server_content=types.LiveServerContent(
                        interrupted=interrupted, model_turn=types.Content(parts=[
                            types.Part(inline_data=types.Blob(data=pcm,mime_type="audio/pcm"))])))
        @asynccontextmanager
        async def connect():
            yield Session()
        provider = SimpleNamespace(is_configured=True, live_model="fixture", connect_live_session=connect)
        with patch("main.get_gemini_service",return_value=provider):
            with self.client.websocket_connect("/ws/voice",headers={"origin":"http://localhost:5173"}) as ws:
                self.assertEqual(ws.receive_json()["type"], "session_started")
                ws.send_bytes(bytes(640))
                self.assertEqual(ws.receive_json()["type"], "interrupted")
                self.assertEqual(ws.receive_bytes(), b"new!")
                ws.close()
                from limits import active
                import time
                for _ in range(100):
                    if not active:
                        break
                    time.sleep(.01)
                self.assertFalse(active)
        self.assertIn("Welcome", inputs[0]["text"])
        self.assertEqual(inputs[1]["audio"].data, bytes(640))

    def test_published_catalogue_matches_website(self):
        import sqlite3, json
        root=Path(__file__).resolve().parents[2]
        from contextlib import closing
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript((root/"backend/published_catalogue.sql").read_text(encoding="utf-8"))
            titles=json.loads((root/"frontend/src/catalogue.json").read_text(encoding="utf-8"))
            published=db.execute("select books.id,title,count(book_copies.id) from books left join book_copies on books.id=book_id group by books.id").fetchall()
            self.assertEqual(sorted(published),sorted((b["id"],b["title"],b["total_copies"]) for b in titles))
            tables={r[0] for r in db.execute("select name from sqlite_master where type='table'")}
            self.assertEqual(tables, {"books","book_copies","library_information"})

    def test_summary_evidence_validation(self):
        import asyncio
        from database import SessionLocal
        from insights import SummaryJob
        from models import CallSession,CallTranscript
        from summaries import process_one
        for state in ("complete","failed"):
            call_id="SUMMARY-"+state
            with SessionLocal.begin() as db:
                db.add(CallSession(call_id=call_id,status="COMPLETED"))
                db.flush()
                for speaker in ("CALLER","AI"):
                    db.add(CallTranscript(call_id=call_id,transcript_id=call_id+speaker,speaker=speaker,transcript_text="Opening hours"))
                db.add(SummaryJob(call_id=call_id))
            async def generate(source,schema):
                return schema(purpose="Hours",main_questions=["When is the library open?"],outcome="Answered",
                              languages=["English"],unresolved=[],evidence_ids=[call_id+"AI" if state=="complete" else "unknown"])
            self.assertTrue(asyncio.run(process_one(generate)))
            with SessionLocal() as db:
                self.assertEqual(db.get(SummaryJob,call_id).state,state)
                self.assertEqual(db.query(CallTranscript).filter_by(call_id=call_id).count(),2)

    def test_csv_import_preview_and_rollback(self):
        from auth import sessions
        from database import SessionLocal
        from models import Book
        import time,secrets
        token=secrets.token_urlsafe()
        sessions[token]=time.monotonic()+60
        headers={"origin":"http://localhost:5173","cookie":"lv_admin="+token}
        path="/api/admin/catalogue-import"
        csv="title,author,branch,category\nCSV fixture,Library,IT,Reference"
        try:
            body={"content":csv,"apply":False}
            self.assertEqual(self.client.post(path,json=body,headers={"origin":headers["origin"]}).status_code,401)
            self.assertEqual(len(self.client.post(path,json=body,headers=headers).json()["rows"]),1)
            body.update(apply=True, content=csv+"\nBad,Library,UNKNOWN,Reference")
            self.assertEqual(self.client.post(path,json=body,headers=headers).status_code,422)
            with SessionLocal() as db:
                self.assertFalse(db.query(Book).filter_by(title="CSV fixture").count())
            body["content"]=csv
            self.assertEqual(len(self.client.post(path,json=body,headers=headers).json()["rows"]),1)
            self.assertEqual(self.client.post(path,json=body,headers=headers).json()["skipped"],1)
        finally:
            sessions.pop(token,None)
            with SessionLocal.begin() as db:
                db.query(Book).filter_by(title="CSV fixture").delete()
