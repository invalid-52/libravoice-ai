"""Public digital discovery, independent of student authentication and storage."""
from fastapi import FastAPI, HTTPException, Query, Response
from backend.digital_sources import search_sources

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/api/discover")
async def discover(response: Response, q: str = Query(min_length=2, max_length=160)):
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(422, "Enter a book title, author or ISBN.")
    sources = await search_sources(query)
    if all(s["status"] == "ok" for s in sources):
        response.headers["Cache-Control"] = "public, s-maxage=300"
    else:
        response.headers["Cache-Control"] = "public, s-maxage=15"
    return {"sources":sources}
