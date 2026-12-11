"""Read-only synthetic dashboard. No institutional storage, credentials or session cookies."""
import hashlib
import os
import re
import secrets

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
ROLLS = tuple(f"TESTSTUDENT{n:02d}" for n in range(1, 141))
LOANS = (
    {"roll":ROLLS[0], "title":"Database System Concepts", "status":"Issued"},
    {"roll":ROLLS[1], "title":"Operating System Concepts", "status":"Reserved"},
)


class Login(BaseModel):
    login: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


@app.post("/api/prototype")
def dashboard(data: Login, response: Response):
    name = data.login.strip()
    roll = name.upper()
    if name.lower() in ("admin", "librarian"):
        role = name.lower()
        expected = os.getenv("PROTOTYPE_"+role.upper()+"_SHA256", "")
        if not re.fullmatch(r"[a-f0-9]{64}",expected):
            raise HTTPException(503,"Prototype sign-in is awaiting configuration.")
        valid = secrets.compare_digest(hashlib.sha256(data.password.encode()).hexdigest(),expected)
    else:
        role = "student"
        prefix = os.getenv("PROTOTYPE_STUDENT_PREFIX")
        if not prefix:
            raise HTTPException(503,"Prototype sign-in is awaiting configuration.")
        valid = roll in ROLLS and secrets.compare_digest(data.password.encode(),(prefix+roll).encode())
    if not valid:
        raise HTTPException(401,"Incorrect prototype ID or password.")
    response.headers["Cache-Control"]="private, no-store"
    return {"role":role, "login":roll if role=="student" else role,
            "students":ROLLS if role=="admin" else [],
            "loans":[item for item in LOANS if role!="student" or item["roll"]==roll]}
