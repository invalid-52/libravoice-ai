create table libravoice_private.suggestion_details (
    suggestion_id integer primary key references libravoice_private.book_suggestions(id),
    category varchar(60) not null,
    fields json not null
);
alter table libravoice_private.suggestion_details enable row level security;
revoke all on libravoice_private.suggestion_details from public, anon, authenticated;
