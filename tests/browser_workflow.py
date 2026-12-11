"""Run the live frontend against an isolated FastAPI database and a local browser."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
    password = secrets.token_urlsafe()
    temporary_password = secrets.token_urlsafe()
    student_password = secrets.token_urlsafe()
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()
    api = "http://127.0.0.1:18641"
    site = "http://127.0.0.1:18642"
    env = dict(os.environ, LIBRAVOICE_TEST_DIRECTORY=work,
               VITE_SUPABASE_URL=site, VITE_SUPABASE_PUBLISHABLE_KEY="isolated-test",
               VITE_PUBLIC_CATALOGUE_ONLY="false",
               ADMIN_PASSWORD_HASH=salt.hex()+"$"+digest, CORS_ORIGINS=site, APP_ENV="test",
               GEMINI_API_KEY="", VITE_API_BASE_URL=api, STUDENT_INITIAL_PASSWORD=temporary_password)
    # The backend suite verifies the full roster. Two accounts are sufficient here.
    fixture = (
        "import os, students, database, uvicorn; database.init_db(); "
        "students.provision_students(os.environ['STUDENT_INITIAL_PASSWORD'], ('TESTROLL01', 'TESTROLL02')); "
        "uvicorn.run('main:app', host='127.0.0.1', port=18641)"
    )
    commands = [([sys.executable, "-c", fixture], "backend"),
                ([shutil.which("node"),"node_modules/vite/bin/vite.js","--port","18642","--strictPort","--bypass-lock","--host","127.0.0.1"],"frontend")]
    processes = []
    try:
        for command, directory in commands:
            processes.append(subprocess.Popen(command,cwd=root/directory,env=env,stdout=subprocess.DEVNULL))
        for url in [api+"/health",site]:
            for attempt in range(320):
                try:
                    with urlopen(url,timeout=1):
                        break
                except OSError:
                    if any(proc.poll() is not None for proc in processes):
                        raise RuntimeError("A browser test service exited during startup")
                    time.sleep(.25)
            else:
                raise RuntimeError(f"Local test service did not start at {url}")
        with sync_playwright() as runner:
            browser=runner.chromium.launch(
                channel=os.getenv("PLAYWRIGHT_CHANNEL", "msedge"),
                args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
            )
            page=browser.new_page()
            page.set_default_timeout(10000)
            errors=[]
            page.on("pageerror",lambda exc: errors.append(str(exc)))
            for flow in ("invite", "recovery"):
                updates = []
                def simulate_auth(route):
                    updates.append(route.request.method == "PUT"
                        and route.request.headers.get("authorization") == "Bearer isolated-token"
                        and route.request.post_data_json == {"password":student_password})
                    route.fulfill(status=200,content_type="application/json",body="{}")
                page.route("**/auth/v1/user", simulate_auth)
                page.goto(site+"/student/activate#access_token=isolated-token&type="+flow)
                field = page.get_by_label("New password")
                field.fill(student_password)
                assert "#" not in page.url
                page.get_by_role("button",name="Set password").click()
                expect(page.get_by_role("heading",name="Password set")).to_be_visible()
                assert updates == [True]
                page.unroute("**/auth/v1/user", simulate_auth)
            page.goto(site+"/admin/books")
            page.wait_for_url("**/admin/login")
            page.get_by_label("Administrator password").fill(password)
            page.get_by_role("button",name="Sign in",exact=True).click()
            page.wait_for_url("**/admin/overview")
            page.get_by_role("navigation", name="Staff workspace").get_by_role("link", name="Catalogue", exact=True).click()
            page.get_by_role("textbox",name="title",exact=True).fill("Browser verification title")
            page.get_by_label("author",exact=True).fill("Library staff")
            page.get_by_label("category",exact=True).fill("Reference")
            page.get_by_role("button",name="Save title").click()
            page.get_by_role("option",name="Browser verification title").wait_for(state="attached")
            page.get_by_role("link",name="Physical inventory",exact=True).click()
            page.get_by_label("Title",exact=True).select_option(label="Browser verification title")
            for field,value in {"accession number":"E2E-1","floor":"First","shelf number":"A","rack number":"1","department":"IT"}.items():
                page.get_by_label(field,exact=True).fill(value)
            page.get_by_role("button",name="Save copy").click()
            page.get_by_text("Saved to library inventory.").wait_for()
            page.goto(site+"/catalogue")
            page.get_by_label("Search catalogue").fill("Browser verification title")
            page.locator(".shelves a").click()
            page.get_by_text("E2E-1",exact=False).wait_for()
            page.goto(site+"/admin/live-calls")
            page.get_by_text("Connected",exact=True).wait_for()
            page.goto(site+"/admin/agent")
            page.get_by_label("Opening greeting").fill("Welcome to the library help desk.")
            page.get_by_role("button",name="Save preferences").click()
            page.get_by_text("Preferences saved for new telephone calls.").wait_for()
            page.reload()
            expect(page.get_by_label("Opening greeting")).to_have_value("Welcome to the library help desk.")
            student = browser.new_page()
            student.set_default_timeout(10000)
            student.on("pageerror",lambda exc: errors.append(str(exc)))
            student.goto(site + "/student/suggestions")
            student.wait_for_url("**/student/login")
            student.get_by_label("Institutional email or registration number").fill("TESTROLL01")
            student.get_by_label("Password", exact=True).fill(temporary_password)
            student.get_by_role("button", name="Sign in", exact=True).click()
            student.get_by_role("heading", name="Set your new password").wait_for()
            student.get_by_label("New password").fill(student_password)
            student.get_by_role("button", name="Update password").click()
            student.wait_for_url("**/student/dashboard")
            for route, label in [("/catalogue","Search catalogue"),("/student/catalogue","Search books")]:
                student.goto(site+route)
                for identifier in ("ISBN-13: 978-0-13-461099-3","0134610997"):
                    student.get_by_label(label,exact=True).fill(identifier)
                    target = ".shelves a" if route == "/catalogue" else ".staff-body .row"
                    expect(student.locator(target)).to_have_count(1)
                    expect(student.locator(target)).to_contain_text("Artificial Intelligence: A Modern Approach")
            student.goto(site+"/student/dashboard")
            student.get_by_role("link", name="Open suggestion box").click()
            for label, value in {
                "Book title": "Browser suggestion",
                "Author": "Test author",
                "Publisher": "Test publisher",
                "Why should the library add this book?": "It supports coursework and independent study.",
            }.items():
                student.get_by_label(label, exact=True).fill(value)
            student.get_by_role("button", name="Submit suggestion").click()
            expect(student.get_by_text("PENDING", exact=True)).to_be_visible()

            page.goto(site + "/admin/overview")
            expect(page.get_by_text("1 awaiting review", exact=True)).to_be_visible()
            page.get_by_role("link", name="Review suggestions").click()
            page.get_by_text("Acquisition demand",exact=True).click()
            expect(page.get_by_text("1 students · 1 requests",exact=False)).to_be_visible()
            suggestion = page.locator(".row").filter(has_text="Browser suggestion")
            suggestion.get_by_role("button", name="Approve").click()
            expect(suggestion.get_by_text("APPROVED", exact=True)).to_be_visible()
            suggestion.get_by_role("button", name="Mark ordered").click()
            expect(suggestion.get_by_text("ORDERED", exact=True)).to_be_visible()
            page.get_by_label("Status", exact=True).select_option("PENDING")
            expect(page.get_by_text("No suggestions match this view.")).to_be_visible()
            student.reload()
            expect(student.get_by_text("ORDERED", exact=True)).to_be_visible()
            student.get_by_text("Review history",exact=True).click()
            expect(student.locator(".row details li")).to_have_count(3)
            page.goto(site + "/admin/students")
            expect(page.get_by_text("TESTROLL02", exact=True)).to_be_visible()
            student.close()

            page.get_by_role("button",name="Sign out").click()
            page.wait_for_url("**/admin/login")
            for width in (1440, 1024, 768, 375, 320):
                page.set_viewport_size({"width":width,"height":900})
                page.goto(site)
                page.get_by_role("heading",level=1).wait_for()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                # Production screenshots are captured by public_release.py against the 48-title catalogue.
                if width<=768:
                    page.get_by_role("button",name="Open menu").click()
                    page.get_by_role("link",name="Librarian login").wait_for()
                    page.get_by_role("link",name="Admin login").wait_for()
                    page.keyboard.press("Escape")
                page.goto(site+"/demo")
                page.get_by_role("button",name="Simulate example call").click()
                page.get_by_text("Demonstration completed.").wait_for()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.route("**/api/chat", lambda route: route.fulfill(json={
                "response": "First floor, rack 2.\n" + "long_reference_" * 18,
            }))
            sent_audio = []

            def voice_socket(socket):
                socket.send(json.dumps({"type": "session_started", "model": "test-model"}))

                def on_message(message):
                    if isinstance(message, bytes) and not sent_audio:
                        sent_audio.append(len(message))
                        socket.send(json.dumps({"type": "transcript", "speaker": "user", "text": "Where is the book?"}))
                        socket.send(json.dumps({"type": "transcript", "speaker": "librarian", "text": "First floor, rack 2."}))
                        socket.send(bytes(960))
                        socket.send(json.dumps({"type": "turn_complete"}))

                socket.on_message(on_message)

            page.route_web_socket("**/ws/voice", voice_socket)
            page.goto(site + "/assistant")
            page.get_by_label("Your message").fill("Where is the book?")
            page.get_by_role("button", name="Send", exact=True).click()
            expect(page.locator(".chat-assistant")).to_contain_text("First floor, rack 2.")
            for width in (390, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate("""() => {
                    const box = document.querySelector('.chat-box').getBoundingClientRect();
                    const left = document.querySelector('.chat-assistant').getBoundingClientRect();
                    const right = document.querySelector('.chat-user').getBoundingClientRect();
                    return box.width <= 768 && left.x < right.x && right.right <= box.right
                          && document.documentElement.scrollWidth <= innerWidth;
                }""")
            page.get_by_role("button", name="Voice mode").click()
            page.get_by_role("button", name="Start Voice Call").click()
            expect(page.locator(".voice-console .chat-assistant")).to_contain_text("First floor, rack 2.")
            expect(page.locator(".voice-console .chat-user")).to_contain_text("Where is the book?")
            assert sent_audio
            page.get_by_role("button", name="End Call").click()
            expect(page.get_by_role("button", name="Start Voice Call")).to_be_visible()
            assert not errors,errors
            browser.close()
            print("PASS: staff, catalogue, student onboarding and suggestions, chat layout, and simulated browser audio")
    finally:
        for proc in processes:
            proc.terminate()
        for proc in processes:
            proc.wait(timeout=10)
