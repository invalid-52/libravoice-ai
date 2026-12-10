create table libravoice_private.suggestion_events (
    id serial primary key,
    suggestion_id integer not null references libravoice_private.book_suggestions(id),
    status varchar(24) not null,
    note text,
    occurred_at timestamptz not null default now()
);
create index suggestion_events_parent on libravoice_private.suggestion_events(suggestion_id,id);
alter table libravoice_private.suggestion_events enable row level security;
revoke all on libravoice_private.suggestion_events from public, anon, authenticated;
