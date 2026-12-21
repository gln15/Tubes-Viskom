-- PRD v1.2 (team decision 2026-12-21, after lecturer feedback): analysis history, activity log and
-- roles. Replaces the v1.1 zero-retention rule: images (8-bit grayscale PNG, no DICOM tags) and results
-- are stored for RETENTION_DAYS (FastAPI setting, default 30), then deleted.
-- Only FastAPI writes images and analysis rows, with the service role (which bypasses RLS).

-- ---------------------------------------------------------------------------
-- Roles
-- ---------------------------------------------------------------------------

alter table public.doctor_profiles
  add column role text not null default 'doctor' check (role in ('doctor', 'superadmin'));

create function public.is_superadmin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1 from public.doctor_profiles
    where user_id = (select auth.uid()) and role = 'superadmin' and verification_status = 'verified'
  )
$$;

revoke all on function public.is_superadmin() from public, anon;
grant execute on function public.is_superadmin() to authenticated;

create policy "superadmin reads all profiles" on public.doctor_profiles
  for select to authenticated using ((select public.is_superadmin()));

-- ---------------------------------------------------------------------------
-- Activity log: login/logout (written by the web server with the user's session), analysis
-- (trigger below) and account changes (admin_set_doctor).
-- ---------------------------------------------------------------------------

create table public.activity_logs (
  log_id     bigint generated always as identity primary key,
  user_id    uuid not null references public.doctor_profiles (user_id) on delete cascade,
  event      text not null check (event in ('login', 'logout', 'analysis', 'admin_update')),
  created_at timestamptz not null default now(),
  detail     jsonb not null default '{}'::jsonb
);
create index activity_logs_time_idx on public.activity_logs (created_at desc);
create index activity_logs_user_time_idx on public.activity_logs (user_id, created_at desc);

alter table public.activity_logs enable row level security;
revoke all on public.activity_logs from anon, authenticated;
grant select on public.activity_logs to authenticated;
grant insert (user_id, event) on public.activity_logs to authenticated;

create policy "user reads own activity" on public.activity_logs
  for select to authenticated
  using ((select auth.uid()) = user_id or (select public.is_superadmin()));

create policy "user logs own login and logout" on public.activity_logs
  for insert to authenticated
  with check ((select auth.uid()) = user_id and event in ('login', 'logout'));

-- ---------------------------------------------------------------------------
-- Analysis history
-- ---------------------------------------------------------------------------

create table public.analysis_records (
  record_id                  uuid primary key,
  doctor_id                  uuid not null references public.doctor_profiles (user_id) on delete cascade,
  created_at                 timestamptz not null default now(),
  kind                       text not null check (kind in ('ground', 'screen')),
  prompt                     text check (length(prompt) <= 200),
  prompt_en                  text,
  image_path                 text not null, -- object in bucket cxr-images: <doctor_id>/<record_id>.png
  image_width                int not null check (image_width > 0),
  image_height               int not null check (image_height > 0),
  input_format               text not null check (input_format in ('png', 'jpeg', 'dicom')),
  model_version              text not null,
  threshold_used             real not null,
  prob_nofind_threshold_used real not null,
  finding_detected           boolean not null,
  -- [{query_class_id, class_id, class_name, confidence_score, prob_no_finding, bbox_normalized,
  --   location {side, zone}, finding_detected}]
  findings                   jsonb not null,
  notes                      text check (length(notes) <= 5000) -- the doctor's analysis text
);
create index analysis_records_doctor_time_idx on public.analysis_records (doctor_id, created_at desc);
create index analysis_records_time_idx on public.analysis_records (created_at);

alter table public.analysis_records enable row level security;
revoke all on public.analysis_records from anon, authenticated;
grant select on public.analysis_records to authenticated;
grant update (notes) on public.analysis_records to authenticated;

create policy "doctor reads own records, superadmin all" on public.analysis_records
  for select to authenticated
  using ((select auth.uid()) = doctor_id or (select public.is_superadmin()));

create policy "doctor edits notes of own records" on public.analysis_records
  for update to authenticated
  using ((select auth.uid()) = doctor_id)
  with check ((select auth.uid()) = doctor_id);

create function public.log_analysis()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.activity_logs (user_id, event, detail)
  values (new.doctor_id, 'analysis', jsonb_build_object(
    'record_id', new.record_id, 'kind', new.kind, 'finding_detected', new.finding_detected));
  return new;
end;
$$;
revoke all on function public.log_analysis() from public, anon, authenticated;

create trigger on_analysis_recorded
  after insert on public.analysis_records
  for each row execute function public.log_analysis();

-- The superadmin also sees every technical audit row.
create policy "superadmin reads all audit rows" on public.inference_audit_logs
  for select to authenticated using ((select public.is_superadmin()));

-- ---------------------------------------------------------------------------
-- Account management (superadmin only, never on their own account)
-- ---------------------------------------------------------------------------

create function public.admin_set_doctor(p_user_id uuid, p_status text, p_role text)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  if not public.is_superadmin() then
    raise exception 'forbidden' using errcode = '42501';
  end if;
  if p_user_id = (select auth.uid()) then
    raise exception 'cannot change own account' using errcode = '42501';
  end if;
  update public.doctor_profiles
     set verification_status = p_status,
         role = p_role,
         verified_at = case when p_status = 'verified' then coalesce(verified_at, now()) else verified_at end
   where user_id = p_user_id;
  if not found then
    raise exception 'unknown user' using errcode = 'P0002';
  end if;
  insert into public.activity_logs (user_id, event, detail)
  values ((select auth.uid()), 'admin_update',
          jsonb_build_object('target', p_user_id, 'status', p_status, 'role', p_role));
end;
$$;
revoke all on function public.admin_set_doctor(uuid, text, text) from public, anon;
grant execute on function public.admin_set_doctor(uuid, text, text) to authenticated;

-- ---------------------------------------------------------------------------
-- Image storage: private bucket, read by the owner or a superadmin through signed URLs
-- ---------------------------------------------------------------------------

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('cxr-images', 'cxr-images', false, 52428800, array['image/png'])
on conflict (id) do nothing;

create policy "owner or superadmin reads cxr images" on storage.objects
  for select to authenticated
  using (
    bucket_id = 'cxr-images'
    and ((storage.foldername(name))[1] = (select auth.uid())::text or (select public.is_superadmin()))
  );
