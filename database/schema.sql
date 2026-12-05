-- KeevGO Supabase Schema: User Profiles, Per-User Feature Controls & Daily Quotas

create table if not exists public.user_profiles (
    id uuid primary key references auth.users(id) on delete cascade,
    email text not null default '',
    full_name text not null default '',
    avatar_url text not null default '',
    last_login_at timestamptz not null default now(),
    created_at timestamptz not null default now()
);

create table if not exists public.user_controls (
    user_id uuid primary key references auth.users(id) on delete cascade,
    status text not null default 'active' check (status in ('active', 'suspended', 'banned')),
    ban_reason text not null default '',
    banned_until timestamptz null,
    plan_tier text not null default 'pro' check (plan_tier in ('free', 'pro', 'enterprise', 'custom')),
    max_devices integer not null default 10,
    daily_task_limit integer not null default 500,
    daily_agent_runs_limit integer not null default 50,
    allow_gateway boolean not null default true,
    allow_add_device boolean not null default true,
    allow_screen_mirror boolean not null default true,
    allow_remote_input boolean not null default true,
    allow_hardware_inspector boolean not null default true,
    allow_hardware_control boolean not null default true,
    allow_agent_studio boolean not null default true,
    allow_terminal boolean not null default true,
    allow_ai_browser boolean not null default true,
    allow_model_download boolean not null default true,
    force_logout_before timestamptz null,
    updated_at timestamptz not null default now()
);

create table if not exists public.user_usage_daily (
    user_id uuid not null references auth.users(id) on delete cascade,
    usage_date date not null default current_date,
    tasks_count integer not null default 0,
    agent_runs_count integer not null default 0,
    primary key (user_id, usage_date)
);

alter table public.user_profiles enable row level security;
alter table public.user_controls enable row level security;
alter table public.user_usage_daily enable row level security;

drop policy if exists "Users can view own profile" on public.user_profiles;
create policy "Users can view own profile"
    on public.user_profiles for select
    using (auth.uid() = id);

drop policy if exists "Users can view own controls" on public.user_controls;
create policy "Users can view own controls"
    on public.user_controls for select
    using (auth.uid() = user_id);

drop policy if exists "Users can view own usage" on public.user_usage_daily;
create policy "Users can view own usage"
    on public.user_usage_daily for select
    using (auth.uid() = user_id);

create or replace function public.handle_keevgo_new_user()
returns trigger
language plpgsql
security definer set search_path = public
as $$
begin
    insert into public.user_profiles (id, email, full_name, avatar_url)
    values (
        new.id,
        coalesce(new.email, ''),
        coalesce(new.raw_user_meta_data->>'full_name', new.raw_user_meta_data->>'name', ''),
        coalesce(new.raw_user_meta_data->>'avatar_url', new.raw_user_meta_data->>'picture', '')
    )
    on conflict (id) do update
        set email = excluded.email,
            full_name = excluded.full_name,
            avatar_url = excluded.avatar_url,
            last_login_at = now();

    insert into public.user_controls (user_id)
    values (new.id)
    on conflict (user_id) do nothing;

    return new;
end;
$$;

drop trigger if exists on_auth_user_created_keevgo on auth.users;
create trigger on_auth_user_created_keevgo
    after insert on auth.users
    for each row execute procedure public.handle_keevgo_new_user();

-- Global VPS / Command-Mode Join Tokens & Persistent Device Registry
create table if not exists public.join_tokens (
    code text primary key,
    owner_user_id uuid null references auth.users(id) on delete cascade,
    channel_id text not null,
    relay_url text not null default '',
    channel_secret text not null default '',
    expires_at timestamptz not null,
    max_uses integer not null default 10,
    uses_count integer not null default 0,
    created_at timestamptz not null default now()
);

create table if not exists public.devices (
    device_id text primary key,
    owner_user_id uuid null references auth.users(id) on delete cascade,
    hostname text not null default '',
    os text not null default '',
    arch text not null default '',
    gpu_summary text not null default '',
    device_token_hash text not null default '',
    consent_granted boolean not null default true,
    permanent_access boolean not null default false,
    status text not null default 'online',
    last_seen timestamptz not null default now(),
    created_at timestamptz not null default now()
);

alter table public.join_tokens enable row level security;
alter table public.devices enable row level security;

drop policy if exists "Users view own devices" on public.devices;
create policy "Users view own devices"
    on public.devices for select
    using (auth.uid() = owner_user_id);
