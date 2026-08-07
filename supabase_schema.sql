-- Run this in Supabase SQL Editor: https://supabase.com/dashboard/project/skomwxodscjehiklotjh/sql/new

-- Sites: one row per website Sarathi knows about
create table if not exists sites (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  base_url text not null,
  created_at timestamptz not null default now()
);

-- Browser Skills: the core unit. One row per (site, capability).
create table if not exists browser_skills (
  id uuid primary key default gen_random_uuid(),
  site_id uuid not null references sites(id) on delete cascade,
  capability text not null,
  is_sensitive boolean not null default false,
  steps jsonb not null,
  version int not null default 1,
  last_verified timestamptz,
  success_count int not null default 0,
  fail_count int not null default 0,
  repair_count int not null default 0,
  created_at timestamptz not null default now(),
  unique (site_id, capability)
);

-- Skill Runs: every execution attempt, for the live dashboard
create table if not exists skill_runs (
  id uuid primary key default gen_random_uuid(),
  skill_id uuid references browser_skills(id) on delete cascade,
  site_id uuid references sites(id) on delete cascade,
  capability text not null,
  status text not null,
  mode text not null,
  duration_ms int,
  detail text,
  created_at timestamptz not null default now()
);

-- Demo users (optional for MVP)
create table if not exists demo_users (
  id uuid primary key default gen_random_uuid(),
  display_name text not null,
  created_at timestamptz not null default now()
);

-- Enable Row Level Security but allow service role full access
alter table sites enable row level security;
alter table browser_skills enable row level security;
alter table skill_runs enable row level security;

-- Service role bypass policy (our backend uses service role key)
create policy "service_role_all" on sites for all using (true);
create policy "service_role_all" on browser_skills for all using (true);
create policy "service_role_all" on skill_runs for all using (true);
