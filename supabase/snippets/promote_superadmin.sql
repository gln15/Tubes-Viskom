-- Run once in the SQL editor of the hosted project, after the account registered through /register.
-- Replace the email; there is no UI for this on purpose (a superadmin cannot be created from the app).
update public.doctor_profiles p
   set role = 'superadmin'
  from auth.users u
 where u.id = p.user_id and u.email = 'admin@example.com';
