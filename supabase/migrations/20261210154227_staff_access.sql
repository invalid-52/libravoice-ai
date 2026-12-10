create table libravoice_private.staff_access (
    auth_user_id uuid primary key references auth.users(id) on delete cascade,
    role text not null check (role = 'librarian'),
    active boolean not null default true
);
alter table libravoice_private.staff_access enable row level security;
revoke all on libravoice_private.staff_access from public, anon, authenticated;
