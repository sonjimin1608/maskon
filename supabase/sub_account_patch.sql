-- Run in Supabase Dashboard > SQL Editor to enable sub-account identities.

begin;

create extension if not exists pgcrypto;

create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

create table if not exists public.mask_identities (
  identity_id uuid primary key default gen_random_uuid(),
  owner_user_id uuid not null references public.profiles(id) on delete cascade,
  slot_index smallint not null,
  handle text not null unique,
  display_name text not null default '',
  role text not null default 'secondary',
  profile_image_url text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint mask_identities_role_check check (role in ('primary', 'secondary')),
  constraint mask_identities_slot_index_range check (slot_index between 0 and 2),
  constraint mask_identities_owner_slot_unique unique (owner_user_id, slot_index),
  constraint mask_identities_identity_owner_unique unique (identity_id, owner_user_id),
  constraint mask_identities_handle_length check (char_length(handle) between 3 and 30),
  constraint mask_identities_handle_lowercase check (handle = lower(handle)),
  constraint mask_identities_handle_format check (handle ~ '^[a-z0-9_][a-z0-9._]*[a-z0-9_]$')
);

drop trigger if exists set_mask_identities_updated_at on public.mask_identities;
create trigger set_mask_identities_updated_at
before update on public.mask_identities
for each row execute function public.set_updated_at();

create table if not exists public.identity_fixed_masks (
  identity_id uuid primary key references public.mask_identities(identity_id) on delete cascade,
  owner_user_id uuid not null references public.profiles(id) on delete cascade,
  mask_id text unique not null,
  name text not null default 'identity mask',
  bundle_storage_prefix text not null,
  source_image_storage_path text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint identity_fixed_masks_identity_owner_fk
    foreign key (identity_id, owner_user_id)
    references public.mask_identities(identity_id, owner_user_id)
    on delete cascade
);

drop trigger if exists set_identity_fixed_masks_updated_at on public.identity_fixed_masks;
create trigger set_identity_fixed_masks_updated_at
before update on public.identity_fixed_masks
for each row execute function public.set_updated_at();

create table if not exists public.active_mask_identities (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  identity_id uuid not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint active_mask_identities_identity_owner_fk
    foreign key (identity_id, user_id)
    references public.mask_identities(identity_id, owner_user_id)
    on delete cascade
);

drop trigger if exists set_active_mask_identities_updated_at on public.active_mask_identities;
create trigger set_active_mask_identities_updated_at
before update on public.active_mask_identities
for each row execute function public.set_updated_at();

create or replace view public.mask_identity_profiles as
select
  identity_id,
  handle,
  display_name,
  profile_image_url,
  created_at,
  updated_at
from public.mask_identities;

alter table public.posts
add column if not exists author_identity_id uuid references public.mask_identities(identity_id) on delete set null;

alter table public.posts
add column if not exists author_handle text not null default '';

create index if not exists posts_author_identity_id_idx on public.posts(author_identity_id);
create index if not exists mask_identities_owner_user_id_idx on public.mask_identities(owner_user_id);
create index if not exists identity_fixed_masks_mask_id_idx on public.identity_fixed_masks(mask_id);
create index if not exists active_mask_identities_identity_id_idx on public.active_mask_identities(identity_id);

alter table public.mask_identities enable row level security;
alter table public.identity_fixed_masks enable row level security;
alter table public.active_mask_identities enable row level security;

drop policy if exists "Users can read their mask identities" on public.mask_identities;
create policy "Users can read their mask identities"
on public.mask_identities for select
using (auth.uid() = owner_user_id);

drop policy if exists "Users can insert their mask identities" on public.mask_identities;
create policy "Users can insert their mask identities"
on public.mask_identities for insert
with check (auth.uid() = owner_user_id);

drop policy if exists "Users can update their mask identities" on public.mask_identities;
create policy "Users can update their mask identities"
on public.mask_identities for update
using (auth.uid() = owner_user_id)
with check (auth.uid() = owner_user_id);

drop policy if exists "Users can delete their mask identities" on public.mask_identities;
create policy "Users can delete their mask identities"
on public.mask_identities for delete
using (auth.uid() = owner_user_id);

drop policy if exists "Users can read their identity fixed masks" on public.identity_fixed_masks;
create policy "Users can read their identity fixed masks"
on public.identity_fixed_masks for select
using (
  exists (
    select 1
    from public.mask_identities
    where mask_identities.identity_id = identity_fixed_masks.identity_id
      and mask_identities.owner_user_id = auth.uid()
  )
);

drop policy if exists "Users can insert their identity fixed masks" on public.identity_fixed_masks;
create policy "Users can insert their identity fixed masks"
on public.identity_fixed_masks for insert
with check (
  exists (
    select 1
    from public.mask_identities
    where mask_identities.identity_id = identity_fixed_masks.identity_id
      and mask_identities.owner_user_id = auth.uid()
  )
);

drop policy if exists "Users can update their identity fixed masks" on public.identity_fixed_masks;
create policy "Users can update their identity fixed masks"
on public.identity_fixed_masks for update
using (
  exists (
    select 1
    from public.mask_identities
    where mask_identities.identity_id = identity_fixed_masks.identity_id
      and mask_identities.owner_user_id = auth.uid()
  )
)
with check (
  exists (
    select 1
    from public.mask_identities
    where mask_identities.identity_id = identity_fixed_masks.identity_id
      and mask_identities.owner_user_id = auth.uid()
  )
);

drop policy if exists "Users can delete their identity fixed masks" on public.identity_fixed_masks;
create policy "Users can delete their identity fixed masks"
on public.identity_fixed_masks for delete
using (
  exists (
    select 1
    from public.mask_identities
    where mask_identities.identity_id = identity_fixed_masks.identity_id
      and mask_identities.owner_user_id = auth.uid()
  )
);

drop policy if exists "Users can read their active mask identity" on public.active_mask_identities;
create policy "Users can read their active mask identity"
on public.active_mask_identities for select
using (auth.uid() = user_id);

drop policy if exists "Users can insert their active mask identity" on public.active_mask_identities;
create policy "Users can insert their active mask identity"
on public.active_mask_identities for insert
with check (auth.uid() = user_id);

drop policy if exists "Users can update their active mask identity" on public.active_mask_identities;
create policy "Users can update their active mask identity"
on public.active_mask_identities for update
using (auth.uid() = user_id)
with check (auth.uid() = user_id);

drop policy if exists "Users can delete their active mask identity" on public.active_mask_identities;
create policy "Users can delete their active mask identity"
on public.active_mask_identities for delete
using (auth.uid() = user_id);

grant select on public.mask_identity_profiles to anon, authenticated;

notify pgrst, 'reload schema';

commit;
