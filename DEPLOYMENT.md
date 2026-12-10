# Deploying LibraVoice

The Vercel frontend calls a persistent FastAPI service. The backend uses Supabase PostgreSQL in production. Browser voice and Exotel telephone sessions use WebSockets on the backend.

## Database and student onboarding

Apply the SQL files in `supabase/migrations` in filename order. Private records live in `libravoice_private`. The anonymous and authenticated Data API roles have no direct table access. The backend checks ownership, active status and the authenticated session before returning student data. The server needs a trusted database connection with access to the application schema and the identity fields used by its institutional session check.

Use `python backend/roster.py PATH` to preview a private PDF or CSV. The CSV headers are `academic_year,registration_number,full_name,email`. Staff can also preview the roster in Student accounts. Import only validated rows. Importing a roster does not send email.

Disable public signups in Supabase Auth. Configure SMTP, the production site URL, and the allowed redirect ending in `/student/activate`. Invite verified roster addresses through Supabase Auth with that redirect. The email invitation opens a form where the student sets their own password. Password recovery uses the same redirect. Verify with a dedicated test identity before sending classroom invitations. Use independent administrator credentials.

## Backend

The Render Blueprint uses a free Docker web service. Set `LIBRAVOICE_PRODUCTION_DATABASE_URL` to the dedicated Supabase direct or session-pooler PostgreSQL URL. TLS certificate and hostname verification are required. Set `PGSSLROOTCERT` to the trusted Supabase CA file when the host trust store does not include it. Staging uses `LIBRAVOICE_STAGING_DATABASE_URL`. Set `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `ADMIN_PASSWORD_HASH` and exact HTTPS `CORS_ORIGINS` through deployment settings. Run one backend worker for the existing in-memory sessions. A backend restart requires users to sign in again.

Optional provider credentials belong on the backend. Groq interprets book searches when `GROQ_API_KEY` is configured. Set `GROQ_MODEL` to a supported model. Gemini text and voice use the existing Gemini variables. Exotel requires separate WebSocket credentials. A sleeping service can delay the start of a telephone call.

## Frontend and acceptance

Use the repository root and the build settings in `vercel.json`. Set `VITE_API_BASE_URL` to the actual HTTPS backend origin, plus `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` for account activation. Build a preview. Test cookie-based sign-in, including browsers that restrict cross-site cookies, before promoting to production. Deploy frontend and backend under the same site when necessary.

Check `/health` for a connected PostgreSQL database. Use dedicated test accounts for activation, student isolation, reservations, suggestions and staff review. Test the real microphone and a telephone call independently of the simulation suite. Only switch the Exotel applet after verifying handset audio and persisted transcripts.

