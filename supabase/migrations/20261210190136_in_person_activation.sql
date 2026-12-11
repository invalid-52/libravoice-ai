create table libravoice_private.in_person_activation (
 registration_number text primary key references libravoice_private.roster(registration_number),
 token_digest text unique, expires_at timestamptz, issued_at timestamptz not null default now(),
 activated_at timestamptz,
 check ((token_digest is null) = (expires_at is null))
);
alter table libravoice_private.in_person_activation enable row level security;
revoke all on libravoice_private.in_person_activation from public, anon, authenticated;
