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

create table if not exists public.identity_follows (
  follower_id uuid not null references public.profiles(id) on delete cascade,
  follower_identity_id uuid references public.mask_identities(identity_id) on delete cascade,
  following_owner_user_id uuid not null references public.profiles(id) on delete cascade,
  following_identity_id uuid not null references public.mask_identities(identity_id) on delete cascade,
  created_at timestamptz not null default now(),
  constraint identity_follows_identity_owner_fk
    foreign key (following_identity_id, following_owner_user_id)
    references public.mask_identities(identity_id, owner_user_id)
    on delete cascade,
  constraint identity_follows_no_self_follow check (follower_id <> following_owner_user_id)
);

create or replace view public.mask_identity_profiles as
select
  identity_id,
  owner_user_id,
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

alter table public.comments
add column if not exists author_identity_id uuid references public.mask_identities(identity_id) on delete set null;

alter table public.comments
add column if not exists author_handle text not null default '';

alter table public.notifications
add column if not exists user_identity_id uuid references public.mask_identities(identity_id) on delete cascade;

alter table public.notifications
add column if not exists from_identity_id uuid references public.mask_identities(identity_id) on delete set null;

alter table public.notifications
add column if not exists from_identity_handle text not null default '';

alter table public.identity_follows
add column if not exists follower_identity_id uuid references public.mask_identities(identity_id) on delete cascade;

update public.identity_follows
set follower_identity_id = (
  select identity_id
  from public.mask_identities
  where owner_user_id = identity_follows.follower_id
    and role = 'primary'
  order by slot_index
  limit 1
)
where identity_follows.follower_identity_id is null;

delete from public.identity_follows
where follower_identity_id is null;

alter table public.identity_follows
alter column follower_identity_id set not null;

alter table public.identity_follows
drop constraint if exists identity_follows_pkey;

drop index if exists public.identity_follows_follower_identity_following_identity_uidx;
create unique index identity_follows_follower_identity_following_identity_uidx
on public.identity_follows(follower_identity_id, following_identity_id);

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'identity_follows_follower_identity_owner_fk'
      and conrelid = 'public.identity_follows'::regclass
  ) then
    alter table public.identity_follows
    add constraint identity_follows_follower_identity_owner_fk
    foreign key (follower_identity_id, follower_id)
    references public.mask_identities(identity_id, owner_user_id)
    on delete cascade;
  end if;
end;
$$;

create or replace function public.follow_identity(
  current_user_id uuid,
  follower_identity_id uuid,
  target_user_id uuid,
  target_identity_id uuid
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  affected_count integer;
  resolved_follower_identity_id uuid;
begin
  if current_user_id is null
      or target_user_id is null
      or target_identity_id is null
      or auth.uid() is null
      or auth.uid() <> current_user_id then
    raise exception 'not allowed' using errcode = '42501';
  end if;

  if current_user_id = target_user_id then
    return false;
  end if;

  resolved_follower_identity_id := follower_identity_id;
  if resolved_follower_identity_id is null then
    select identity_id
      into resolved_follower_identity_id
      from public.mask_identities
      where owner_user_id = current_user_id
        and role = 'primary'
      order by slot_index
      limit 1;
  end if;

  if resolved_follower_identity_id is null then
    raise exception 'follower identity is required' using errcode = '23502';
  end if;

  insert into public.identity_follows (
    follower_id,
    follower_identity_id,
    following_owner_user_id,
    following_identity_id
  )
  values (
    current_user_id,
    resolved_follower_identity_id,
    target_user_id,
    target_identity_id
  )
  on conflict (follower_identity_id, following_identity_id) do nothing;

  get diagnostics affected_count = row_count;

  delete from public.follows
  where follower_id = current_user_id
    and following_id = target_user_id;

  return affected_count = 1;
end;
$$;

create or replace function public.unfollow_identity(
  current_user_id uuid,
  follower_identity_id uuid,
  target_user_id uuid,
  target_identity_id uuid
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  affected_count integer;
  resolved_follower_identity_id uuid;
begin
  if current_user_id is null
      or target_user_id is null
      or target_identity_id is null
      or auth.uid() is null
      or auth.uid() <> current_user_id then
    raise exception 'not allowed' using errcode = '42501';
  end if;

  if current_user_id = target_user_id then
    return false;
  end if;

  resolved_follower_identity_id := follower_identity_id;
  if resolved_follower_identity_id is null then
    select identity_id
      into resolved_follower_identity_id
      from public.mask_identities
      where owner_user_id = current_user_id
        and role = 'primary'
      order by slot_index
      limit 1;
  end if;

  delete from public.identity_follows
  where follower_id = current_user_id
    and follower_identity_id = resolved_follower_identity_id
    and following_owner_user_id = target_user_id
    and following_identity_id = target_identity_id;

  get diagnostics affected_count = row_count;
  return affected_count = 1;
end;
$$;

create index if not exists posts_author_identity_id_idx on public.posts(author_identity_id);
create index if not exists comments_author_identity_id_idx on public.comments(author_identity_id);
create index if not exists notifications_user_identity_created_at_idx on public.notifications(user_identity_id, created_at desc);
create index if not exists mask_identities_owner_user_id_idx on public.mask_identities(owner_user_id);
create index if not exists identity_fixed_masks_mask_id_idx on public.identity_fixed_masks(mask_id);
create index if not exists active_mask_identities_identity_id_idx on public.active_mask_identities(identity_id);
create index if not exists identity_follows_follower_id_idx on public.identity_follows(follower_id);
create index if not exists identity_follows_follower_identity_id_idx on public.identity_follows(follower_identity_id);
create index if not exists identity_follows_following_owner_user_id_idx on public.identity_follows(following_owner_user_id);

alter table public.mask_identities enable row level security;
alter table public.identity_fixed_masks enable row level security;
alter table public.active_mask_identities enable row level security;
alter table public.identity_follows enable row level security;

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

drop policy if exists "Identity follows are readable by everyone" on public.identity_follows;
create policy "Identity follows are readable by everyone"
on public.identity_follows for select
using (true);

drop policy if exists "Users can follow identities as themselves" on public.identity_follows;
create policy "Users can follow identities as themselves"
on public.identity_follows for insert
with check (auth.uid() = follower_id);

drop policy if exists "Users can unfollow identities as themselves" on public.identity_follows;
create policy "Users can unfollow identities as themselves"
on public.identity_follows for delete
using (auth.uid() = follower_id);

grant select on public.mask_identity_profiles to anon, authenticated;

notify pgrst, 'reload schema';

commit;
