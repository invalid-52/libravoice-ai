alter table libravoice_private.roster
    add column auth_user_id uuid unique references auth.users(id) on delete set null;
