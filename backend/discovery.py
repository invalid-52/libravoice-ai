"""Bounded digital catalogue lookups with source-specific evidence and failure states."""
import asyncio
import json
import re
import time
from collections import OrderedDict
from datetime import datetime, timezone
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from database import get_db
from library_service import search_books_in_db

router = APIRouter(tags=["Discovery"])
cache = OrderedDict()
capacity = asyncio.Semaphore(8)


def record(title, author, url, access="Catalogue record"):
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Missing title")
    return {"title": title[:400], "author": str(author or "")[:400], "url": url, "access": access}


def open_library(data):
    return [record(b["title"], ", ".join(b.get("author_name", [])), "https://openlibrary.org"+b["key"])
            for b in data["docs"] if re.fullmatch(r"/works/OL\d+W", b["key"])]


def gutenberg(data):
    return [record(b["title"], ", ".join(a["name"] for a in b["authors"]),
                   f'https://www.gutenberg.org/ebooks/{b["id"]}', "Publisher reading page")
            for b in data["results"][:10] if isinstance(b["id"], int)]


def google(data):
    if "items" not in data and data.get("totalItems") != 0:
        raise ValueError("Invalid volume response")
    return [record(b["volumeInfo"]["title"], ", ".join(b["volumeInfo"].get("authors", [])),
                   "https://books.google.com/books?id="+quote(b["id"], safe=""),
                   "Limited preview" if b.get("accessInfo", {}).get("viewability") == "PARTIAL"
                   else "Catalogue record") for b in data.get("items", [])]


def archive(data):
    records = []
    for b in data["response"]["docs"]:
        author = b.get("creator", "")
        records.append(record(b["title"], ", ".join(author) if isinstance(author, list) else author,
                              "https://archive.org/details/"+quote(b["identifier"], safe="")))
    return records


providers = {
    "Open Library": ("https://openlibrary.org/search.json", lambda q: {"q": q, "limit": 10,
                     "fields": "key,title,author_name"}, open_library),
    "Project Gutenberg": ("https://gutendex.com/books/", lambda q: {"search": q}, gutenberg),
    "Google Books": ("https://www.googleapis.com/books/v1/volumes", lambda q: {"q": q, "maxResults": 10}, google),
    "Internet Archive": ("https://archive.org/advancedsearch.php", lambda q: {
        "q": 'mediatype:texts AND "' + re.sub(r'[^\w\s-]', ' ', q) + '"',
        "output": "json", "rows": 10, "fl[]": ["title","creator","identifier"]}, archive),
}


async def lookup(client, source, q):
    key = source, q.casefold()
    cached = cache.get(key)
    if cached and cached[0] > time.monotonic():
        return {**cached[1], "cached": True}
    url, params, parse = providers[source]
    result = {"source": source, "checked_at": datetime.now(timezone.utc).isoformat(),
              "cached": False, "records": []}
    try:
        async with asyncio.timeout(6), capacity:
            async with client.stream("GET", url, params=params(q)) as response:
                response.raise_for_status()
                body = bytearray()
                async for chunk in response.aiter_bytes(32768):
                    body.extend(chunk)
                    if len(body) > 1_000_000:
                        raise ValueError("Response too large")
            result.update(status="ok", records=parse(json.loads(body)))
        cache[key] = time.monotonic()+300, result
        cache.move_to_end(key)
        if len(cache) > 512:
            cache.popitem(last=False)
    except (TimeoutError, httpx.TimeoutException):
        result["status"] = "timeout"
    except httpx.HTTPStatusError as err:
        result["status"] = "rate limited" if err.response.status_code == 429 else "unavailable"
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        result["status"] = "unavailable"
    return result


@router.get("/api/search/unified")
async def unified(q: str = Query(min_length=1, max_length=160), db: Session = Depends(get_db)):
    q = q.strip()
    if not q:
        raise HTTPException(422, "Enter a title, author, ISBN or subject.")
    physical = search_books_in_db(db, q)
    async with httpx.AsyncClient(timeout=4, follow_redirects=False,
                                 headers={"User-Agent": "LibraVoice-PVPSIT/2.0"}) as client:
        sources = await asyncio.gather(*(lookup(client, name, q) for name in providers))
    return {"physical": physical, "sources": sources}
