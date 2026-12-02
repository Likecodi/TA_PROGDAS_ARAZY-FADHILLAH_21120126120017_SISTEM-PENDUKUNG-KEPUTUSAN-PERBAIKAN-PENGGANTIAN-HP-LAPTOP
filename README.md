# RepairCalc

Aplikasi desktop untuk membantu memutuskan apakah HP atau laptop yang rusak sebaiknya diperbaiki atau diganti.
Pengguna memilih jenis perangkat dan kategorinya (HP: Android atau iOS, laptop: Windows atau Mac), lalu menjawab
pertanyaan gejala dengan Ya, Tidak, atau Tidak yakin. Dari jawaban itu aplikasi menampilkan dugaan kerusakan dari dua
model (Decision Tree dan Naive Bayes), perkiraan biaya servis, dan beberapa saran perangkat pengganti beserta harganya.

Dibuat dengan Python, PySide6, pyqtgraph, dan scikit-learn.

## Cara kerja singkat

1. Persiapan: pilih jenis perangkat dan kategori. Merek dan model boleh dikosongkan.
2. Diagnosis: sekitar 20 pertanyaan yang makin mengerucut. Lima pertanyaan pertama bersifat umum, sepuluh berikutnya
   membedakan kandidat kerusakan teratas, dan lima terakhir memeriksa kemungkinan lain.
3. Hasil: dugaan dari kedua model ditampilkan berdampingan, tanpa digabung. Di bawahnya ada perkiraan biaya perbaikan,
   tiga saran perangkat pengganti (termurah, menengah, termahal untuk kategori itu), dan kolom untuk mengisi harga
   pengganti sendiri. Hasil bisa disimpan ke Log Analisis.

Hasil tidak dibuat kalau jawabannya kurang dari 5 Ya/Tidak, atau kalau semuanya Ya, semuanya Tidak, atau semuanya
Tidak yakin. Kalau 10 jawaban pertama sama semua, aplikasi kembali ke halaman awal.

## Menjalankan

Butuh Python 3.12.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Di WSL, jendela tampil lewat WSLg. Kalau muncul pesan library `xcb` tidak ditemukan, pasang paket yang disebut pesan itu
dengan `apt install`.

## Struktur proyek

```
main.py                    titik masuk aplikasi
export_json.py             mengubah sheet biaya dan harga pasar di workbook menjadi JSON
src/
  config.py                jalur, kategori, batas pertanyaan, warna, kalimat maskot
  data_service.py          profil perangkat, pembaca workbook dan JSON, pencarian biaya, saran harga pasar
  questionnaire.py         urutan pertanyaan (antrean, undo) dan aturan jawaban yang boleh dianalisis
  question_texts.py        teks pertanyaan, bantuan, dan contoh
  model_service.py         memuat model dari models/ dan memprediksi
  history_service.py       riwayat analisis (JSON)
  widgets.py               komponen tampilan bersama: kartu, grafik batang, panel maskot, dialog tinjau
  analysis_page.py         halaman Analisis (persiapan, diagnosis, hasil)
  ui.py                    jendela utama, Log Analisis, Informasi Model
  mascot.py                widget maskot
  theme.qss                gaya tampilan
assets/mascot/             gambar maskot (SVG, rasio 3:4)
data/                      workbook, reference_data.json, analysis_history.json
models/                    model hasil latihan (.joblib)
notebook_training/         notebook pelatihan HP dan laptop
tests/                     pengujian
```

## Data

`data/Dataset_Tugas_Akhir.xlsx` punya enam sheet:

| Sheet | Isi | Dipakai oleh |
|---|---|---|
| `HP_Diagnosis`, `Laptop_Diagnosis` | data gejala untuk melatih model | notebook dan pertanyaan |
| `HP_Repair_Cost`, `Laptop_Repair_Cost` | biaya perbaikan per kategori dan kerusakan | `reference_data.json` |
| `HP_Market_Price`, `Laptop_Market_Price` | harga perangkat baru | `reference_data.json` |

Aplikasi membaca biaya dan harga pasar dari `data/reference_data.json`, bukan dari workbook, supaya mudah dibawa ke
perangkat lain. Isinya:

```json
{
  "repair_cost": {"hp": [{"category": "Android", "fault": "Battery", "min": 78000, "max": 500000, "estimate": 184000}]},
  "market_price": {"hp": [{"category": "Android", "brand": "Samsung", "series": "Galaxy A07", "spec": "4 GB/128 GB, 4G, Android", "price": 2379000}]}
}
```

Berkas ini bisa diedit langsung. Kalau sheet di workbook diubah, buat ulang dengan:

```bash
python export_json.py
python export_json.py file_harga_pasar.xlsx    # bila sheet harga pasar ada di berkas lain
```

Kategori pada harga pasar diambil dari akhiran kolom spesifikasi (Android, iOS, Windows, macOS menjadi Mac).

Riwayat analisis disimpan di `data/analysis_history.json` dan dibuat otomatis. Kalau berkasnya rusak, aplikasi
memindahkannya ke `analysis_history.rusak-<waktu>.json` lalu mulai dari daftar kosong.

## Melatih ulang model

Buka `notebook_training/hp_model_training.ipynb` atau `laptop_model_training.ipynb` dengan kernel dari environment di
atas, lalu jalankan semua sel. Hasilnya menimpa `models/hp_models.joblib` dan `models/laptop_models.joblib`. Aplikasi
sendiri tidak melatih model.

## Menjalankan tes

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q
```

## Catatan

Data latih bersifat sintetis, jadi akurasi yang tinggi (terutama Naive Bayes) tidak menggambarkan kondisi di dunia
nyata. Biaya servis dan harga perangkat adalah perkiraan dari data publik dan bisa berbeda dari harga sebenarnya.
Hasil diagnosis tidak menggantikan pemeriksaan teknisi.
