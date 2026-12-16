-- ThoraxGround schema (PRD §8.4): identities and technical metadata only.
-- No table or column ever stores an image, a query or a prediction (AGENTS.md §5 rule 4).

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------

create table public.mock_str_registry (
  str_number      char(16) primary key check (str_number ~ '^[0-9]{16}$'),
  registered_name text not null,
  qualification   text not null,
  is_active       boolean not null default true,
  valid_until     date not null
);
comment on table public.mock_str_registry is 'Synthetic STR registry for the academic prototype. Never real doctors.';

create table public.doctor_profiles (
  user_id             uuid primary key references auth.users (id) on delete cascade,
  full_name           text not null check (length(full_name) between 1 and 120),
  str_number          char(16) not null unique references public.mock_str_registry (str_number),
  sip_number          text not null check (length(sip_number) between 1 and 64),
  hospital_clinic     text not null check (length(hospital_clinic) between 1 and 160),
  verification_status text not null default 'pending'
                      check (verification_status in ('verified', 'rejected', 'pending')),
  verified_at         timestamptz,
  created_at          timestamptz not null default now()
);

create table public.inference_audit_logs (
  log_id            bigint generated always as identity primary key,
  doctor_id         uuid not null references public.doctor_profiles (user_id) on delete cascade,
  request_timestamp timestamptz not null default now(),
  http_status       int not null,
  latency_ms        int not null check (latency_ms >= 0),
  model_version     text not null,
  input_format      text check (input_format in ('png', 'jpeg', 'dicom')),
  finding_detected  boolean
);
create index inference_audit_logs_doctor_time_idx
  on public.inference_audit_logs (doctor_id, request_timestamp desc);

-- ---------------------------------------------------------------------------
-- STR check (authoritative, server-side; FR-AUTH-02)
-- ---------------------------------------------------------------------------

create function public.normalize_str(p text)
returns text
language sql
immutable
set search_path = ''
as $$ select regexp_replace(coalesce(p, ''), '[\s-]', '', 'g') $$;

-- Returns 'ok' | 'invalid_format' | 'not_found' | 'inactive' | 'expired' | 'taken'.
-- security definer: callers cannot read mock_str_registry directly, only learn this status code.
create function public.check_str(p_str text)
returns text
language plpgsql
stable
security definer
set search_path = ''
as $$
declare
  v_str text := public.normalize_str(p_str);
  v_row public.mock_str_registry;
begin
  if v_str !~ '^[0-9]{16}$' then
    return 'invalid_format';
  end if;
  select * into v_row from public.mock_str_registry where str_number = v_str;
  if not found then
    return 'not_found';
  end if;
  if not v_row.is_active then
    return 'inactive';
  end if;
  if v_row.valid_until < current_date then
    return 'expired';
  end if;
  if exists (select 1 from public.doctor_profiles where str_number = v_str) then
    return 'taken';
  end if;
  return 'ok';
end;
$$;

revoke all on function public.check_str(text) from public;
grant execute on function public.check_str(text) to anon, authenticated;

-- ---------------------------------------------------------------------------
-- Registration: a profile is created only for a valid STR, otherwise sign-up is aborted.
-- ---------------------------------------------------------------------------

create function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_meta   jsonb := coalesce(new.raw_user_meta_data, '{}'::jsonb);
  v_status text  := public.check_str(v_meta ->> 'str_number');
begin
  if v_status <> 'ok' then
    raise exception 'STR verification failed: %', v_status using errcode = 'P0001';
  end if;
  insert into public.doctor_profiles
    (user_id, full_name, str_number, sip_number, hospital_clinic, verification_status, verified_at)
  values (
    new.id,
    trim(v_meta ->> 'full_name'),
    public.normalize_str(v_meta ->> 'str_number'),
    trim(v_meta ->> 'sip_number'),
    trim(v_meta ->> 'hospital_clinic'),
    'verified',
    now()
  );
  return new;
end;
$$;

revoke all on function public.handle_new_user() from public, anon, authenticated;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- ---------------------------------------------------------------------------
-- Row level security
-- ---------------------------------------------------------------------------

alter table public.mock_str_registry enable row level security;  -- no policies: only check_str reads it
alter table public.doctor_profiles enable row level security;
alter table public.inference_audit_logs enable row level security;

revoke all on public.mock_str_registry from anon, authenticated;
revoke all on public.doctor_profiles from anon, authenticated;
revoke all on public.inference_audit_logs from anon, authenticated;

grant select on public.doctor_profiles to authenticated;
-- Doctors may edit their contact details, never their STR or verification status.
grant update (full_name, sip_number, hospital_clinic) on public.doctor_profiles to authenticated;
grant select on public.inference_audit_logs to authenticated;

create policy "doctor reads own profile" on public.doctor_profiles
  for select to authenticated using ((select auth.uid()) = user_id);

create policy "doctor updates own profile" on public.doctor_profiles
  for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

-- Inserts come only from FastAPI with the service role, which bypasses RLS.
create policy "doctor reads own audit rows" on public.inference_audit_logs
  for select to authenticated using ((select auth.uid()) = doctor_id);
