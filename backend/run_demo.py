"""Local-only disposable login demonstration. Start the Vite dev server separately."""
import getpass
import os
import secrets
import tempfile


def main():
    student = getpass.getpass("Initial synthetic student password (8+ characters): ")
    librarian = getpass.getpass("Synthetic librarian password: ")
    if len(student) < 8 or not librarian:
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
        provision_students(student, ("TESTSTUDENT01",))
        print("Student: TESTSTUDENT01 or student@example.invalid. Librarian: librarian.")
        uvicorn.run(app,host="127.0.0.1",port=8000,access_log=False)


if __name__ == "__main__":
    main()
