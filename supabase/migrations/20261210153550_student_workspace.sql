set local search_path = libravoice_private;
create table bookmarks (
    owner varchar(20) references student_accounts(registration_number),
    book_id integer references books(id) on delete cascade,
    primary key (owner,book_id)
);
create table notifications (
    id serial primary key,
    suggestion_id integer not null references book_suggestions(id),
    message varchar(512) not null,
    unread boolean not null default true
);
create index notifications_suggestion on notifications(suggestion_id);
alter table bookmarks enable row level security;
alter table notifications enable row level security;
revoke all on bookmarks, notifications from public, anon, authenticated;
