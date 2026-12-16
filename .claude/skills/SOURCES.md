# Sumber skills pihak ketiga

Skill di folder ini disalin apa adanya (tanpa modifikasi) dari repo GitHub berikut pada 2026-12-09, setelah SKILL.md dan skripnya diperiksa. Lisensi mengikuti masing-masing repo/folder.

| Skill | Sumber | Commit |
|---|---|---|
| `fastapi` | [fastapi/fastapi](https://github.com/fastapi/fastapi/tree/91a9707/fastapi/.agents/skills/fastapi) | `91a9707` |
| `vercel-react-best-practices` | [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills/tree/5a37a63/skills/react-best-practices) | `5a37a63` |
| `web-design-guidelines` | [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills/tree/5a37a63/skills/web-design-guidelines) | `5a37a63` |
| `supabase` | [supabase/agent-skills](https://github.com/supabase/agent-skills/tree/c9be0e9/skills/supabase) | `c9be0e9` |
| `supabase-postgres-best-practices` | [supabase/agent-skills](https://github.com/supabase/agent-skills/tree/c9be0e9/skills/supabase-postgres-best-practices) | `c9be0e9` |
| `cloud-run-basics` | [google/skills](https://github.com/google/skills/tree/fd3f46e/skills/cloud/cloud-run-basics) | `fd3f46e` |
| `transformers` | [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/06ce43d/skills/transformers) | `06ce43d` |
| `scikit-learn` | [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/06ce43d/skills/scikit-learn) | `06ce43d` |
| `matplotlib` | [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/06ce43d/skills/matplotlib) | `06ce43d` |
| `pydicom` | [K-Dense-AI/scientific-agent-skills](https://github.com/K-Dense-AI/scientific-agent-skills/tree/06ce43d/skills/pydicom) | `06ce43d` |
| `webapp-testing` | [anthropics/skills](https://github.com/anthropics/skills/tree/c82f95b/skills/webapp-testing) | `c82f95b` |
| `test-driven-development` | [obra/superpowers](https://github.com/obra/superpowers/tree/22f0b46/skills/test-driven-development) | `22f0b46` |
| `systematic-debugging` | [obra/superpowers](https://github.com/obra/superpowers/tree/22f0b46/skills/systematic-debugging) | `22f0b46` |
| `writing-plans` | [obra/superpowers](https://github.com/obra/superpowers/tree/22f0b46/skills/writing-plans) | `22f0b46` |
| `ui-ux-pro-max` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill/tree/2201485/.claude/skills/ui-ux-pro-max) (MIT) | `2201485` (dipasang 2026-12-16; skrip Python tanpa akses jaringan/subprocess, hanya membaca CSV lokal) |

## Terpasang di level user (bukan di repo ini)

Dipasang pada 2026-12-12 di `C:\Users\Glen\.claude\`, jadi tidak ikut ter-commit.

| Skill | Sumber | Cara pasang |
|---|---|---|
| `graphify` | [Graphify-Labs/graphify](https://github.com/Graphify-Labs/graphify) (paket PyPI `graphifyy` 0.9.129) | `pip install graphifyy` lalu `graphify install` |
| `ponytail` | [DietrichGebert/ponytail](https://github.com/DietrichGebert/ponytail) (MIT) | `/plugin marketplace add DietrichGebert/ponytail`, lalu `/plugin install ponytail@ponytail`. Dijalankan sendiri oleh pengguna; terkonfirmasi terpasang (skill `ponytail:*` muncul di sesi). |

Catatan: `graphify` menulis `graphify-out/` ke folder yang dianalisis. Jangan jalankan pada data pasien/CXR dan jangan commit `graphify-out/` bila berisi isi yang tidak boleh dibagikan (AGENTS.md §5).

## Sengaja tidak dipasang

- `next-best-practices` (vercel-labs/next-skills): sudah dipensiunkan. Next.js 16.3+ membuat `AGENTS.md`/`CLAUDE.md` sendiri saat `next dev`, dan dokumentasinya dibundel di `next/dist/docs/`.
- `hf-cli` (huggingface/skills): deskripsinya memicu skill untuk hampir semua tugas ML, dan instalasinya memakai `curl | bash`. Untuk proyek ini cukup memakai `huggingface_hub` dari Python.
- `pytorch-lightning` (K-Dense): training proyek ini memakai PyTorch biasa (PRD §6.5); skill ini cenderung mendorong refactor ke Lightning.

## Cara memperbarui

Clone ulang repo sumber, bandingkan (diff) dengan folder di sini, baca perubahannya, lalu salin. Jangan memasang skill dari sumber yang belum dibaca isinya.
