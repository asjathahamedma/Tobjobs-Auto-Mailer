create extension if not exists pgcrypto;

create type remote_type as enum ('remote','hybrid','onsite','unknown');
create type employment_type as enum ('full_time','part_time','contract','temporary','internship','other','unknown');
create type seniority_level as enum ('intern','junior','mid','senior','lead','manager','director','executive','unknown');
create type apply_type as enum ('ats_auto','board_assisted','email','manual');
create type application_method as enum ('extension','email','manual');
create type application_status as enum ('found','shortlisted','tailored','pending_approval','applying','applied','failed','skipped','viewed','interview','offer','rejected','withdrawn','ghosted');
create type answer_source as enum ('profile','ai','user');
create type job_source_type as enum ('api','scraper','ats_feed');

create or replace function public.set_updated_at()
returns trigger language plpgsql as $$ begin new.updated_at = now(); return new; end $$;

create or replace function public.application_status_event()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  if tg_op = 'UPDATE' and new.status is distinct from old.status then
    insert into public.application_events (application_id,user_id,event_type,from_status,to_status,details,occurred_at)
    values (new.id,new.user_id,'status_changed',old.status,new.status,jsonb_build_object('updated_at',now()),now());
  elsif tg_op = 'INSERT' then
    insert into public.application_events (application_id,user_id,event_type,to_status,details,occurred_at)
    values (new.id,new.user_id,'created',new.status,jsonb_build_object('created',true),now());
  end;
  return new;
end $$;

create table public.profiles (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  full_name text, email text, phone text, location text, work_authorization text, notice_period text,
  expected_salary_min integer, expected_salary_max integer, expected_salary_currency text default 'USD',
  linkedin_url text, github_url text, portfolio_url text, skills_experience jsonb not null default '{}'::jsonb,
  standard_answers jsonb not null default '{}'::jsonb, target_countries text[] not null default '{}', remote_preference text,
  platform_caps jsonb not null default '{}'::jsonb, approval_mode_by_platform jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(), unique(user_id)
);

create table public.resumes (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  file_path text not null, parsed_data jsonb not null default '{}'::jsonb, inferred_seniority seniority_level,
  inferred_titles text[] not null default '{}', is_active boolean not null default false, version integer not null default 1,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index resumes_user_active_idx on public.resumes(user_id,is_active);

create table public.companies (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  name text not null, website text, careers_url text, ats_vendor text, ats_slug text, industry text, size text, country text,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(), unique(user_id,name)
);
create index companies_name_idx on public.companies(name); create index companies_country_idx on public.companies(country);

create table public.job_sources (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  name text not null, type job_source_type not null, enabled boolean not null default true, last_run_at timestamptz,
  last_status text, config jsonb not null default '{}'::jsonb, created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index job_sources_enabled_idx on public.job_sources(enabled); create index job_sources_name_idx on public.job_sources(name);

create table public.jobs (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  source_id uuid references public.job_sources(id) on delete set null, external_id text,
  company_id uuid references public.companies(id) on delete set null, title text not null,
  location text, country text, remote_type remote_type not null default 'unknown', employment_type employment_type not null default 'unknown',
  seniority seniority_level not null default 'unknown', salary_min integer, salary_max integer, salary_currency text,
  description text not null default '', requirements text[] not null default '{}', apply_url text,
  apply_type apply_type not null default 'manual', ats_vendor text, posted_at timestamptz, discovered_at timestamptz not null default now(),
  expires_at timestamptz, is_open boolean not null default true, fit_score integer check (fit_score between 0 and 100),
  fit_reasons jsonb not null default '{}'::jsonb, dedupe_hash text not null,
  search_vector tsvector generated always as (to_tsvector('english', coalesce(title,'') || ' ' || coalesce(location,'') || ' ' || coalesce(description,''))) stored,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
  unique(user_id,source_id,external_id), unique(user_id,dedupe_hash)
);
create index jobs_status_idx on public.jobs(is_open); create index jobs_platform_idx on public.jobs(ats_vendor);
create index jobs_discovered_idx on public.jobs(discovered_at desc); create index jobs_fit_idx on public.jobs(fit_score desc);
create index jobs_company_idx on public.jobs(company_id); create index jobs_search_idx on public.jobs using gin(search_vector);

create table public.job_snapshots (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  job_id uuid not null references public.jobs(id) on delete cascade,
  description_snapshot text not null default '', apply_url_snapshot text,
  captured_discovered_at timestamptz not null default now(), captured_applied_at timestamptz,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index job_snapshots_job_idx on public.job_snapshots(job_id);

create table public.applications (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  job_id uuid not null references public.jobs(id) on delete restrict,
  resume_id uuid references public.resumes(id) on delete set null,
  tailored_resume_id uuid references public.resumes(id) on delete set null,
  platform text not null default 'manual', apply_method application_method not null default 'manual', status application_status not null default 'found',
  applied_at timestamptz, failure_reason text, answers_used jsonb not null default '{}'::jsonb, cover_note text,
  response_received_at timestamptz, source_url text, notes text,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index applications_status_idx on public.applications(status); create index applications_platform_idx on public.applications(platform);
create index applications_applied_idx on public.applications(applied_at desc); create index applications_job_idx on public.applications(job_id);
create index applications_fit_idx on public.applications(id);

create table public.application_events (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  application_id uuid not null references public.applications(id) on delete cascade, event_type text not null,
  from_status application_status, to_status application_status, details jsonb not null default '{}'::jsonb, occurred_at timestamptz not null default now(),
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index application_events_application_idx on public.application_events(application_id,occurred_at);

create table public.tailored_resumes (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  job_id uuid not null references public.jobs(id) on delete cascade, resume_id uuid references public.resumes(id) on delete set null,
  file_path text not null, headline text, changes_summary jsonb not null default '{}'::jsonb, model_used text,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index tailored_resumes_job_idx on public.tailored_resumes(job_id);

create table public.screening_answers (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  application_id uuid references public.applications(id) on delete cascade, question text not null, answer text not null,
  source answer_source not null, needs_review boolean not null default false,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index screening_answers_application_idx on public.screening_answers(application_id);

create table public.interviews (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  application_id uuid not null references public.applications(id) on delete cascade, round text, type text, scheduled_at timestamptz,
  interviewer text, location_or_link text, outcome text, notes text,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index interviews_application_idx on public.interviews(application_id); create index interviews_scheduled_idx on public.interviews(scheduled_at);

create table public.contacts (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  company_id uuid references public.companies(id) on delete cascade, name text not null, role text, email text, linkedin_url text, notes text,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index contacts_company_idx on public.contacts(company_id); create index contacts_email_idx on public.contacts(email);

create table public.gmail_tokens (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  encrypted_refresh_token text not null, encrypted_access_token text, expires_at timestamptz,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(), unique(user_id)
);

create table public.activity_log (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  action text not null, details jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index activity_log_action_idx on public.activity_log(action); create index activity_log_created_idx on public.activity_log(created_at desc);

create table public.ai_usage_log (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  provider text not null, model text not null, tokens integer not null default 0, purpose text not null,
  cost_estimate numeric(12,6) not null default 0,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create index ai_usage_provider_idx on public.ai_usage_log(provider); create index ai_usage_created_idx on public.ai_usage_log(created_at desc);

create trigger profiles_updated before update on public.profiles for each row execute function set_updated_at();
create trigger resumes_updated before update on public.resumes for each row execute function set_updated_at();
create trigger companies_updated before update on public.companies for each row execute function set_updated_at();
create trigger job_sources_updated before update on public.job_sources for each row execute function set_updated_at();
create trigger jobs_updated before update on public.jobs for each row execute function set_updated_at();
create trigger job_snapshots_updated before update on public.job_snapshots for each row execute function set_updated_at();
create trigger applications_updated before update on public.applications for each row execute function set_updated_at();
create trigger application_events_updated before update on public.application_events for each row execute function set_updated_at();
create trigger tailored_resumes_updated before update on public.tailored_resumes for each row execute function set_updated_at();
create trigger screening_answers_updated before update on public.screening_answers for each row execute function set_updated_at();
create trigger interviews_updated before update on public.interviews for each row execute function set_updated_at();
create trigger contacts_updated before update on public.contacts for each row execute function set_updated_at();
create trigger gmail_tokens_updated before update on public.gmail_tokens for each row execute function set_updated_at();
create trigger activity_log_updated before update on public.activity_log for each row execute function set_updated_at();
create trigger ai_usage_log_updated before update on public.ai_usage_log for each row execute function set_updated_at();
create trigger applications_status_event after insert or update of status on public.applications for each row execute function application_status_event();

alter table public.profiles enable row level security;
alter table public.resumes enable row level security;
alter table public.companies enable row level security;
alter table public.job_sources enable row level security;
alter table public.jobs enable row level security;
alter table public.job_snapshots enable row level security;
alter table public.applications enable row level security;
alter table public.application_events enable row level security;
alter table public.tailored_resumes enable row level security;
alter table public.screening_answers enable row level security;
alter table public.interviews enable row level security;
alter table public.contacts enable row level security;
alter table public.gmail_tokens enable row level security;
alter table public.activity_log enable row level security;
alter table public.ai_usage_log enable row level security;

-- Reusable policy set per table.
do $$
declare t text;
begin
  foreach t in array array['profiles','resumes','companies','job_sources','jobs','job_snapshots','applications','application_events','tailored_resumes','screening_answers','interviews','contacts','gmail_tokens','activity_log','ai_usage_log'] loop
    execute format('create policy "%1$s_user_select" on public.%1$s for select using (auth.uid() = user_id)',t);
    execute format('create policy "%1$s_user_insert" on public.%1$s for insert with check (auth.uid() = user_id)',t);
    execute format('create policy "%1$s_user_update" on public.%1$s for update using (auth.uid() = user_id) with check (auth.uid() = user_id)',t);
    execute format('create policy "%1$s_user_delete" on public.%1$s for delete using (auth.uid() = user_id)',t);
  end loop;
end $$;

create view public.daily_applications_by_platform as
select user_id, platform, date_trunc('day',applied_at) as day, count(*) as applications
from public.applications where applied_at is not null group by user_id,platform,date_trunc('day',applied_at);

create view public.funnel_counts as
select user_id,
 count(*) filter (where status >= 'found') as found,
 count(*) filter (where status >= 'tailored') as tailored,
 count(*) filter (where status >= 'applied') as applied,
 count(*) filter (where status = 'interview' or status = 'offer') as interview,
 count(*) filter (where status = 'offer') as offer
from public.applications group by user_id;

create view public.jobs_by_source as
select j.user_id, coalesce(s.name,'Unknown') source,count(*)::bigint jobs
from public.jobs j left join public.job_sources s on s.id=j.source_id group by j.user_id,s.name;

create view public.response_rate_by_platform as
select user_id,platform,
 count(*) filter (where applied_at is not null)::numeric / nullif(count(*),0)::numeric as response_rate
from public.applications group by user_id,platform;

create view public.top_companies as
select a.user_id,c.name, count(*)::bigint applications
from public.applications a join public.jobs j on j.id=a.job_id left join public.companies c on c.id=j.company_id
group by a.user_id,c.name order by applications desc;

create view public.avg_fit_score_by_status as
select a.user_id,a.status,round(avg(j.fit_score),1) avg_fit_score
from public.applications a join public.jobs j on j.id=a.job_id group by a.user_id,a.status;

create materialized view public.dashboard_job_funnel as
select user_id,count(*) found,count(*) filter (where status::text in ('tailored','pending_approval','applying','applied','interview','offer')) tailored,
 count(*) filter (where status::text='applied') applied,
 count(*) filter (where status::text='interview') interview,count(*) filter (where status::text='offer') offer
from public.applications group by user_id;
create unique index dashboard_job_funnel_user_idx on public.dashboard_job_funnel(user_id);
