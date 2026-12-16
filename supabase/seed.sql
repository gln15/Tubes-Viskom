-- SYNTHETIC STR registry for the academic prototype (AGENTS.md §5 rule 5).
-- Every number starts with 9999 and every name is fictional. Never add real STR/SIP numbers or doctors.
insert into public.mock_str_registry (str_number, registered_name, qualification, is_active, valid_until) values
  ('9999000000000001', 'dr. Contoh Satu (fiktif)',   'Dokter Umum', true,  '2030-12-31'),
  ('9999000000000002', 'dr. Contoh Dua (fiktif)',    'Dokter Umum', true,  '2030-12-31'),
  ('9999000000000003', 'dr. Contoh Tiga (fiktif)',   'Dokter Umum', true,  '2030-12-31'),
  ('9999000000000004', 'dr. Contoh Empat (fiktif)',  'Dokter Umum', true,  '2030-12-31'),
  ('9999000000000005', 'dr. Contoh Lima (fiktif)',   'Dokter Umum', true,  '2030-12-31'),
  ('9999000000000006', 'dr. Contoh Enam (fiktif)',   'Dokter Umum', false, '2030-12-31'), -- inactive
  ('9999000000000007', 'dr. Contoh Tujuh (fiktif)',  'Dokter Umum', true,  '2020-01-01')  -- expired
on conflict (str_number) do nothing;
