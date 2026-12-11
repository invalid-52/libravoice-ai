"""Local-only disposable login demonstration. Start the Vite dev server separately."""
import getpass
import argparse
import os
import secrets
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--student-prototype", action="store_true", help="Prepare 140 synthetic roll-number logins")
    prototype = parser.parse_args().student_prototype
    student = None if prototype else getpass.getpass("Initial synthetic student password (8+ characters): ")
    librarian = secrets.token_urlsafe(32) if prototype else getpass.getpass("Synthetic librarian password: ")
    if (student is not None and len(student) < 8) or not librarian:
        raise SystemExit("Both demo credentials are required.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        os.environ.update(APP_ENV="test", LIBRAVOICE_TEST_DIRECTORY=directory,
            LIBRAVOICE_TEST_LIBRARIAN_PASSWORD=librarian,
            CORS_ORIGINS="http://localhost:5173,http://127.0.0.1:5173",
            GROQ_API_KEY="", GEMINI_API_KEY="", ADMIN_PASSWORD_HASH=secrets.token_hex(64))
        from database import init_db
        from main import app
        from students import provision_students
        import uvicorn
        init_db()
        if prototype:
            for number in range(1, 141):
                roll = f"TESTSTUDENT{number:02d}"
                provision_students("pvpsit@" + roll, (roll,))
            print("Prototype ready: TESTSTUDENT01 through TESTSTUDENT140.")
        else:
            provision_students(student, ("TESTSTUDENT01",))
            print("Student: TESTSTUDENT01 or student@example.invalid. Librarian: librarian.")
        uvicorn.run(app,host="127.0.0.1",port=8000,access_log=False)


if __name__ == "__main__":
    main()
