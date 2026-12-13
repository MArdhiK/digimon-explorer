# Publikasi GitHub dan pembaruan dataset

PBIX utama: `powerbi_report/Digimon-v5.pbix` (sekitar 49 MiB).
Dataset laporan: `powerbi_report/data/`. Dataset normalisasi dan riwayat:
`powerbi_data/`. File PBIX tetap merupakan snapshot; pengguna perlu Refresh
setelah mengatur folder sumber. Pipeline tidak membuka atau menyimpan PBIX.

## Status saat ini

Kode pipeline, workflow GitHub, dan Worker penjadwal Cloudflare sudah terpasang.
Repositori GitHub: https://github.com/MArdhiK/digimon-explorer.
Jadwal aktif: **1 Juni dan 1 Desember, pukul 09.17 WIB**. Jadwal berikutnya:
**1 Juni 2027**. Komputer lokal tidak perlu menyala untuk menjalankannya.

Pada 13 Desember 2026, uji handler melalui remote preview Cloudflare dengan
Secret tersimpan berhasil memicu run GitHub berikut:
https://github.com/MArdhiK/digimon-explorer/actions/runs/49118851602.
Run tersebut menyelesaikan pengolahan, validasi, dan publikasi dataset dengan
status **success**, sehingga alur Cloudflare sampai GitHub telah diuji lengkap.
Uji ini memakai akses sementara terautentikasi yang kedaluwarsa dalam lima menit;
preview sudah dihentikan dan versi produksi tetap `8101bb5b`. Waktu eksekusi cron
sesuai tanggal kalender belum diamati karena jadwal pertama masih akan datang.
Secret `GITHUB_TOKEN` tersimpan di Cloudflare, bukan di repositori.

Pantau hasil lewat GitHub Actions dan `refresh_summary.json`. Perbarui token
GitHub di Secret Cloudflare sebelum masa berlakunya habis (tanggal yang disarankan
saat setup: 13 Desember 2027). Menjalankan workflow secara manual di GitHub
tidak memerlukan perubahan jadwal Cloudflare.

Halaman umum `Trailmon` tidak memiliki species infobox pada snapshot tersimpan.
Scraper mencatatnya di `skipped_pages` dan tetap menyertakan spesies Trailmon
individual. Pengecualian ini hanya berlaku untuk halaman tepat `Trailmon` dengan
error tanpa infobox; bila halaman memperoleh infobox, ia akan diproses biasa.
Halaman lain yang tidak dapat diparsing tetap menghentikan publikasi.
Koreksi QC001 di `data_corrections.csv` juga mengunci revisi Monzaemon;
jika sumber berubah, tinjau bukti dan perbarui aturan sebelum menjalankan ulang.

## 1. Periksa hasil lokal

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_refresh_dataset tests.test_incremental_wiki -v
# Latihan offline, tidak mengganti dataset aktif:
.\.venv\Scripts\python.exe -u refresh_dataset.py --from-snapshot
```

Latihan mengizinkan pembacaan snapshot lama yang memiliki error agar bagian
pengolahan dapat diuji; bukan sertifikasi bahwa scraping lengkap. Snapshot
dengan error tidak boleh dipublikasikan. Setiap run disimpan di
`.refresh-runs/` untuk diagnosis; folder ini tidak diunggah ke GitHub.

Run live (mengambil seluruh sumber, dapat berlangsung lama):

```powershell
.\.venv\Scripts\python.exe -u refresh_dataset.py
# Setelah siap memperbarui dataset lokal:
.\.venv\Scripts\python.exe -u refresh_dataset.py --publish
```

Secara default, setiap run memulihkan `scraper_state/snapshot.zip` ke folder kerja
terpisah. Daftar kategori selalu diambil ulang. Metadata artikel diperiksa per
40 judul melalui API: page ID, revisi, dan `touched` dibandingkan dengan snapshot.
Hanya isi artikel baru/berubah yang diunduh; record spesies, HTML, dan preview lama digunakan ulang
untuk artikel yang tidak berubah. Grup dan chart DigiFuse mengikuti aturan sama.
Daftar chart ditemukan ulang dari halaman indeks; redirect ke anggota grup
diperiksa ulang lewat metadata berkelompok. Semua tabel Power BI tetap dibangun
ulang secara lokal dari gabungan data lengkap.

Snapshot awal dibuat dari data yang sudah dimiliki, bukan scraping penuh baru.
Pemeriksaan pertama memakai revisi dalam HTML tersimpan dan mulai mencatat
`touched`; pemeriksaan selanjutnya juga mendeteksi invalidasi template melalui
nilai tersebut. Penggantian berkas gambar pada URL yang sama tanpa perubahan
metadata artikel belum diperiksa terpisah. Gambar pada URL baru diunduh otomatis.

Pipeline menghentikan publikasi jika scraper gagal,
aturan koreksi kedaluwarsa, pembuatan thumbnail gagal, struktur CSV report berubah,
atau ID spesies lama menghilang. Penambahan spesies dan perubahan isi didukung;
perubahan struktur sumber/laporan memerlukan peninjauan. Tidak ada pipeline
scraping yang dijamin berjalan selamanya tanpa perawatan.

Thumbnail dibuat langsung dari gambar hasil scraping; konversi seluruh gambar
ke PNG resolusi penuh tidak diperlukan untuk refresh PBIX. Path gambar mentah
di tabel Digimon disimpan relatif terhadap akar proyek agar perubahan folder
runner tidak dihitung sebagai perubahan data pada setiap run.
Run pertama setelah perubahan ini dapat mencatat banyak perubahan `image_path`
karena migrasi dari path absolut lama ke path relatif; itu bukan Digimon baru.
Referensi `evidence_file` pada Alias/AliasEvidence juga memakai path relatif
`full_output/cache/...` atau `groups_output/cache/...` agar nama folder runner
tidak menciptakan perubahan palsu. Migrasi dari referensi absolut lama dapat
muncul sekali dalam DatasetChanges pada pembaruan berikutnya.

Snapshot menyimpan preview kecil, bukan gambar sumber resolusi penuh. Setelah
validasi berhasil, snapshot dan dataset di-commit bersama agar run berikutnya
menggunakan baseline yang sama. Snapshot dibatasi 95 MiB; jika terlampaui,
publikasi dihentikan agar paket dapat dipecah terlebih dahulu.

Untuk membuat baseline awal dari raw data lokal (sudah dilakukan pada proyek ini):

```powershell
.\.venv\Scripts\python.exe -m scripts.scraper_state --seed
```

Untuk audit yang memang memerlukan unduhan ulang seluruh sumber:

```powershell
.\.venv\Scripts\python.exe -u refresh_dataset.py --full
```

## 2. Buat repositori dan unggah proyek

Di GitHub, buat repositori kosong bernama misalnya `digimon-explorer`.
Jangan tambahkan README saat membuatnya karena proyek ini sudah memiliki README.
Gunakan Git CLI atau GitHub Desktop; unggah lewat Git agar PBIX ikut terunggah.
Contoh dari PowerShell di folder proyek:

```powershell
git init -b main
git add .
git status --short
git diff --cached --stat
git commit -m "Initial Digimon Explorer project"
git remote add origin https://github.com/MArdhiK/digimon-explorer.git
git push -u origin main
```

Periksa daftar sebelum commit. Lewati inisialisasi dan penambahan remote jika sudah dilakukan.
`.gitignore` menyertakan PBIX v5 dan mengecualikan versi lama, backup,
virtual environment, folder raw cache terpisah, gambar resolusi penuh, dan pengaturan Desktop.
Dataset siap pakai dan snapshot terkompresi tetap disertakan; thumbnail sudah berada di CSV report.
Appmon tidak menjadi input laporan Digimon ini dan tidak dijalankan pipeline.
Persyaratan GitHub untuk file besar:
https://docs.github.com/en/repositories/working-with-files/managing-large-files

## 3. Uji pembaruan di GitHub

1. Buka repositori > Actions > **Refresh Digimon dataset** > **Run workflow**.
2. Tunggu sampai langkah scraping, validasi, dan commit selesai.
3. Periksa commit baru dan `refresh_summary.json` untuk waktu, versi, dan perubahan.
4. Jika gagal, periksa log Actions dan artifact `refresh-diagnostics`.

Bagian `scraping` pada ringkasan mencatat jumlah permintaan metadata, artikel
tetap sama, daftar baru/berubah, serta jumlah unduhan artikel dan gambar untuk
setiap sumber. Run pertama dapat lebih lama bila banyak revisi berubah sejak
snapshot awal. Hindari memulai run baru selama run lama masih berjalan.

Workflow memerlukan izin `contents: write`. Kebijakan organisasi atau proteksi
branch dapat memblokir push bot; jika itu terjadi, sesuaikan alur publikasi dengan
kebijakan repositori. Push ditolak jika branch bergerak selama run; workflow
tidak memaksa atau menimpa commit lain. Jalankan ulang setelah menyelesaikannya.

## 4. Aktifkan jadwal cloud setelah uji manual berhasil

Contoh siap konfigurasi ada di `automation/scheduler/`: Cloudflare Worker yang
hanya memanggil GitHub API. Scraping tetap berjalan di runner GitHub.
Pemicu eksternal dipakai karena workflow terjadwal repositori publik bisa
dinonaktifkan setelah 60 hari tanpa aktivitas:
https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows

1. Buat akun Cloudflare jika belum ada; siapkan Node.js/npm untuk deploy Wrangler.
   Pada akun baru, buka **Workers & Pages** di dashboard setidaknya sekali untuk
   menginisialisasi subdomain `workers.dev`. Jika Cloudflare meminta nama subdomain,
   pilih nama yang tersedia. Tidak perlu membeli domain atau mengaktifkan URL
   publik Worker. Tanpa inisialisasi ini, pemasangan cron dapat gagal dengan kode
   10063 meskipun kode Worker sudah berhasil diunggah.
2. Ubah `GITHUB_OWNER`, `GITHUB_REPO`, dan `GITHUB_BRANCH` di `wrangler.jsonc`.
3. Di GitHub, buat fine-grained personal access token untuk **repositori ini saja**,
   dengan repository permission **Actions: Read and write**. Pilih masa berlaku
   yang mencakup jadwal berikutnya dan catat pengingat rotasi token.
4. Jalankan dari folder proyek:

```powershell
Set-Location automation/scheduler
# Windows: simpan OAuth di keychain; modul ini diperlukan oleh Wrangler.
npm.cmd install -g @napi-rs/keyring@1.3.0
npx.cmd --yes wrangler@4 login --use-keyring --scopes account:read user:read workers:write workers_scripts:write
npx.cmd --yes wrangler@4 deploy
npx.cmd --yes wrangler@4 secret put GITHUB_TOKEN
```

Masukkan token hanya ketika diminta oleh perintah secret; jangan simpan di kode
atau kirim ke chat. Penjadwal tidak memerlukan token untuk menulis isi repositori;
workflow memakai GITHUB_TOKEN bawaan Actions untuk commit dataset.

Alternatif tanpa memasukkan token di terminal: pilih Worker
`digimon-dataset-scheduler` di Cloudflare > **Settings > Variables and Secrets >
Add**, pilih tipe **Secret**, isi nama `GITHUB_TOKEN`, tempel token GitHub sebagai
nilainya, lalu simpan/deploy. Nilai token tidak boleh dimasukkan sebagai variabel
Plaintext atau dikirim lewat chat. Token hanya memerlukan akses Actions read/write
untuk repositori `digimon-explorer`; izin Contents write tidak diperlukan.

Jadwal contoh `17 2 1 6,12 *`: setiap **1 Juni dan 1 Desember, pukul 09.17 WIB**
(02.17 UTC), selang enam bulan kalender. Jika diaktifkan Desember 2026 setelah
tanggal 1, jadwal berikutnya adalah **1 Juni 2027**. Ubah cron bila ingin tanggal lain.
Uji scheduled handler di Cloudflare setelah secret tersedia, lalu pastikan run
baru muncul di GitHub Actions. Worker hanya membuktikan dispatch berhasil;
keberhasilan dataset diperiksa dari hasil workflow GitHub. Aktifkan notifikasi
kegagalan Actions di akun GitHub dan pantau masa berlaku token.

Referensi:
https://developers.cloudflare.com/workers/configuration/cron-triggers/
https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event

## 5. Cara orang lain memakai laporan

1. Unduh seluruh repositori dengan **Code > Download ZIP**, lalu ekstrak.
2. Buka `powerbi_report/Digimon-v5.pbix` di Power BI Desktop.
3. Buka **Transform data**. Pilih query `DataRoot`.
4. Pada formula bar, ganti nilai teks dengan folder akar hasil ekstrak, misalnya
   `"C:/Users/Nama/Downloads/digimon-explorer-main"`. Folder ini harus berisi
   `powerbi_data` dan `powerbi_report`, bukan menunjuk langsung ke folder `data`.
   Jika formula bar tersembunyi, aktifkan lewat View > Formula bar.
5. Pilih **Close & Apply**, lalu **Refresh** dan **Save**.

`DataRoot` sudah ada sebagai satu shared query. Jika tidak tampil pada Manage
Parameters, gunakan query tersebut di Power Query; tidak perlu mengatur setiap
CSV satu per satu. PBIX di repositori masih menampilkan snapshot lama sebelum
Refresh. Setelah pengunduhan berikutnya, gunakan dataset dari versi yang sama
dengan kode/report di repositori. Bandingkan waktu pembaruan melalui
`refresh_summary.json` setelah run cloud pertama berhasil.
