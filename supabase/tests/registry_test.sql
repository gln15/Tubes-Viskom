begin;
create extension if not exists pgtap with schema extensions;
select plan(13);

select is(public.check_str('9999000000000001'), 'ok', 'valid STR');
select is(public.check_str('9999-0000 0000-0001'), 'ok', 'spaces and dashes are ignored');
select is(public.check_str('123'), 'invalid_format', 'too short');
select is(public.check_str('9999000000000099'), 'not_found', 'not in registry');
select is(public.check_str('9999000000000006'), 'inactive', 'inactive STR');
select is(public.check_str('9999000000000007'), 'expired', 'expired STR');

-- Registration through auth.users creates a verified profile.
insert into auth.users (id, email, raw_user_meta_data) values (
  '11111111-1111-1111-1111-111111111111', 'a@example.test',
  '{"full_name":"A","str_number":"9999000000000001","sip_number":"SIP-1","hospital_clinic":"RS A"}'
);
select is(
  (select verification_status from public.doctor_profiles where user_id = '11111111-1111-1111-1111-111111111111'),
  'verified', 'profile verified on sign-up');
select is(public.check_str('9999000000000001'), 'taken', 'STR already used');

select throws_ok(
  $$insert into auth.users (id, email, raw_user_meta_data) values (
    '22222222-2222-2222-2222-222222222222', 'b@example.test',
    '{"full_name":"B","str_number":"9999000000000007","sip_number":"SIP-2","hospital_clinic":"RS B"}')$$,
  'P0001', null, 'expired STR aborts sign-up');

-- RLS
insert into auth.users (id, email, raw_user_meta_data) values (
  '33333333-3333-3333-3333-333333333333', 'c@example.test',
  '{"full_name":"C","str_number":"9999000000000002","sip_number":"SIP-3","hospital_clinic":"RS C"}'
);
set local role authenticated;
set local request.jwt.claims to '{"sub":"11111111-1111-1111-1111-111111111111","role":"authenticated"}';
select is((select count(*) from public.doctor_profiles)::int, 1, 'doctor sees only own profile');
select throws_ok($$update public.doctor_profiles set verification_status = 'verified'$$,
  '42501', null, 'cannot change verification status');
select throws_ok($$select * from public.mock_str_registry$$, '42501', null, 'registry not readable');
select throws_ok(
  $$insert into public.inference_audit_logs (doctor_id, http_status, latency_ms, model_version)
    values ('11111111-1111-1111-1111-111111111111', 200, 1, 'x')$$,
  '42501', null, 'doctors cannot write audit rows');

select * from finish();
rollback;
