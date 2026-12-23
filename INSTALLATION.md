# ΛΞTHERBØT — Donation Nexus V2.1 Deployment & Cutover Guide

## 1. Status Kesiapan
Donation Nexus V2.1 **BELUM `PRODUCTION-READY`** sebelum pengujian runtime langsung dilakukan pada:
1. Reverse proxy HTTPS di depan `python3 -m donation.gateway` (`/health`, `/webhook/saweria`, `/webhook/sociabuzz`).
2. Webhook Saweria asli (Test Notification + transaksi nyata).
3. Webhook SociaBuzz TRIBE asli — **STATUS: `UNVERIFIED`** (header token & key payload belum terkonfirmasi dari Test Notification asli).
4. Delivery Discord live (termasuk multi-guild & auto-flush saat bot restart).
5. Pengukuran RAM/CPU proses bot + gateway pada hosting target (FadeHost Free Plan `256 MB` RAM).

**Jangan matikan CIEL** sebelum seluruh 5 verifikasi di atas lulus.

## 2. Topologi Deployment (Wajib Dipahami)
- **Single-host lokal (DIDUKUNG):** SQLite WAL (`DONATION_DB_PATH`) **hanya aman** jika proses `donation.gateway` dan proses Discord bot berjalan pada **host yang sama** dan berbagi **persistent volume lokal yang sama** (contoh: `/data/app/donation_nexus.db`).
- **Multi-host / volume berbeda (DILARANG pakai SQLite bersama):** **Jangan** pernah menaruh `donation_nexus.db` di NFS, SMB, atau network filesystem. Jika gateway dan bot berada di host berbeda, gateway harus meneruskan event via HTTPS API internal yang terautentikasi ke layanan/bot (bukan share file SQLite).

## 3. Jaminan Pengiriman & Keterbatasan
- Model pengiriman: **At-Least-Once Delivery** (BUKAN *exactly-once*).
- Discord API (`POST /channels/{id}/messages`) tidak menyediakan idempotency key lintas-retry.
- Jika koneksi putus/timeout atau bot crash **setelah** Discord menerima pesan tetapi **sebelum** `discord_message_id` tersimpan ke SQLite, pengiriman ulang setelah lease berakhir (`120s`) dapat menghasilkan **pesan duplikat**.
- Setiap embed menyertakan **ID Transaksi** agar admin mudah mendeteksi duplikasi visual tanpa kehilangan data transaksi.

## 4. Environment Variables

| Variabel | Wajib | Default | Keterangan |
| --- | --- | --- | --- |
| `DONATION_DB_PATH` | Opsional | `donation_nexus.db` | Path lokal ke file SQLite WAL Donation Nexus (terpisah dari DB ekonomi AETH). |
| `SAWERIA_STREAM_KEY` | Ya (Saweria) | — | Stream key untuk verifikasi HMAC-SHA256 `Saweria-Callback-Signature`. Jangan pernah di-log. |
| `SOCIABUZZ_WEBHOOK_TOKEN` | Ya (SociaBuzz) | — | Token rahasia webhook SociaBuzz TRIBE. |
| `SOCIABUZZ_TOKEN_HEADER` | Ya (SociaBuzz) | — | Nama header token (wajib eksplisit, tidak ada tebakan default). |
| `DONATION_GATEWAY_HOST` | Opsional | `127.0.0.1` | Host bind gateway (letakkan di belakang reverse proxy HTTPS). |
| `DONATION_GATEWAY_PORT` | Opsional | `8787` | Port bind gateway aiohttp. |
| `DONATION_OUTBOX_INTERVAL_SECONDS` | Opsional | `15` | Interval worker auto-flush outbox pada proses bot (min `5s`). |
| `DONATION_OUTBOX_BATCH_LIMIT` | Opsional | `10` | Jumlah maksimum delivery per siklus flush (`1..50`). |
| `DONATION_OUTBOX_CONCURRENCY` | Opsional | `2` | Batas pengiriman paralel worker (`1..4`). |
| `DONATION_REPLAY_WINDOW_SECONDS` | Opsional | `0` | `0` = nonaktif (webhook telat tidak ditolak). `UNIQUE(provider, transaction_id)` tetap guard utama. |
| `DONATION_SUPPORT_URL` | Opsional | — | Fallback URL tombol Support Developer jika server belum mengatur `/donationadmin supporturl`. |

## 5. Command Admin (`/donationadmin`)
Semua operasi sensitif memeriksa `OWNER_USER_ID` atau permission `Administrator`.
- `/donationadmin panel` — ringkasan channel, tema, stats Real/Test, antrean delivery per guild, status provider (SociaBuzz: `UNVERIFIED`).
- `/donationadmin channel <#ch>` — atur channel notifikasi donasi server ini.
- `/donationadmin supporturl <url>` — atur URL tombol Support Developer khusus server ini.
- `/donationadmin provider <saweria|sociabuzz> <on|off>` — aktifkan/nonaktifkan provider.
- `/donationadmin theme <tema>` — ubah tema kartu PNG.
- `/donationadmin queue` — ringkasan `pending`, `processing`, `sent`, `failed`, `skipped` + daftar gagal terbaru.
- `/donationadmin detail` — detail status per guild (15 delivery terbaru, `error_type`, `discord_message_id`).
- `/donationadmin retry [batas]` — retry **hanya** delivery `failed` (batas `1..50`, default `20`); **tidak pernah** mengirim ulang `sent`.
- `/donationadmin testnotif` — kirim notifikasi uji internal (`source='internal_test'`, tidak masuk statistik produksi).

## 6. Menjalankan Gateway Mandiri
```bash
python3 -m donation.gateway
```
Endpoint:
- `GET /health` → `200 OK` (`503` saat shutdown)
- `POST /webhook/saweria`
- `POST /webhook/sociabuzz`

## 7. Cutover Checklist (Sebelum Matikan CIEL)
1. `GET /health` via HTTPS mengembalikan `200 OK`.
2. Saweria Test Notification masuk DB (`source='webhook'`), terkirim ke Discord, `discord_message_id` tersimpan.
3. SociaBuzz TRIBE Test Notification asli terverifikasi (header & JSON dikirim ke dev untuk hapus label `UNVERIFIED`).
4. Webhook duplikat ditolak idempotent (`status='duplicate'`, tidak ada pesan kedua).
5. Restart bot saat ada delivery `pending` → auto-flush mengirim otomatis tanpa intervensi manual.
