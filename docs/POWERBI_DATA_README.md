# Dataset Digimon untuk Power BI

Jalankan dari folder proyek:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m scripts.prepare_powerbi
# Opsional: ubah jumlah pilihan bertahap (2 sampai 10):
.\.venv\Scripts\python.exe -X utf8 -m scripts.prepare_powerbi --path-stages 6
.\.venv\Scripts\python.exe -X utf8 -m unittest tests.test_prepare_powerbi -v
```

Hasil disimpan di `powerbi_data/`. Script bekerja offline dari snapshot yang
sudah tersimpan dan tidak mengubah hasil scraping. CSV memakai UTF-8 BOM.
Opsi `--output` menentukan folder hasil lain. Rerun menulis ulang file hasil
dengan nama yang sama. Tidak ada proses scraping baru dalam langkah ini.

## Tabel

| File CSV | Satu baris mewakili | Kunci / penggunaan |
| --- | --- | --- |
| Digimon | Satu artikel spesies | `digimon_id`, ID berdasarkan page ID wiki |
| DigimonProperty | Satu nilai properti Digimon | `digimon_id`, `property_type`, `value`; level, tipe, atribut, family, dan field tambahan tetap dipertahankan |
| DigimonAttack | Satu serangan | Digimon, posisi, nama, deskripsi |
| Group | Satu nama grup | `group_id`; `detail_status` membedakan artikel grup dari grup yang hanya tercatat di infobox spesies |
| DigimonGroup | Satu bukti hubungan grup dengan Digimon | Jenis hubungan, section, dan sumber dipertahankan |
| DigimonVariation | Satu hubungan variasi terarah | `digimon_id` ke `variation_id`; tidak diartikan sebagai evolusi |
| Digivolution | Satu hubungan evolusi terarah yang dapat dicocokkan | `from_id` ke `to_id`; nama tujuan, gambar dan sumber sudah disertakan |
| RelationshipEvidence | Satu pernyataan hubungan dari infobox | Teks asli, jenis hubungan, target jika cocok, dan sumber; mencakup hubungan bersyarat yang belum diuraikan |
| FusionRecipe | Satu resep pada satu lokasi sumber | `recipe_id`, hasil, jumlah bahan, status, catatan, revisi dan sumber |
| FusionIngredient | Satu posisi bahan dalam resep | `recipe_id` dan `ingredient_position`; ID bahan boleh kosong jika belum cocok |
| FusionPair | Satu kombinasi pilihan pertama, kedua, dan hasil | Kedua urutan tersedia; nama dan URL gambar hasil sudah disertakan |
| FusionPairEvidence | Satu bukti resep untuk kombinasi dua pilihan | Menghubungkan pasangan dengan `recipe_id` |
| Alias | Satu alias dengan bukti resolusi wiki tersimpan | Tidak memakai perkiraan kemiripan nama |
| AliasEvidence | Satu bukti alias dari infobox tersimpan | Nama Jepang yang diromanisasi atau label tautan eksplisit, sumber dan revisi |
| DigimonSearch | Satu nama utama atau alias pencarian | `search_name` ke `digimon_id`; misalnya Omegamon ke Omnimon |
| ConditionalEvolution | Satu hubungan evolusi dengan syarat tertulis | Asal/tujuan sudah cocok, tetapi `requirements` belum diuraikan atau dipastikan |
| EvolutionPath | Satu jalur sederhana dari suatu Digimon | Default enam kolom pilihan, setiap tahap berisi ID, nama dan gambar |
| EvolutionCycleEdge | Satu edge yang akan mengulang Digimon dalam suatu jalur | Diblokir dari perluasan jalur; bukan pernyataan bahwa hubungan sumber salah |
| AppliedCorrection | Satu koreksi aktif yang berhasil diterapkan | Alasan, revisi sumber, nilai sebelum/sesudah dan tindakan |
| EvolutionContextReview | Satu pasangan dengan bukti biasa sekaligus bukti bersyarat | Perlu pemeriksaan konteks sebelum dianggap sebagai evolusi tanpa syarat |
| ReverseEvolution | Satu pilihan tujuan dan satu bentuk sebelumnya | Membalik arah pencarian, tanpa membalik makna evolusi |
| ReverseFusion | Satu bahan dalam satu resep untuk hasil yang dipilih | Kelompokkan dengan recipe_id agar bahan dari resep berbeda tidak tercampur |
| SampleValidation | Satu pemeriksaan contoh terhadap HTML sumber tersimpan | Pemeriksaan sumber lokal, bukan verifikasi independen kanon/game |
| ImageAsset | Satu manifest aset untuk Digimon atau grup | Format sumber, PNG terverifikasi, checksum, ukuran, status URL |
| DatasetChanges | Satu entitas yang berubah dari versi sebelumnya | Tabel, kunci, jenis perubahan, isi sebelum/sesudah |
| ReviewIssues | Satu temuan yang perlu ditinjau | Termasuk warning scraping, hubungan belum cocok dan data kosong |

Tabel bukti dapat memuat beberapa baris untuk hubungan yang sama karena sumber
berbeda. `FusionPair` dan `Digivolution` sudah menghapus pengulangan kombinasi.
`DigimonGroup` mencakup kandidat, bentuk alternatif, dan hubungan lain sesuai
`membership_type`. Untuk menampilkan anggota, pilih jenis hubungan yang sesuai;
jangan menganggap semua baris sebagai anggota biasa.

## Aturan pembersihan

- Spasi berlebih dan Unicode dinormalisasi. Nama, tanda kurung, warna, mode dan
  bentuk X tidak digabung otomatis. Kapitalisasi tetap dipertahankan.
- Pencocokan spesies menggunakan nama/judul artikel yang tepat atau bukti
  page ID/redirect dalam cache. Saran spesies untuk halaman karakter tidak
  dipakai sebagai pengganti otomatis. Alias yang belum memiliki bukti tetap
  menjadi temuan audit.
- Nama Jepang yang diromanisasi di judul infobox dan label tautan eksplisit ke
  spesies dikenal dapat menjadi alias. Alias yang menunjuk ke beberapa spesies
  atau bertabrakan dengan nama utama spesies lain ditolak dan dicatat sebagai
  `ambiguous_alias`. Nama utama tetap memiliki prioritas. Cache artikel spesies
  menjadi input tambahan bagi proses ini.
- Grup yang disebut di infobox tetapi tidak memiliki baris dalam dataset grup
  mendapat baris minimal. Deskripsi dan gambarnya tetap kosong.
- Evolusi biasa hanya dibentuk dari `prior_forms` dan `next_forms` yang targetnya
  cocok secara tepat. `prior_forms` dibalik arahnya menjadi asal ke tujuan.
- Gabungan eksplisit `A + B` pada `prior_forms` menjadi resep jika semua bahannya
  cocok tepat dengan spesies. Jumlah bahan dapat lebih dari dua. Teks bersyarat
  seperti `(w/ ...)`, item, manusia, dan kolektif tidak diuraikan otomatis.
- Hubungan bersyarat dengan awalan nama yang cocok dipisahkan ke
  ConditionalEvolution. Syarat tetap utuh dan hubungan tersebut belum masuk
  Digivolution maupun EvolutionPath. RelationshipEvidence membedakan resep
  gabungan yang sudah cocok, syarat tambahan, gabungan belum cocok, referensi
  chart, dan nama yang belum ditemukan.
- Resep chart yang bahan/hasilnya belum cocok, mengandung kuantitas `Multiple`,
  tanda `?`, daftar komponen yang dinyatakan bukan resep lengkap, atau kurang
  dari dua bahan tidak masuk ke tabel pasangan. Semua tetap ada di FusionRecipe.
- Status `matched` berarti nama peserta dan hasil berhasil dicocokkan menurut
  aturan tersebut, bukan verifikasi independen atas kebenaran sumber.
- Tidak dibuat urutan level tunggal secara paksa. Satu Digimon bisa memiliki
  beberapa level/atribut dan satu pasangan fusion dapat memiliki beberapa hasil.

## Batas cakupan dan audit

`audit_report.json` mencatat jumlah baris, temuan, validasi kunci, error laporan
scraper, checksum input utama dan fingerprint cache yang digunakan untuk alias.
`ReviewIssues.csv` menyimpan detail per
temuan. Jumlah temuan bukan jumlah Digimon bermasalah: satu Digimon dapat memiliki
beberapa warning, termasuk deskripsi serangan yang tidak tersedia.

Data evolusi berasal dari infobox lintas konteks. Kolom `context` memakai
`species_infobox_unspecified`, karena infobox tidak menyediakan konteks game/anime
per hubungan. Dataset ini belum menjadi daftar jalur sah untuk satu game tertentu.
Hubungan bersyarat yang belum diuraikan membuat cakupan tabel evolusi belum lengkap.
Laporan scraping spesies masih mencatat kegagalan artikel Trailmon. Script
pembersihan tidak memperbaiki sumber yang gagal atau mengisi data rekaan.

Resep berasal dari DigiFuse Charts dan gabungan eksplisit pada prior forms.
Cakupan tersebut tidak membuktikan bahwa semua jenis fusion/Jogress sudah lengkap.
Nama hasil contoh WarGreymon + MetalGarurumon adalah **Omnimon** sesuai data.
**Omegamon** tersedia sebagai alias pencarian dengan bukti nama di infobox.

`image_url` mempertahankan URL sumber. `image_path` menunjuk file lokal hasil
scraping dan `image_exists` memeriksa keberadaannya saat build. File lokal belum
menjadi URL publik; penyiapan gambar untuk Power BI Service tetap perlu dilakukan.

## Penggunaan awal di Power BI

Untuk halaman Fusion sederhana, gunakan `first_name` dan `second_name` dari
**FusionPair yang sama** sebagai slicer, dan `result_name`/`result_image_url`
sebagai hasil. Atur single select dan arah interaksi saat membuat report.
Jika satu pasangan mempunyai beberapa hasil, tampilkan semuanya atau tambahkan
pemilihan konteks yang didukung data. Tabel ini mengurangi kebutuhan DAX karena
pasangan, urutan terbalik, nama dan gambar sudah disiapkan.

Untuk menjelajah satu langkah evolusi, gunakan `from_name` dan `to_name` dari
Digivolution. Untuk beberapa langkah, gunakan `stage_1_name` sampai
`stage_6_name` dari **EvolutionPath yang sama**. Setiap Digimon boleh menjadi
titik awal, sehingga Agumon dapat dipilih pada tahap pertama tanpa harus mulai
dari bentuk terkecil. Setiap langkah harus ada di Digivolution. Enam pilihan
berarti maksimal lima perpindahan evolusi, bukan enam level wajib.

Jalur pendek diberi kolom kosong pada tahap berikutnya. Tidak ada teks
"tidak memiliki evolusi" yang disisipkan sebagai Digimon fiktif. Atur filter
kosong pada slicer dan pastikan interaksi hanya mengalir dari pilihan lebih awal
ke pilihan sesudahnya. Penggantian pilihan awal tetap memerlukan pengaturan
reset pilihan lanjutan pada tahap pembuatan report.

Jalur tidak mengulang ID Digimon. `termination_reason` berisi `leaf` jika tidak
ada kelanjutan dalam data yang digunakan, `cycle_blocked` jika kelanjutannya
mengulang ID, atau `depth_limit` jika masih ada kelanjutan di luar batas tahap.
`leaf` bukan kepastian bahwa spesies itu tidak dapat berevolusi dalam semua
media. Cabang yang akan berulang dilewati sementara cabang lain tetap ditelusuri.
Default batas 250.000 baris menghasilkan error sebelum file hasil ditulis bila
terlampaui, bukan pemotongan diam-diam. Ubah dengan `--path-limit` bila perlu.

Jalur ini menyambung edge lintas konteks wiki. Keberadaan setiap langkah di data
belum membuktikan bahwa seluruh rangkaian sah pada satu game/anime yang sama.
Hubungan tidak dipaksa selalu naik level dan syarat yang belum diuraikan tetap
dikecualikan. Konteks per media memerlukan data tambahan.

`context_review_count` menghitung langkah dalam jalur yang juga memiliki bukti
bersyarat. `context_status=mixed_condition_evidence` menandai jalur tersebut.
Nilai nol tetap memakai `media_context_unspecified`, bukan status "terverifikasi".
Filter ini dapat dipakai untuk menyembunyikan jalur dengan perbedaan persyaratan
sambil mempertahankan seluruh bukti sumber. Contoh: WarGreymon ke Omnimon muncul
sebagai prior form biasa pada halaman Omnimon, sedangkan halaman WarGreymon
mencantumkan MetalGarurumon sebagai syarat.

DigimonSearch menyertakan nama utama serta alias. Pencarian berbasis alias dapat
memfilter katalog melalui `digimon_id`. Menghubungkannya ke beberapa peran dalam
halaman fusion/jalur memerlukan pengaturan model saat report dibuat.

## Koreksi yang dapat diterapkan ulang

`data_corrections.csv` berada di folder proyek, terpisah dari hasil scraping.
Hanya baris `status=approved` yang diterapkan. Setiap koreksi wajib mempunyai ID,
ID Digimon, field, nilai lama yang cocok tepat satu kali, revisi sumber yang
diharapkan, alasan, dan URL bukti. `exclude_value` mempertahankan teks di
RelationshipEvidence dengan status `excluded_by_correction` dan mengeluarkannya
dari pemrosesan. `replace_value` mengganti satu nilai pada salinan data saat build.
Nilai sebelum/sesudah tetap tersedia di AppliedCorrection. File mentah tidak berubah.
Revisi/nilai yang tidak lagi cocok menghentikan build agar koreksi lama tidak
diterapkan diam-diam pada snapshot baru.

Koreksi awal QC001 mengecualikan `Lilithmon[citation needed]` pada next forms
Monzaemon revisi 678332. Ini merupakan penahanan hubungan dengan dukungan sumber
yang belum jelas, bukan pernyataan bahwa hubungan tersebut mustahil. Menghapus
teks penanda saja akan membuat hubungan itu tampak tanpa syarat dan didukung,
sehingga langkah tersebut sengaja tidak dilakukan.

## Versi dan perubahan

Setiap build menyimpan snapshot tabel inti dalam `powerbi_data/history/` dengan
ID berdasarkan hash isi. `latest.json` menunjuk versi aktif dan rekaman transisi
yang digunakan. Perubahan dicatat per entitas sebagai added, removed, atau changed
di DatasetChanges. Nilai angka di snapshot dibandingkan sebagai teks konsisten
agar pembacaan ulang CSV tidak menciptakan perubahan palsu.

Build pertama tanpa hasil sebelumnya menjadi baseline tanpa daftar tambahan
untuk seluruh dataset. Jika hasil CSV lama sudah ada, script membuat snapshot
pembanding dari hasil itu. Rerun versi yang sama mempertahankan daftar perubahan
transisinya. Kembali ke versi terdahulu dicatat sebagai transisi dari versi yang
sedang aktif. Snapshot lama tidak dihapus. Simpan folder history saat memindahkan
proyek; file mentah/cache tetap diperlukan bila ingin mengulang proses lama.

Versi melacak tabel inti, resep/bahan, alias dan koreksi. Tabel jalur yang dapat
dibentuk ulang, laporan audit dan paket gambar tidak menjadi bagian identitas
versi. Perubahan jumlah tahap jalur tetap dicatat dalam audit_report. Manifest
gambar dicatat sebagai checksum input saat tersedia.

## Gambar untuk Power BI

File lokal hasil scraper berformat WebP. Microsoft mencantumkan BMP, JPG, JPEG,
GIF, PNG dan SVG untuk Image URL pada visual tabel/matrix/slicer. Paket berikut
menyediakan salinan PNG, tanpa mengganti gambar mentah:

```powershell
# Memerlukan Pillow; Python sistem pada lingkungan ini sudah menyediakannya.
python -X utf8 -m scripts.prepare_image_assets
# Setelah manifest gambar selesai, gabungkan manifest ke dataset:
.\.venv\Scripts\python.exe -X utf8 -m scripts.prepare_powerbi
```

Paket `powerbi_assets/` memakai nama ID stabil seperti `D2886.png`. Manifest
menyimpan format aktual, ukuran piksel, checksum sumber/hasil dan lokasi PNG.
Setiap PNG dibuka kembali dan dibandingkan piksel RGBA-nya dengan hasil decode
sumber. Gambar hilang/rusak dicatat dan tidak diganti dengan gambar spesies lain.
Ini adalah pemeriksaan teknis berkas, bukan pemeriksaan manual seluruh ilustrasi.

Untuk deployment, unggah PNG ke lokasi yang dipilih, lalu jalankan script gambar
dengan `--base-url` berisi URL folder HTTPS tersebut. Opsi itu hanya menyusun URL;
tidak mengunggah berkas atau menguji akses jaringan. Status berubah menjadi
`url_assigned_not_network_verified`, sehingga tidak mengklaim file sudah tersedia.
Jalankan ulang prepare_powerbi setelah manifest diperbarui.

Kolom image_url pada tabel utama masih mempertahankan URL sumber wiki. Gunakan
ImageAsset.image_url untuk aset milik proyek setelah lokasi hosting siap. Jangan
menganggap png_path sebagai Image URL publik. Lokasi hosting belum ditentukan,
dan akses tanpa login maupun akses OneLake yang sesuai perlu diperiksa pada
lingkungan report yang akan dipakai.

Rujukan: [Persyaratan gambar Power BI](https://learn.microsoft.com/en-us/power-bi/create-reports/power-bi-images-tables),
[file OneLake](https://learn.microsoft.com/en-us/power-bi/visuals/power-bi-onelake-files).

## Pemeriksaan tambahan

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest tests.test_prepare_powerbi tests.test_data_quality -v
python -X utf8 -m unittest tests.test_image_assets -v
```

SampleValidation memeriksa contoh Agumon, Gabumon, Greymon, WarGreymon,
MetalGarurumon dan Omnimon terhadap HTML cache. Status supported_by_cached_source
berarti contoh tersebut ditemukan pada sumber tersimpan dan pada tabel hasil
yang sesuai. Ini tidak menambahkan konteks media yang tidak ada di sumber.

Untuk katalog, hubungkan Digimon ke tabel properti/serangan/grup melalui ID,
dengan Digimon di sisi satu. Hubungan grup menuju DigimonGroup melalui group_id.
Tabel yang mengacu ke beberapa peran Digimon (asal, tujuan, hasil, bahan)
memerlukan dimensi per peran atau rancangan filter khusus pada tahap report.
Hindari mengaktifkan semua arah filter dua arah secara menyeluruh.
