"""Search the institutional catalogue and independent external catalogues."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from database import get_db
from digital_sources import search_sources
from library_service import search_books_in_db

router = APIRouter(tags=["Discovery"])

@router.get("/api/search/unified")
async def unified(q: str = Query(min_length=1, max_length=160), db: Session = Depends(get_db)):
    q = q.strip()
    if not q:
        raise HTTPException(422, "Enter a title, author, ISBN or subject.")
    physical = search_books_in_db(db, q)
    return {"physical":physical, "sources":await search_sources(q)}
