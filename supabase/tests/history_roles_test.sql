begin;
create extension if not exists pgtap with schema extensions;
select plan(14);

-- Two doctors and a superadmin (synthetic STRs).
insert into auth.users (id, email, raw_user_meta_data) values
  ('11111111-1111-1111-1111-111111111111', 'a@example.test',
   '{"full_name":"A","str_number":"9999000000000001","sip_number":"SIP-1","hospital_clinic":"RS A"}'),
  ('22222222-2222-2222-2222-222222222222', 'b@example.test',
   '{"full_name":"B","str_number":"9999000000000002","sip_number":"SIP-2","hospital_clinic":"RS B"}'),
  ('33333333-3333-3333-3333-333333333333', 's@example.test',
   '{"full_name":"S","str_number":"9999000000000003","sip_number":"SIP-3","hospital_clinic":"RS S"}');
update public.doctor_profiles set role = 'superadmin' where user_id = '33333333-3333-3333-3333-333333333333';

-- FastAPI (service role) writes one record per doctor.
insert into public.analysis_records (record_id, doctor_id, kind, image_path, image_width, image_height,
  input_format, model_version, threshold_used, prob_nofind_threshold_used, finding_detected, findings)
values
  ('aaaaaaaa-0000-4000-8000-000000000001', '11111111-1111-1111-1111-111111111111', 'screen',
   '11111111-1111-1111-1111-111111111111/a.png', 500, 600, 'png', 'v', 0.5, 0.5, true, '[]'),
  ('bbbbbbbb-0000-4000-8000-000000000001', '22222222-2222-2222-2222-222222222222', 'ground',
   '22222222-2222-2222-2222-222222222222/b.png', 500, 600, 'png', 'v', 0.5, 0.5, false, '[]');
select is((select count(*) from public.activity_logs where event = 'analysis')::int, 2,
  'every stored analysis is logged');

-- Doctor A
set local role authenticated;
set local request.jwt.claims to '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}';
select is((select count(*) from public.analysis_records)::int, 1, 'doctor sees only own records');
select is((select count(*) from public.activity_logs)::int, 1, 'doctor sees only own activity');
select lives_ok($$insert into public.activity_logs (user_id, event)
  values ('11111111-1111-1111-1111-111111111111', 'login')$$, 'doctor logs own login');
select throws_ok($$insert into public.activity_logs (user_id, event)
  values ('22222222-2222-2222-2222-222222222222', 'login')$$, '42501', null, 'not for another user');
select throws_ok($$insert into public.activity_logs (user_id, event)
  values ('11111111-1111-1111-1111-111111111111', 'analysis')$$, '42501', null, 'cannot fake an analysis');
select throws_ok($$insert into public.analysis_records (record_id, doctor_id, kind, image_path, image_width,
  image_height, input_format, model_version, threshold_used, prob_nofind_threshold_used, finding_detected,
  findings) values (gen_random_uuid(), '11111111-1111-1111-1111-111111111111', 'ground', 'x', 1, 1, 'png',
  'v', 0.5, 0.5, true, '[]')$$, '42501', null, 'doctors cannot write records');
select lives_ok($$update public.analysis_records set notes = 'catatan'
  where record_id = 'aaaaaaaa-0000-4000-8000-000000000001'$$, 'doctor edits own notes');
select throws_ok($$update public.analysis_records set finding_detected = false$$, '42501', null,
  'results are read-only');
select throws_ok($$select public.admin_set_doctor('22222222-2222-2222-2222-222222222222', 'rejected', 'doctor')$$,
  '42501', null, 'doctor cannot manage accounts');

-- Superadmin
set local request.jwt.claims to '{"sub":"33333333-3333-3333-3333-333333333333","role":"authenticated"}';
select is((select count(*) from public.analysis_records)::int, 2, 'superadmin sees every record');
select lives_ok($$select public.admin_set_doctor('22222222-2222-2222-2222-222222222222', 'rejected', 'doctor')$$,
  'superadmin deactivates a doctor');
select is((select verification_status from public.doctor_profiles
  where user_id = '22222222-2222-2222-2222-222222222222'), 'rejected', 'status changed');
select throws_ok($$select public.admin_set_doctor('33333333-3333-3333-3333-333333333333', 'verified', 'doctor')$$,
  '42501', null, 'superadmin cannot demote themselves');

select * from finish();
rollback;
