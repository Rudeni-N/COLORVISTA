# COLORVISTA

Website ekstraksi warna dominan dan pembuatan palette otomatis dari citra digital menggunakan Computer Vision.

## Teknologi
- Python + Flask
- Pillow + NumPy untuk membaca dan preprocessing citra
- Scikit-learn K-Means untuk ekstraksi 5 cluster warna
- HTML, CSS, JavaScript untuk antarmuka
- Canvas API untuk histogram, scatter plot, dan ekspor PNG

## Menjalankan di Windows

1. Ekstrak ZIP proyek.
2. Buka folder `colorvista` menggunakan VS Code.
3. Buka Terminal di VS Code.
4. Buat virtual environment:

   ```powershell
   py -m venv venv
   ```

5. Aktifkan environment:

   ```powershell
   .\venv\Scripts\Activate.ps1
   ```

   Jika PowerShell memblokir aktivasi, gunakan Command Prompt:
   `venv\Scripts\activate.bat`

6. Instal dependensi:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

7. Jalankan aplikasi:

   ```powershell
   python app.py
   ```

8. Buka browser pada:

   `http://127.0.0.1:5000`

## Fitur
- Upload melalui file picker atau drag-and-drop
- Validasi format, ukuran maksimal 5 MB, keterbacaan, resolusi minimum 50×50 px, dan gambar transparan
- Resize sisi terpanjang maksimal 280 px untuk mempercepat analisis
- K-Means deterministik (`random_state=42`, 5 cluster bila jumlah warna unik mencukupi)
- Warna dominan, HEX, RGB, dan proporsi
- Palette Dominan, Komplementer, Analogus, dan Triadik
- Histogram RGB dan scatter plot RGB dengan maksimal 2.000 titik sampel serta centroid
- Salin HEX/RGB dan seluruh palette
- Unduh palette aktif sebagai PNG

## Catatan implementasi
PRD menyebut scatter plot ruang RGB. Implementasi awal ini memvisualisasikan proyeksi dua dimensi kanal R dan G, sementara nilai B ditampilkan melalui warna titik. Centroid K-Means ditandai dengan tanda silang. Ini adalah proyeksi 2D agar dapat dibaca pada kanvas layar; bukan plot 3D.
Gambar diproses sementara di memori server dan tidak disimpan sebagai berkas permanen.



## Ekspor hasil analisis
- **PNG:** mengunduh visual color palette.
- **PDF:** laporan lengkap berisi ringkasan, seluruh jenis palette, histogram RGB, scatter plot, dan centroid K-Means.
