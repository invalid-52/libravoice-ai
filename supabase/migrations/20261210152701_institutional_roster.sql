create schema if not exists libravoice_private;
revoke all on schema libravoice_private from public, anon, authenticated;
create table libravoice_private.roster (
    registration_number text primary key,
    email text not null unique check (email = lower(email) and email like '%@pvpsit.ac.in'),
    full_name text not null,
    academic_year text not null,
    active boolean not null default true,
    imported_at timestamptz not null default now()
);
alter table libravoice_private.roster enable row level security;
revoke all on libravoice_private.roster from public, anon, authenticated;
