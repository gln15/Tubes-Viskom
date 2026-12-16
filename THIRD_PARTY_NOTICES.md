# Third-party notices

Kode, bobot model, dan dataset dari pihak luar yang dipakai atau diadaptasi (AGENTS.md §5 aturan 15).

## Kode yang diadaptasi

| File | Sumber | Lisensi | Perubahan |
|---|---|---|---|
| `apps/web/src/proxy.ts` | [Supabase — Server-side auth for Next.js](https://supabase.com/docs/guides/auth/server-side/nextjs) | Apache-2.0 (repo `supabase/supabase`) | Konvensi `proxy` Next 16, nama cookie tetap, URL internal, guard `/workspace` dan redirect `/login`. |

## Bobot model dan dataset

> Belum lengkap: tim perlu menambahkan DenseNet-121 (timm/torchvision), `nlpie/distil-biobert`, `Helsinki-NLP/opus-mt-id-en`, dan dataset VinBigData/NIH beserta lisensinya.
