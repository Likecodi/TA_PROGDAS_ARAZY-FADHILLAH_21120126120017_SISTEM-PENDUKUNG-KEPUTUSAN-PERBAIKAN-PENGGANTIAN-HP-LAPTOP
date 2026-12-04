# RepairCalc

Aplikasi desktop untuk membantu memutuskan apakah HP atau laptop yang rusak sebaiknya diperbaiki atau diganti.

Pengguna memilih jenis perangkat dan kategorinya (HP: Android atau iOS, laptop: Windows atau Mac), lalu menjawab
sekitar 20 pertanyaan gejala dengan Ya, Tidak, atau Tidak yakin. Dua model (Decision Tree dan Naive Bayes) menduga
kerusakannya, lalu aplikasi menampilkan perkiraan biaya servis dan tiga saran perangkat pengganti beserta harganya.
Hasil bisa disimpan ke Log Analisis.

Dibuat dengan Python 3.12, PySide6, pyqtgraph, dan scikit-learn.

## Instalasi

Ambil proyek, lalu masuk ke foldernya:

```bash
git clone <url-repo> RepairCalc
cd RepairCalc
```

Pilih salah satu cara di bawah.

### Opsi A: venv

Linux / macOS:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Bila PowerShell menolak menjalankan skrip, jalankan sekali `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`,
atau pakai Command Prompt dengan `.venv\Scripts\activate.bat`.

### Opsi B: conda

Perintahnya sama di Linux dan Windows (di Windows pakai Anaconda Prompt):

```bash
conda create -n repaircalc python=3.12 -y
conda activate repaircalc
pip install -r requirements.txt
```

### Menjalankan

```bash
python main.py
```

Di WSL, jendela tampil lewat WSLg. Kalau muncul pesan library `xcb` tidak ditemukan di Linux, pasang paket yang
disebut pesan itu dengan `apt install`.

### Menjalankan tes (opsional)

Linux: `QT_QPA_PLATFORM=offscreen python -m pytest -q`

Windows (PowerShell): `$env:QT_QPA_PLATFORM="offscreen"; python -m pytest -q`

## Cara kerja singkat

1. **Persiapan:** pilih jenis perangkat dan kategori. Merek dan model boleh dikosongkan.
2. **Diagnosis:** 5 pertanyaan umum, 10 pertanyaan yang membedakan kandidat kerusakan teratas, lalu 5 pertanyaan
   untuk kemungkinan lain.
3. **Hasil:** dugaan kedua model ditampilkan berdampingan, disusul perkiraan biaya perbaikan dan saran perangkat
   pengganti. Hasil tidak dibuat bila jawaban Ya/Tidak kurang dari 5, atau semua jawabannya sama.

## Struktur kode

```
main.py              titik masuk aplikasi
export_json.py       mengubah sheet biaya dan harga pasar di workbook menjadi data/reference_data.json
src/
  config.py          jalur, kategori, batas pertanyaan, warna
  data_service.py    profil perangkat, pembaca data, pencarian biaya, saran harga pasar
  questionnaire.py   urutan pertanyaan dan aturan jawaban yang boleh dianalisis
  question_texts.py  teks pertanyaan
  model_service.py   memuat model dari models/ dan memprediksi
  history_service.py riwayat analisis (JSON)
  widgets.py         komponen tampilan bersama
  analysis_page.py   halaman Analisis
  ui.py              jendela utama, Log Analisis, Informasi Model
  mascot.py          widget maskot
data/                workbook dan reference_data.json
models/              model hasil latihan (.joblib)
notebook_training/   notebook pelatihan model HP dan laptop
tests/               pengujian
```

Biaya servis dan harga pasar dibaca dari `data/reference_data.json`. Setelah sheet di workbook diubah, buat ulang
berkasnya dengan `python export_json.py`. Model dilatih ulang lewat notebook di `notebook_training/`; aplikasi
sendiri tidak melatih model.

## Catatan

Perlu diketahui bahwa data latih yang digunakan pada project ini merupakan data sintetis, sehingga akurasi tinggi bukan menggambarkan kondisi pada dunia nyata. Biaya dan harga adalah perkiraan dan bisa berbeda dari harga yang sebenarnya. Hasil yang diberikan tidak menggantikan pemeriksaan dari teknisi, hanya memberikan gambaran awal.
