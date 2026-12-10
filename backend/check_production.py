"""Read-only preflight for the Render service. Does not start the app or send email."""
import os
import sys
import argparse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Verified Vercel production origin")
    origin = parser.parse_args().origin.rstrip("/")
    # Scope production settings to this process while the service remains in provisioning.
    os.environ["APP_ENV"] = "production"
    phase = "database configuration"
    try:
        from sqlalchemy import inspect, text
        from database import Base, engine
        from settings import validate_config
        import models  # register ORM tables
        import insights  # register analytics tables
        import workspace  # register student workspace tables

        phase = "public origin, callback and administrator hash"
        if os.getenv("CORS_ORIGINS", "").strip() != origin:
            raise ValueError()
        validate_config([origin])
        if os.getenv("STUDENT_ACTIVATION_REDIRECT") != origin + "/student/activate":
            raise ValueError()
        phase = "institutional configuration and invitation hold"
        if (os.getenv("SUPABASE_URL") != "https://sqcecsrcxmjyqdrsgbpm.supabase.co"
                or not all(os.getenv(key, "").strip() for key in
                           ("SUPABASE_PUBLISHABLE_KEY", "SUPABASE_SERVICE_ROLE_KEY"))
                or os.getenv("STUDENT_INVITATIONS_ENABLED", "false").strip().lower() != "false"):
            raise ValueError()
        phase = "PostgreSQL TLS connection and private schema"
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            if connection.scalar(text("SELECT current_schema()")) != "libravoice_private":
                raise ValueError()
            phase = "migrated tables"
            tables = set(inspect(connection).get_table_names(schema="libravoice_private"))
            if {table.name for table in Base.metadata.tables.values()} - tables:
                raise ValueError()
            phase = "catalogue read permissions"
            print("Catalogue titles:", connection.scalar(text("SELECT count(*) FROM books")))
        print("Production configuration and read-only database checks passed.")
        return 0
    except Exception:
        print("Preflight failed during " + phase + ".", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
