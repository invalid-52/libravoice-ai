create table libravoice_private.loans (
    reservation_id integer primary key references libravoice_private.demo_reservations(id),
    issued_at timestamptz not null,
    due_at timestamptz not null check (due_at > issued_at),
    returned_at timestamptz check (returned_at >= issued_at)
);
alter table libravoice_private.loans enable row level security;
revoke all on libravoice_private.loans from public, anon, authenticated;
