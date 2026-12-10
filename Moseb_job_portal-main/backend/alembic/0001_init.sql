-- Smart Resume Checker v2 — Schema and Tables for PostgreSQL
create extension if not exists pgcrypto;

create type user_role as enum ('candidate','company','admin');
create type job_status as enum ('draft','open','closed','ranked');
create type rubric_status as enum ('none','pending','ready','failed');
create type importance as enum ('must','nice');
create type application_status as enum
  ('submitted','processing','processed','failed','shortlisted','not_selected','withdrawn');

-- Standalone PostgreSQL Users table
create table if not exists users (
  id uuid primary key default gen_random_uuid(),
  email text unique not null,
  password_hash text not null,
  role user_role not null default 'candidate',
  full_name text not null default '',
  nationality text,
  phone text,
  location text,
  created_at timestamptz not null default now()
);

create table if not exists profiles (
  id uuid primary key references users(id) on delete cascade,
  role user_role not null default 'candidate',
  full_name text not null default '',
  email text not null default '',
  nationality text,
  phone text,
  location text,
  created_at timestamptz not null default now()
);

create table if not exists candidate_profiles (
  profile_id uuid primary key references profiles(id) on delete cascade,
  headline text,
  years_experience numeric(4,1) not null default 0,
  domain text,
  education_level text,
  languages text[] not null default '{}',
  expected_salary numeric,
  skills text[] not null default '{}',
  updated_at timestamptz not null default now()
);

create table if not exists companies (
  id uuid primary key default gen_random_uuid(),
  owner_profile_id uuid not null unique references profiles(id) on delete cascade,
  name text not null,
  industry text,
  website text,
  size text,
  logo_url text,
  brand_color text default '#4f46e5',
  created_at timestamptz not null default now()
);

create table if not exists skills (
  id serial primary key,
  name text not null unique,
  aliases text[] not null default '{}',
  category text
);

create table if not exists jobs (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  title text not null,
  description text not null default '',
  domain text,
  min_experience numeric(4,1) not null default 0,
  education_required text,
  location text,
  seats int not null default 1 check (seats > 0),
  deadline timestamptz,
  status job_status not null default 'draft',
  rubric_status rubric_status not null default 'none',
  rubric_json jsonb,
  requirement_file_path text,
  requirement_text text,
  created_at timestamptz not null default now(),
  published_at timestamptz
);
create index if not exists jobs_status_deadline on jobs(status, deadline);

create table if not exists job_skills (
  job_id uuid references jobs(id) on delete cascade,
  skill_id int references skills(id) on delete cascade,
  importance importance not null,
  min_years numeric(3,1),
  primary key (job_id, skill_id)
);

create table if not exists applications (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null references jobs(id) on delete cascade,
  candidate_id uuid not null references profiles(id) on delete cascade,
  form_answers_json jsonb not null default '{}',
  resume_path text,
  consent_deletion boolean not null default false,
  status application_status not null default 'submitted',
  error text,
  created_at timestamptz not null default now(),
  decided_at timestamptz,
  unique (job_id, candidate_id)
);
create index if not exists applications_job on applications(job_id, status);

create table if not exists parsed_resumes (
  application_id uuid primary key references applications(id) on delete cascade,
  structured_json jsonb not null,
  total_years numeric(4,1) not null default 0,
  parse_confidence numeric(3,2) not null default 0
);

create table if not exists scores (
  application_id uuid primary key references applications(id) on delete cascade,
  total numeric(5,2) not null default 0,
  breakdown_json jsonb not null default '{}',
  eligible boolean not null default true,
  ineligible_reasons text[] not null default '{}',
  rank int,
  confidence numeric(3,2)
);

create table if not exists reasoning_traces (
  id bigserial primary key,
  application_id uuid not null references applications(id) on delete cascade,
  step int not null,
  name text not null,
  content text not null,
  evidence_refs jsonb not null default '[]',
  created_at timestamptz not null default now()
);
create index if not exists traces_app on reasoning_traces(application_id, step);

create table if not exists shortlists (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null references jobs(id) on delete cascade,
  generated_at timestamptz not null default now(),
  delivered_at timestamptz,
  report_path text,
  comparison_text text
);

create table if not exists shortlist_items (
  shortlist_id uuid references shortlists(id) on delete cascade,
  application_id uuid references applications(id) on delete cascade,
  rank int not null,
  summary text,
  primary key (shortlist_id, application_id)
);

create table if not exists notifications (
  id bigserial primary key,
  profile_id uuid not null references profiles(id) on delete cascade,
  type text not null,
  payload jsonb not null default '{}',
  read boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists audit_log (
  id bigserial primary key,
  actor uuid,
  action text not null,
  entity text not null,
  entity_id text,
  detail jsonb,
  at timestamptz not null default now()
);

-- Trigger to create a profile on user creation
create or replace function handle_new_user() returns trigger
language plpgsql as $$
begin
  insert into profiles (id, role, full_name, email, nationality, phone, location)
  values (new.id, new.role,
          coalesce(new.full_name,''),
          coalesce(new.email,''),
          new.nationality,
          new.phone,
          new.location)
  on conflict (id) do update set
    role = excluded.role,
    full_name = excluded.full_name,
    email = excluded.email,
    nationality = excluded.nationality,
    phone = excluded.phone,
    location = excluded.location;

  if new.role = 'candidate' then
    insert into candidate_profiles (profile_id) values (new.id)
    on conflict (profile_id) do nothing;
  end if;
  return new;
end $$;

drop trigger if exists on_user_created on users;
create trigger on_user_created after insert on users
  for each row execute function handle_new_user();

-- Compatibility schema & functions
create schema if not exists auth;
create or replace function auth.uid() returns uuid language sql stable as $$ select null::uuid $$;

create schema if not exists storage;
create table if not exists storage.buckets (id text primary key, name text, public boolean);
insert into storage.buckets (id, name, public) values ('resumes','resumes', false)
  on conflict (id) do nothing;

