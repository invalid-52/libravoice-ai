create table libravoice_private.reading_entries (
    id serial primary key,
    owner varchar(20) not null references libravoice_private.student_accounts(registration_number),
    url varchar(1024) not null,
    title varchar(400) not null,
    collection varchar(100) not null default 'My reading list',
    status varchar(16) not null default 'Saved' check (status in ('Saved','Reading','Completed')),
    notes varchar(2000) not null default '',
    unique(owner,url)
);
alter table libravoice_private.reading_entries enable row level security;
revoke all on libravoice_private.reading_entries from public, anon, authenticated;
