# LibraVoice implementation status

The workspace has a React/Vite frontend and a FastAPI backend. It supports physical inventory, reservations, student book suggestions, staff review, an individual bookshelf, suggestion notifications, a validated institutional roster import, and text, browser voice and Exotel integrations. The catalogue queries Open Library, Internet Archive, Google Books and Gutendex with independent source status and short-lived caching. Physical lookup can use Groq for query interpretation. Inventory figures come from the database.

The versioned Supabase migrations create a private roster and library schema with RLS and no direct browser table access. The application uses invitation-based Supabase password sign-in for PostgreSQL and its legacy account flow for local SQLite development.

Production acceptance remains open. Pending work includes activating and testing institutional identities, distinct librarian permissions, full acquisition and circulation workflows, additional digital providers, edition matching and file verification, digital reading lists, production deployment and real telephone acceptance. Source records alone do not verify a PDF or EPUB.
