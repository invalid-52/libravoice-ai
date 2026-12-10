"""Use Groq to interpret a catalogue question. Librarian answers come from inventory."""
import json
import os
import httpx

from library_service import search_books_in_db


async def catalogue_answer(question, db):
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        return None
    model = os.getenv("GROQ_MODEL") or "llama-3.3-70b-versatile"
    instruction = (
        'Return JSON with a single "query" string. For an English or Telugu physical '
        'book lookup, extract the shortest catalogue title, author, ISBN or subject '
        'in English. For conversation, follow-ups without a title, reservations, '
        'account requests and other actions return an empty string.'
    )
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            result = await client.post("https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": model, "temperature": 0, "max_completion_tokens": 100,
                      "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": instruction},
                                   {"role": "user", "content": question}]})
            result.raise_for_status()
            query = json.loads(result.json()["choices"][0]["message"]["content"])["query"]
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return None
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 160 or any(c in query for c in "%_"):
        return None
    books = search_books_in_db(db, query)
    if not books:
        return f'No physical catalogue matches for “{query}”. Try another title, author or ISBN.', model
    lines = [f'{b["title"]} by {b["author"]} — {b["available_copies"]} of {b["total_copies"]} '
             f'copies available. {b["branch"]}, {b["shelf_location"]}.' for b in books[:5]]
    return "\n".join(lines), model
