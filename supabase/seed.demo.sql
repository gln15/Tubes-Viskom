-- LOCAL DEMO ACCOUNTS ONLY. The passwords are public, so never push this file to the hosted project
-- (it is not in the hosted seed; create real accounts there through /register, then promote the
-- superadmin with supabase/snippets/promote_superadmin.sql).
--   Dokter biasa: demo@thoraxground.test  / demo-thoraxground
--   Superadmin:   admin@thoraxground.test / admin-thoraxground
-- Inserting into auth.users fires on_auth_user_created, which verifies the synthetic STR and creates
-- a verified doctor_profiles row (role 'doctor'); the superadmin is promoted afterwards.
do $$
declare
  v_user record;
begin
  for v_user in
    select * from (values
      ('d0d0d0d0-0000-4000-8000-000000000001'::uuid, 'demo@thoraxground.test', 'demo-thoraxground',
       '{"full_name": "dr. Demo ThoraxGround (fiktif)", "str_number": "9999000000000005",
         "sip_number": "SIP-DEMO-001", "hospital_clinic": "RS Demo (fiktif)"}'::jsonb),
      ('a0a0a0a0-0000-4000-8000-000000000001'::uuid, 'admin@thoraxground.test', 'admin-thoraxground',
       '{"full_name": "dr. Admin ThoraxGround (fiktif)", "str_number": "9999000000000004",
         "sip_number": "SIP-ADMIN-001", "hospital_clinic": "RS Demo (fiktif)"}'::jsonb)
    ) as u(id, email, password, meta)
  loop
    continue when exists (select 1 from auth.users where id = v_user.id);
    insert into auth.users (
      instance_id, id, aud, role, email, encrypted_password, email_confirmed_at,
      raw_app_meta_data, raw_user_meta_data, created_at, updated_at,
      confirmation_token, email_change, email_change_token_new, recovery_token
    ) values (
      '00000000-0000-0000-0000-000000000000', v_user.id, 'authenticated', 'authenticated',
      v_user.email, extensions.crypt(v_user.password, extensions.gen_salt('bf')), now(),
      '{"provider": "email", "providers": ["email"]}', v_user.meta,
      now(), now(), '', '', '', ''
    );
    insert into auth.identities (user_id, provider_id, identity_data, provider, last_sign_in_at, created_at, updated_at)
    values (v_user.id, v_user.id::text,
            jsonb_build_object('sub', v_user.id::text, 'email', v_user.email, 'email_verified', true),
            'email', now(), now(), now());
  end loop;

  update public.doctor_profiles set role = 'superadmin'
  where user_id = 'a0a0a0a0-0000-4000-8000-000000000001';
end $$;
