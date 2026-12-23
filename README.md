# Infinite Mage — Project Terjemahan Bahasa Indonesia (Kindle EPUB)

Project terjemahan otomatis berbantuan AI (LLM + Glosarium Konsistensi) untuk novel ***Infinite Mage* (무한의 마법사)** karya **Kim Chi-woo**, bersumber dari repositori [TushBT/InfinityMageNovel](https://github.com/TushBT/InfinityMageNovel) (1.277 bab / 51 volume), dengan output **EPUB siap baca di Kindle**.

---

## Status Terjemahan

- **Lengkap 100%**: Seluruh **1.277 bab (Volume 01 – Volume 51)** sudah selesai diterjemahkan ke Bahasa Indonesia (`translated/chapters/`).
- **Edisi Per Volume (51 buku)**: `translated/epub/Infinite_Mage_Vol_01_ID.epub` s.d. `Infinite_Mage_Vol_51_ID.epub`.
- **Edisi Omnibus 5 Season (direkomendasikan agar rak Kindle tetap bersih)** dengan sampul ilustrasi khusus 1600×2560 dan Daftar Isi 2-level (*Volume → Bab*):
  - `translated/epub_seasons/Infinite_Mage_Season_01_Vol_01-10_ID.epub` — *Sekolah Sihir Alpheas* (Vol 01–10 / Bab 1–247)
  - `translated/epub_seasons/Infinite_Mage_Season_02_Vol_11-20_ID.epub` — *Ujian & Rahasia Cahaya* (Vol 11–20 / Bab 248–497)
  - `translated/epub_seasons/Infinite_Mage_Season_03_Vol_21-30_ID.epub` — *Pulau Galliant & Penyihir Agung* (Vol 21–30 / Bab 498–749)
  - `translated/epub_seasons/Infinite_Mage_Season_04_Vol_31-40_ID.epub` — *Alam Surga & Para Transenden* (Vol 31–40 / Bab 750–998)
  - `translated/epub_seasons/Infinite_Mage_Season_05_Vol_41-51_ID.epub` — *Cakrawala Tak Terbatas* (Vol 41–51 / Bab 999–1277)

---

## Fitur Utama

- **Terjemahan Langsung dari Raw Korea (`korean`)**: Repositori sumber ternyata menyimpan **1.277 bab teks Korea asli** (UTF-8) selain versi MTL Inggris. Menerjemahkan langsung **Korea → Indonesia** menghindari kerusakan *double translation* (salah gender tokoh, idiom Korea yang hancur, atau judul salah seperti *"Infinite Iran"*). Sumber Inggris `faqwiki` juga tetap didukung jika diinginkan.
- **Glosarium Konsistensi (`config/glossary.json`)**: Nama tokoh (`Shirone`, `Rian`, `Amy`, `Vincent`, `Olina`, `Iruki`, `Nade`, dll.) dan istilah sihir (`Spirit Zone`, `Immortal Function`, `Schema`, `Photon Output`, dll.) disaring otomatis per bab agar hemat token dan 100% konsisten.
- **Gaya Bahasa Novel Fantasi Natural**: Didesain khusus untuk menghasilkan prosa Indonesia yang mengalir (*aku/kau*, *saya/Anda* kontekstual, dialog rapi, pemisah adegan `✦ ✦ ✦`).
- **Multi-Provider AI (Zero Extra Dependency)**: Mendukung **Gemini**, **DeepSeek**, **OpenAI**, **Claude**, maupun endpoint **OpenAI-compatible** (OpenRouter, Groq, Ollama lokal).
- **Auto-Resume & Chunking Otomatis**: Bab yang sangat panjang (hingga 22.000+ karakter) dipecah rapi per paragraf dengan konteks penyambung. Jika proses terhenti, jalankan ulang perintah yang sama dan bab yang sudah selesai otomatis dilewati.
- **Bisa Diedit Manual**: Setiap bab tersimpan sebagai `.json` dan `.txt` (`translated/chapters/ch_XXXX.txt`). Jika Anda menyunting file `.txt`, generator EPUB akan otomatis mengambil versi suntingan terbaru Anda.
- **EPUB3 + NCX Khusus Kindle**:
  - Sampul resolusi tinggi **1600×2560 JPEG** dibuat otomatis per volume (atau pakai sampul sendiri via `--cover`).
  - Tipografi ramah e-ink (font & mode gelap mengikuti pengaturan Kindle Anda).
  - Daftar isi interaktif lengkap (`nav.xhtml` + `toc.ncx`) serta metadata *Guide* Kindle (*Cover*, *TOC*, *Beginning*).

---

## Struktur Folder

```text
Infinite Mage/
├── source/                  # Clone dari TushBT/InfinityMageNovel (1.277 bab, 51 volume)
├── config/
│   ├── glossary.json        # Glosarium karakter, tempat, istilah sihir & panduan gaya
│   └── volumes.json         # Pemetaan akurat Volume 01–51 ke Bab 1–1277
├── src/infinite_mage_tl/    # Kode inti parser, glosarium, AI client, dan EPUB builder
├── translated/
│   ├── chapters/            # Output per bab (ch_0001.txt & ch_0001.json)
│   └── epub/                # Output .epub siap kirim ke Kindle
├── translate.py             # CLI utama
├── .env.example             # Template konfigurasi API key
└── requirements.txt
```

---

## Mulai Cepat (Quick Start)

### 1. Siapkan `.env`

Salin `.env.example` menjadi `.env`, lalu isi API key sesuai provider pilihan Anda:

```powershell
Copy-Item .env.example .env
```

Contoh isi `.env` (pakai Gemini Flash — cepat, natural, sangat hemat):

```dotenv
TRANSLATOR_PROVIDER=gemini
TRANSLATOR_MODEL=gemini-2.5-flash
TRANSLATOR_SOURCE=korean
GEMINI_API_KEY=isi_api_key_gemini_anda_di_sini
```

Atau pakai DeepSeek / OpenAI / Claude:

```dotenv
# Contoh DeepSeek:
TRANSLATOR_PROVIDER=deepseek
TRANSLATOR_MODEL=deepseek-chat
DEEPSEEK_API_KEY=sk-...
```

> **Tips:** Tidak perlu `pip install` tambahan — engine dan EPUB builder berjalan langsung dengan Python standar (dan Pillow untuk sampul otomatis).

---

### 2. Cek Katalog & Estimasi Biaya

Lihat daftar volume dan estimasi token sebelum menjalankan terjemahan:

```powershell
python translate.py catalog
python translate.py estimate --volume 1
```

---

### 3. Uji Coba Terjemahkan Beberapa Bab Dulu

Disarankan mencoba 1–3 bab pertama dulu untuk mengecek gaya bahasa:

```powershell
python translate.py translate --chapters 1-3
```

Hasilnya langsung bisa dibaca/diedit di `translated/chapters/ch_0001.txt` s.d. `ch_0003.txt`.

Jika sudah cocok, terjemahkan satu volume penuh dan langsung buat EPUB Kindle-nya:

```powershell
python translate.py translate --volume 1 --build-epub
```

Atau buat EPUB kapan saja secara terpisah:

```powershell
# EPUB untuk Volume 1 (Bab 1–25)
python translate.py epub --volume 1

# EPUB parsial (misal baru menerjemahkan Bab 1–5 dan ingin langsung tes baca di Kindle)
python translate.py epub --chapters 1-5 --title "Infinite Mage (Uji Coba)"

# EPUB dengan sampul gambar sendiri
python translate.py epub --volume 1 --cover path/ke/cover.jpg
```

---

### 4. Cek Progress & Audit Glosarium

```powershell
python translate.py status --all
python translate.py check --volume 1
```

---

## Cara Mengirim File `.epub` ke Kindle

File `.epub` tersimpan di folder `translated/epub/` (misalnya `Infinite_Mage_Vol_01_ID.epub`).

1. **Cara Termudah — Amazon Send to Kindle (Web)** *(Paling direkomendasikan)*:
   - Buka [amazon.com/sendtokindle](https://www.amazon.com/sendtokindle) di browser.
   - Login dengan akun Amazon Kindle Anda.
   - Drag & drop file `Infinite_Mage_Vol_01_ID.epub` lalu klik **Send**.
   - Dalam 1–3 menit buku otomatis muncul di Kindle lengkap dengan sampul & sinkronisasi halaman (*Whispersync*).
2. **Via Email Send to Kindle**:
   - Kirim file `.epub` sebagai lampiran ke alamat `@kindle.com` Anda dari email yang sudah terdaftar di Amazon *Manage Your Content and Devices*.
3. **Via Kabel USB (Calibre)**:
   - Jika ingin transfer offline lewat kabel USB, buka file `.epub` di [Calibre](https://calibre-ebook.com/) lalu klik **Send to device** (Calibre otomatis mengonversi ke AZW3/KFX untuk Kindle).

---

## Menambah Glosarium

Buka `config/glossary.json` dan tambahkan nama karakter, tempat, atau istilah sihir baru yang muncul di volume lanjutan. Format tiap entri:

```json
{"ko": "이름", "en": ["Name"], "id": "Nama", "gender": "M", "note": "Keterangan singkat"}
```
