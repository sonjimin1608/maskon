-- MaskOn Supabase schema.
-- Run this in Supabase Dashboard > SQL Editor for a fresh project.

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

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  username text not null unique,
  display_name text not null default '',
  email text not null default '',
  bio text not null default '',
  profile_image_url text not null default '',
  followers integer not null default 0,
  following integer not null default 0,
  post_count integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint profiles_username_length check (char_length(username) >= 3),
  constraint profiles_username_format check (username ~ '^[A-Za-z0-9._]+$')
);

drop trigger if exists set_profiles_updated_at on public.profiles;
create trigger set_profiles_updated_at
before update on public.profiles
for each row execute function public.set_updated_at();

create table if not exists public.active_fixed_masks (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  mask_id text unique not null,
  name text not null default '가입 마스크',
  bundle_storage_prefix text not null,
  source_image_storage_path text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

drop trigger if exists set_active_fixed_masks_updated_at on public.active_fixed_masks;
create trigger set_active_fixed_masks_updated_at
before update on public.active_fixed_masks
for each row execute function public.set_updated_at();

-- Legacy active_fixed_masks stays user-level; identity tables below are the per-handle layer.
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

create table if not exists public.front_mask_generation_jobs (
  job_id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  identity_id uuid references public.mask_identities(identity_id) on delete cascade,
  identity_handle text,
  client_request_id text not null,
  status text not null default 'queued',
  prompt text not null,
  model text not null default 'gpt-image-2',
  quality text not null default 'medium',
  image_size text not null default '1024x1024',
  output_format text not null default 'png',
  image_storage_path text not null default '',
  error_message text not null default '',
  upstream_status integer,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  started_at timestamptz,
  completed_at timestamptz,
  constraint front_mask_generation_jobs_status_check
    check (status in ('queued', 'running', 'succeeded', 'failed')),
  constraint front_mask_generation_jobs_request_unique
    unique (user_id, client_request_id),
  constraint front_mask_generation_jobs_identity_owner_fk
    foreign key (identity_id, user_id)
    references public.mask_identities(identity_id, owner_user_id)
    on delete cascade
);

drop trigger if exists set_front_mask_generation_jobs_updated_at on public.front_mask_generation_jobs;
create trigger set_front_mask_generation_jobs_updated_at
before update on public.front_mask_generation_jobs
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

-- Public identity profile surface for account-like identities.
create or replace view public.mask_identity_profiles as
select
  identity_id,
  handle,
  display_name,
  profile_image_url,
  created_at,
  updated_at,
  owner_user_id
from public.mask_identities;

create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  insert into public.profiles (
    id,
    username,
    display_name,
    email,
    bio,
    profile_image_url
  )
  values (
    new.id,
    lower(coalesce(new.raw_user_meta_data ->> 'username', split_part(new.email, '@', 1))),
    coalesce(new.raw_user_meta_data ->> 'display_name', ''),
    coalesce(new.email, ''),
    coalesce(new.raw_user_meta_data ->> 'bio', ''),
    coalesce(new.raw_user_meta_data ->> 'profile_image_url', '')
  )
  on conflict (id) do update
    set username = excluded.username,
        display_name = excluded.display_name,
        email = excluded.email,
        bio = excluded.bio,
        profile_image_url = excluded.profile_image_url;

  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
after insert on auth.users
for each row execute function public.handle_new_user();

create table if not exists public.posts (
  post_id text primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  author_identity_id uuid references public.mask_identities(identity_id) on delete set null,
  author_handle text not null default '',
  username text not null default '',
  user_profile_url text not null default '',
  image_url text not null,
  post_thumbnail_url text not null default '',
  media_type text not null default 'image' check (media_type in ('image', 'video')),
  caption text not null default '',
  likes text[] not null default '{}',
  like_count integer not null default 0,
  comment_count integer not null default 0,
  location text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.posts
add column if not exists media_type text not null default 'image';

alter table public.posts
add column if not exists post_thumbnail_url text not null default '';

alter table public.posts
add column if not exists author_identity_id uuid references public.mask_identities(identity_id) on delete set null;

alter table public.posts
add column if not exists author_handle text not null default '';

do $$
begin
  if not exists (
    select 1
    from pg_constraint
    where conname = 'posts_media_type_check'
      and conrelid = 'public.posts'::regclass
  ) then
    alter table public.posts
    add constraint posts_media_type_check
    check (media_type in ('image', 'video'));
  end if;
end;
$$;

drop trigger if exists set_posts_updated_at on public.posts;
create trigger set_posts_updated_at
before update on public.posts
for each row execute function public.set_updated_at();

create or replace function public.sync_post_like_count()
returns trigger
language plpgsql
as $$
begin
  new.like_count = coalesce(array_length(new.likes, 1), 0);
  return new;
end;
$$;

drop trigger if exists sync_post_like_count on public.posts;
create trigger sync_post_like_count
before insert or update of likes on public.posts
for each row execute function public.sync_post_like_count();

create or replace function public.sync_profile_post_count()
returns trigger
language plpgsql
as $$
begin
  if tg_op = 'INSERT' then
    update public.profiles
      set post_count = post_count + 1
      where id = new.user_id;
    return new;
  end if;

  if tg_op = 'DELETE' then
    update public.profiles
      set post_count = greatest(post_count - 1, 0)
      where id = old.user_id;
    return old;
  end if;

  return null;
end;
$$;

drop trigger if exists sync_profile_post_count_insert on public.posts;
create trigger sync_profile_post_count_insert
after insert on public.posts
for each row execute function public.sync_profile_post_count();

drop trigger if exists sync_profile_post_count_delete on public.posts;
create trigger sync_profile_post_count_delete
after delete on public.posts
for each row execute function public.sync_profile_post_count();

create table if not exists public.comments (
  comment_id text primary key,
  post_id text not null references public.posts(post_id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  author_identity_id uuid references public.mask_identities(identity_id) on delete set null,
  author_handle text not null default '',
  username text not null default '',
  user_profile_url text not null default '',
  text text not null,
  likes text[] not null default '{}',
  created_at timestamptz not null default now()
);

alter table public.comments
add column if not exists author_identity_id uuid references public.mask_identities(identity_id) on delete set null;

alter table public.comments
add column if not exists author_handle text not null default '';

create or replace function public.sync_post_comment_count()
returns trigger
language plpgsql
as $$
begin
  if tg_op = 'INSERT' then
    update public.posts
      set comment_count = comment_count + 1
      where post_id = new.post_id;
    return new;
  end if;

  if tg_op = 'DELETE' then
    update public.posts
      set comment_count = greatest(comment_count - 1, 0)
      where post_id = old.post_id;
    return old;
  end if;

  return null;
end;
$$;

drop trigger if exists sync_post_comment_count_insert on public.comments;
create trigger sync_post_comment_count_insert
after insert on public.comments
for each row execute function public.sync_post_comment_count();

drop trigger if exists sync_post_comment_count_delete on public.comments;
create trigger sync_post_comment_count_delete
after delete on public.comments
for each row execute function public.sync_post_comment_count();

create table if not exists public.follows (
  follower_id uuid not null references public.profiles(id) on delete cascade,
  following_id uuid not null references public.profiles(id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (follower_id, following_id),
  constraint follows_no_self_follow check (follower_id <> following_id)
);

create table if not exists public.identity_follows (
  follower_id uuid not null references public.profiles(id) on delete cascade,
  follower_identity_id uuid not null references public.mask_identities(identity_id) on delete cascade,
  following_owner_user_id uuid not null references public.profiles(id) on delete cascade,
  following_identity_id uuid not null references public.mask_identities(identity_id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (follower_identity_id, following_identity_id),
  constraint identity_follows_follower_identity_owner_fk
    foreign key (follower_identity_id, follower_id)
    references public.mask_identities(identity_id, owner_user_id)
    on delete cascade,
  constraint identity_follows_following_identity_owner_fk
    foreign key (following_identity_id, following_owner_user_id)
    references public.mask_identities(identity_id, owner_user_id)
    on delete cascade,
  constraint identity_follows_no_self_follow check (follower_id <> following_owner_user_id)
);

create or replace function public.sync_follow_counts()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  if tg_op = 'INSERT' then
    update public.profiles
      set following = following + 1
      where id = new.follower_id;
    update public.profiles
      set followers = followers + 1
      where id = new.following_id;
    return new;
  end if;

  if tg_op = 'DELETE' then
    update public.profiles
      set following = greatest(following - 1, 0)
      where id = old.follower_id;
    update public.profiles
      set followers = greatest(followers - 1, 0)
      where id = old.following_id;
    return old;
  end if;

  return null;
end;
$$;

drop trigger if exists sync_follow_counts_insert on public.follows;
create trigger sync_follow_counts_insert
after insert on public.follows
for each row execute function public.sync_follow_counts();

drop trigger if exists sync_follow_counts_delete on public.follows;
create trigger sync_follow_counts_delete
after delete on public.follows
for each row execute function public.sync_follow_counts();

create or replace function public.follow_user(
  current_user_id uuid,
  target_user_id uuid
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  affected_count integer;
begin
  if current_user_id is null
      or target_user_id is null
      or auth.uid() is null
      or auth.uid() <> current_user_id then
    raise exception 'not allowed' using errcode = '42501';
  end if;

  if current_user_id = target_user_id then
    return false;
  end if;

  insert into public.follows (
    follower_id,
    following_id
  )
  values (
    current_user_id,
    target_user_id
  )
  on conflict (follower_id, following_id) do nothing;

  get diagnostics affected_count = row_count;
  return affected_count = 1;
end;
$$;

create or replace function public.unfollow_user(
  current_user_id uuid,
  target_user_id uuid
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
  affected_count integer;
begin
  if current_user_id is null
      or target_user_id is null
      or auth.uid() is null
      or auth.uid() <> current_user_id then
    raise exception 'not allowed' using errcode = '42501';
  end if;

  if current_user_id = target_user_id then
    return false;
  end if;

  delete from public.follows
  where follower_id = current_user_id
    and following_id = target_user_id;

  get diagnostics affected_count = row_count;
  return affected_count = 1;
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

create table if not exists public.notifications (
  notification_id text primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  user_identity_id uuid references public.mask_identities(identity_id) on delete cascade,
  type text not null check (type in ('like', 'comment', 'follow')),
  from_user_id uuid not null references public.profiles(id) on delete cascade,
  from_identity_id uuid references public.mask_identities(identity_id) on delete set null,
  from_identity_handle text not null default '',
  from_username text not null default '',
  from_user_profile_url text not null default '',
  post_id text references public.posts(post_id) on delete cascade,
  post_image_url text,
  comment_text text,
  read boolean not null default false,
  created_at timestamptz not null default now()
);

alter table public.notifications
add column if not exists user_identity_id uuid references public.mask_identities(identity_id) on delete cascade;

alter table public.notifications
add column if not exists from_identity_id uuid references public.mask_identities(identity_id) on delete set null;

alter table public.notifications
add column if not exists from_identity_handle text not null default '';

create table if not exists public.post_reports (
  report_id uuid primary key default gen_random_uuid(),
  post_id text not null references public.posts(post_id) on delete cascade,
  reporter_id uuid not null references public.profiles(id) on delete cascade,
  reason text not null default 'inappropriate',
  created_at timestamptz not null default now(),
  unique (post_id, reporter_id)
);

create index if not exists posts_created_at_idx on public.posts(created_at desc);
create index if not exists posts_user_id_idx on public.posts(user_id);
create index if not exists comments_post_id_created_at_idx on public.comments(post_id, created_at);
create index if not exists comments_author_identity_id_idx on public.comments(author_identity_id);
create index if not exists notifications_user_id_created_at_idx on public.notifications(user_id, created_at desc);
create index if not exists notifications_user_identity_created_at_idx on public.notifications(user_identity_id, created_at desc);
create index if not exists follows_following_id_idx on public.follows(following_id);
create index if not exists identity_follows_follower_id_idx on public.identity_follows(follower_id);
create index if not exists identity_follows_follower_identity_id_idx on public.identity_follows(follower_identity_id);
create index if not exists identity_follows_following_owner_user_id_idx on public.identity_follows(following_owner_user_id);
create index if not exists post_reports_post_id_idx on public.post_reports(post_id);
create index if not exists profiles_username_idx on public.profiles(username);
create index if not exists posts_author_identity_id_idx on public.posts(author_identity_id);
create index if not exists mask_identities_owner_user_id_idx on public.mask_identities(owner_user_id);
create index if not exists identity_fixed_masks_mask_id_idx on public.identity_fixed_masks(mask_id);
create index if not exists front_mask_generation_jobs_user_status_idx
  on public.front_mask_generation_jobs(user_id, status, created_at desc);
create index if not exists front_mask_generation_jobs_identity_idx
  on public.front_mask_generation_jobs(identity_id);
create index if not exists active_mask_identities_identity_id_idx on public.active_mask_identities(identity_id);

-- Storage buckets used by profile and post image uploads.
insert into storage.buckets (
  id,
  name,
  public,
  file_size_limit,
  allowed_mime_types
)
values
  (
    'profile-images',
    'profile-images',
    true,
    5242880,
    array['image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/heic']
  ),
  (
    'post-images',
    'post-images',
    true,
    104857600,
    array[
      'image/jpeg',
      'image/png',
      'image/webp',
      'image/gif',
      'image/heic',
      'video/mp4',
      'video/quicktime',
      'video/x-m4v',
      'video/webm'
    ]
  ),
  (
    'mask-bundles',
    'mask-bundles',
    false,
    33554432,
    array['application/json', 'image/jpeg', 'image/png', 'application/octet-stream']
  )
on conflict (id) do update
  set public = excluded.public,
      file_size_limit = excluded.file_size_limit,
      allowed_mime_types = excluded.allowed_mime_types;

alter table public.profiles enable row level security;
alter table public.active_fixed_masks enable row level security;
alter table public.mask_identities enable row level security;
alter table public.identity_fixed_masks enable row level security;
alter table public.front_mask_generation_jobs enable row level security;
alter table public.active_mask_identities enable row level security;
alter table public.posts enable row level security;
alter table public.comments enable row level security;
alter table public.follows enable row level security;
alter table public.identity_follows enable row level security;
alter table public.notifications enable row level security;
alter table public.post_reports enable row level security;

drop policy if exists "Profiles are readable by everyone" on public.profiles;
create policy "Profiles are readable by everyone"
on public.profiles for select
using (true);

drop policy if exists "Users can insert their own profile" on public.profiles;
create policy "Users can insert their own profile"
on public.profiles for insert
with check (auth.uid() = id);

drop policy if exists "Users can update their own profile" on public.profiles;
create policy "Users can update their own profile"
on public.profiles for update
using (auth.uid() = id)
with check (auth.uid() = id);

drop policy if exists "Users can read their active fixed mask" on public.active_fixed_masks;
create policy "Users can read their active fixed mask"
on public.active_fixed_masks for select
using (auth.uid() = user_id);

drop policy if exists "Users can insert their active fixed mask" on public.active_fixed_masks;
create policy "Users can insert their active fixed mask"
on public.active_fixed_masks for insert
with check (auth.uid() = user_id);

drop policy if exists "Users can update their active fixed mask" on public.active_fixed_masks;
create policy "Users can update their active fixed mask"
on public.active_fixed_masks for update
using (auth.uid() = user_id)
with check (auth.uid() = user_id);

drop policy if exists "Users can delete their active fixed mask" on public.active_fixed_masks;
create policy "Users can delete their active fixed mask"
on public.active_fixed_masks for delete
using (auth.uid() = user_id);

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

drop policy if exists "Users can read their front mask generation jobs" on public.front_mask_generation_jobs;
create policy "Users can read their front mask generation jobs"
on public.front_mask_generation_jobs for select
using (auth.uid() = user_id);

drop policy if exists "Users can insert their front mask generation jobs" on public.front_mask_generation_jobs;
create policy "Users can insert their front mask generation jobs"
on public.front_mask_generation_jobs for insert
with check (auth.uid() = user_id);

drop policy if exists "Users can update their front mask generation jobs" on public.front_mask_generation_jobs;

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

drop policy if exists "Posts are readable by everyone" on public.posts;
create policy "Posts are readable by everyone"
on public.posts for select
using (true);

drop policy if exists "Users can create their own posts" on public.posts;
create policy "Users can create their own posts"
on public.posts for insert
with check (auth.uid() = user_id);

drop policy if exists "Post owners can update posts" on public.posts;
create policy "Post owners can update posts"
on public.posts for update
using (auth.uid() = user_id)
with check (auth.uid() = user_id);

drop policy if exists "Authenticated users can update post likes" on public.posts;
create policy "Authenticated users can update post likes"
on public.posts for update
using (auth.role() = 'authenticated')
with check (auth.role() = 'authenticated');

drop policy if exists "Post owners can delete posts" on public.posts;
create policy "Post owners can delete posts"
on public.posts for delete
using (auth.uid() = user_id);

drop policy if exists "Comments are readable by everyone" on public.comments;
create policy "Comments are readable by everyone"
on public.comments for select
using (true);

drop policy if exists "Authenticated users can create comments" on public.comments;
create policy "Authenticated users can create comments"
on public.comments for insert
with check (auth.uid() = user_id);

drop policy if exists "Comment owners can delete comments" on public.comments;
create policy "Comment owners can delete comments"
on public.comments for delete
using (auth.uid() = user_id);

drop policy if exists "Follows are readable by everyone" on public.follows;
create policy "Follows are readable by everyone"
on public.follows for select
using (true);

drop policy if exists "Users can follow as themselves" on public.follows;
create policy "Users can follow as themselves"
on public.follows for insert
with check (auth.uid() = follower_id);

drop policy if exists "Users can unfollow as themselves" on public.follows;
create policy "Users can unfollow as themselves"
on public.follows for delete
using (auth.uid() = follower_id);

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

drop policy if exists "Users can read their notifications" on public.notifications;
create policy "Users can read their notifications"
on public.notifications for select
using (auth.uid() = user_id);

drop policy if exists "Authenticated users can create notifications" on public.notifications;
create policy "Authenticated users can create notifications"
on public.notifications for insert
with check (auth.role() = 'authenticated');

drop policy if exists "Users can update their notifications" on public.notifications;
create policy "Users can update their notifications"
on public.notifications for update
using (auth.uid() = user_id)
with check (auth.uid() = user_id);

drop policy if exists "Users can report posts as themselves" on public.post_reports;
create policy "Users can report posts as themselves"
on public.post_reports for insert
with check (auth.uid() = reporter_id);

drop policy if exists "Profile images are publicly readable" on storage.objects;
create policy "Profile images are publicly readable"
on storage.objects for select
using (bucket_id = 'profile-images');

drop policy if exists "Post images are publicly readable" on storage.objects;
create policy "Post images are publicly readable"
on storage.objects for select
using (bucket_id = 'post-images');

drop policy if exists "Users can upload their own profile images" on storage.objects;
create policy "Users can upload their own profile images"
on storage.objects for insert
with check (
  bucket_id = 'profile-images'
  and auth.role() = 'authenticated'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can upload their own post images" on storage.objects;
create policy "Users can upload their own post images"
on storage.objects for insert
with check (
  bucket_id = 'post-images'
  and auth.role() = 'authenticated'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can read their own mask bundles" on storage.objects;
create policy "Users can read their own mask bundles"
on storage.objects for select
using (
  bucket_id = 'mask-bundles'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can upload their own mask bundles" on storage.objects;
create policy "Users can upload their own mask bundles"
on storage.objects for insert
with check (
  bucket_id = 'mask-bundles'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can update their own profile images" on storage.objects;
create policy "Users can update their own profile images"
on storage.objects for update
using (
  bucket_id = 'profile-images'
  and auth.role() = 'authenticated'
  and (storage.foldername(name))[1] = auth.uid()::text
)
with check (
  bucket_id = 'profile-images'
  and auth.role() = 'authenticated'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can update their own post images" on storage.objects;
create policy "Users can update their own post images"
on storage.objects for update
using (
  bucket_id = 'post-images'
  and auth.role() = 'authenticated'
  and (storage.foldername(name))[1] = auth.uid()::text
)
with check (
  bucket_id = 'post-images'
  and auth.role() = 'authenticated'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can update their own mask bundles" on storage.objects;
create policy "Users can update their own mask bundles"
on storage.objects for update
using (
  bucket_id = 'mask-bundles'
  and (storage.foldername(name))[1] = auth.uid()::text
)
with check (
  bucket_id = 'mask-bundles'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can delete their own profile images" on storage.objects;
create policy "Users can delete their own profile images"
on storage.objects for delete
using (
  bucket_id = 'profile-images'
  and auth.role() = 'authenticated'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can delete their own post images" on storage.objects;
create policy "Users can delete their own post images"
on storage.objects for delete
using (
  bucket_id = 'post-images'
  and auth.role() = 'authenticated'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users can delete their own mask bundles" on storage.objects;
create policy "Users can delete their own mask bundles"
on storage.objects for delete
using (
  bucket_id = 'mask-bundles'
  and (storage.foldername(name))[1] = auth.uid()::text
);
