-- LOCAL DEMO ACCOUNT ONLY. The password is public, so never push this file to the hosted project
-- (it is not in the hosted seed; create real accounts there through /register).
--   email:    demo@thoraxground.test
--   password: demo-thoraxground
-- Inserting into auth.users fires on_auth_user_created, which verifies the synthetic STR and creates
-- a verified doctor_profiles row.
do $$
declare
  v_id uuid := 'd0d0d0d0-0000-4000-8000-000000000001';
begin
  if exists (select 1 from auth.users where id = v_id) then
    return;
  end if;
  insert into auth.users (
    instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
    raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
    confirmation_token, email_change, email_change_token_new, recovery_token
  ) values (
    '00000000-0000-0000-0000-000000000000', v_id, 'authenticated', 'authenticated',
    'demo@thoraxground.test', extensions.crypt('demo-thoraxground', extensions.gen_salt('bf')), now(),
    '{"provider": "email", "providers": ["email"]}',
    '{"full_name": "dr. Demo ThoraxGround (fiktif)", "str_number": "9999000000000005",
      "sip_number": "SIP-DEMO-001", "hospital_clinic": "RS Demo (fiktif)"}',
    now(), now(), '', '', '', ''
  );
  insert into auth.identities (user_id, provider_id, identity_data, provider, last_sign_in_at, created_at, updated_at)
  values (v_id, v_id::text, jsonb_build_object('sub', v_id::text, 'email', 'demo@thoraxground.test', 'email_verified', true),
          'email', now(), now(), now());
end $$;
