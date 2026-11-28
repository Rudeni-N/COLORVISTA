from flask import Flask, render_template, request, jsonify, send_file
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image as PDFImage, KeepTogether
from PIL import Image, UnidentifiedImageError
import numpy as np
from sklearn.cluster import KMeans
import io
import base64
import colorsys

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

def rgb_to_hex(rgb):
    return "#{:02X}{:02X}{:02X}".format(*[int(max(0, min(255, round(v)))) for v in rgb])

def make_harmony(rgb, shifts):
    r, g, b = [float(x) / 255 for x in rgb]
    h, s, v = colorsys.rgb_to_hsv(r, g, b)
    result = []
    for shift in shifts:
        rr, gg, bb = colorsys.hsv_to_rgb((h + shift / 360.0) % 1.0, s, v)
        result.append([round(rr * 255), round(gg * 255), round(bb * 255)])
    return result

@app.errorhandler(413)
def too_large(_):
    return jsonify({"error": "Ukuran gambar terlalu besar. Maksimal 5 MB."}), 413

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/analyze", methods=["POST"])
def analyze():
    if "image" not in request.files:
        return jsonify({"error": "Pilih gambar terlebih dahulu."}), 400

    file = request.files["image"]
    filename = (file.filename or "").lower()
    ext = filename.rsplit(".", 1)[-1] if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify({"error": "Format tidak didukung. Gunakan JPG, PNG, atau WEBP."}), 400

    try:
        image = Image.open(file.stream)
        image.load()
    except (UnidentifiedImageError, OSError, ValueError):
        return jsonify({"error": "Gambar tidak dapat dibaca."}), 400

    if image.width < 50 or image.height < 50:
        return jsonify({"error": "Resolusi gambar terlalu kecil. Minimum 50 × 50 piksel."}), 400

    # Preserve the actual RGB values of visible pixels and exclude fully
    # transparent pixels from every analysis stage. Alpha is used as a weight
    # so semi-transparent edge pixels contribute proportionally.
    rgba = image.convert("RGBA")
    rgba.thumbnail((280, 280), Image.Resampling.LANCZOS)
    rgba_arr = np.asarray(rgba, dtype=np.uint8)

    rgb_all = rgba_arr[:, :, :3].reshape(-1, 3)
    alpha_all = rgba_arr[:, :, 3].reshape(-1).astype(np.float64) / 255.0

    visible = alpha_all > 0
    if not np.any(visible):
        return jsonify({"error": "Gambar tidak memiliki piksel berwarna yang terlihat."}), 400

    pixels = rgb_all[visible]
    pixel_weights = alpha_all[visible]

    # Keep deterministic sampling for the scatter plot.
    rng = np.random.default_rng(42)
    if len(pixels) > 2000:
        sample_idx = np.sort(rng.choice(len(pixels), 2000, replace=False))
        scatter_pixels = pixels[sample_idx]
    else:
        scatter_pixels = pixels

    unique_count = len(np.unique(pixels, axis=0))
    k = min(5, unique_count)
    if k < 1:
        return jsonify({"error": "Gambar tidak memiliki piksel berwarna yang terlihat."}), 400

    model = KMeans(n_clusters=k, random_state=42, n_init=10, max_iter=150)
    labels = model.fit_predict(pixels, sample_weight=pixel_weights)

    # Weighted cluster sizes ensure faint anti-aliased edges do not count as
    # much as fully opaque pixels.
    counts = np.bincount(labels, weights=pixel_weights, minlength=k)
    order = np.argsort(counts)[::-1]
    centers = np.clip(np.rint(model.cluster_centers_[order]), 0, 255).astype(int)
    sorted_counts = counts[order]
    total = float(sorted_counts.sum())

    palette = []
    for color, count in zip(centers, sorted_counts):
        rgb_value = [int(x) for x in color]
        palette.append({
            "rgb": rgb_value,
            "hex": rgb_to_hex(rgb_value),
            "percentage": round(float(count / total * 100), 1)
        })

    dominant = palette[0]
    # Reorder centroids to match palette order for the scatter plot.
    ordered_centroids = centers.tolist()

    # Histogram only visible pixels; alpha-weight partially transparent ones.
    hist = []
    for channel in range(3):
        channel_hist = np.bincount(
            pixels[:, channel],
            weights=pixel_weights,
            minlength=256
        )
        hist.append(np.rint(channel_hist).astype(int).tolist())

    sample_labels = model.predict(scatter_pixels)
    scatter = []
    for px, lab in zip(scatter_pixels, sample_labels):
        scatter.append({
            "rgb": [int(x) for x in px],
            "cluster": int(np.where(order == lab)[0][0])
        })

    base_rgb = dominant["rgb"]
    complement = make_harmony(base_rgb, [0, 180])
    analogous = make_harmony(base_rgb, [-30, 0, 30])
    triadic = make_harmony(base_rgb, [0, 120, 240])

    return jsonify({
        "width": image.width,
        "height": image.height,
        "processedWidth": rgba.width,
        "processedHeight": rgba.height,
        "dominant": dominant,
        "palette": palette,
        "harmonies": {
            "komplementer": [{"rgb": c, "hex": rgb_to_hex(c)} for c in complement],
            "analogus": [{"rgb": c, "hex": rgb_to_hex(c)} for c in analogous],
            "triadik": [{"rgb": c, "hex": rgb_to_hex(c)} for c in triadic]
        },
        "histogram": hist,
        "scatter": scatter,
        "centroids": ordered_centroids
    })



@app.route("/api/export/pdf", methods=["POST"])
def export_pdf():
    data = request.get_json(silent=True) or {}
    required = ["dominant", "palette", "harmonies", "histogram", "scatter", "centroids"]
    if any(key not in data for key in required):
        return jsonify({"error": "Data analisis tidak lengkap untuk membuat PDF."}), 400

    # Build chart images in memory so the PDF contains the same analysis visualizations.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, rightMargin=18*mm, leftMargin=18*mm,
        topMargin=17*mm, bottomMargin=17*mm,
        title="COLORVISTA - Laporan Hasil Analisis",
        author="COLORVISTA"
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="CVTitle", parent=styles["Title"], fontName="Helvetica-Bold",
                              fontSize=25, leading=30, textColor=colors.HexColor("#30258F"),
                              alignment=TA_LEFT, spaceAfter=5*mm))
    styles.add(ParagraphStyle(name="CVSubtitle", parent=styles["Normal"], fontSize=10,
                              leading=15, textColor=colors.HexColor("#71809B"), spaceAfter=6*mm))
    styles.add(ParagraphStyle(name="CVSection", parent=styles["Heading2"], fontSize=15,
                              leading=19, textColor=colors.HexColor("#30258F"),
                              spaceBefore=5*mm, spaceAfter=3*mm))
    styles.add(ParagraphStyle(name="CVImageHeading", parent=styles["Heading2"], fontSize=15,
                              leading=19, textColor=colors.HexColor("#30258F"),
                              alignment=TA_CENTER, spaceBefore=5*mm, spaceAfter=3*mm))
    styles.add(ParagraphStyle(name="CVSubsection", parent=styles["Heading3"], fontSize=10,
                              leading=13, textColor=colors.HexColor("#30258F"),
                              spaceBefore=2*mm, spaceAfter=1.5*mm))
    styles.add(ParagraphStyle(name="CVSmall", parent=styles["Normal"], fontSize=8,
                              leading=11, textColor=colors.HexColor("#64748B")))

    story = []
    story.append(Paragraph("COLORVISTA", styles["CVTitle"]))
    story.append(Paragraph("Laporan Hasil Analisis Warna Gambar", styles["CVSubtitle"]))
    story.append(Paragraph(
        "Laporan ini merangkum hasil ekstraksi warna dominan menggunakan algoritma K-Means, "
        "pembentukan color harmony, serta visualisasi distribusi dan persebaran warna.",
        styles["BodyText"]))

    # Sertakan gambar yang benar-benar diunggah/dianalisis pengguna ke dalam laporan.
    image_data_url = data.get("originalImage", "")
    if isinstance(image_data_url, str) and image_data_url.startswith("data:image/") and "," in image_data_url:
        try:
            encoded_image = image_data_url.split(",", 1)[1]
            image_bytes = base64.b64decode(encoded_image, validate=True)
            uploaded_image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
            image_buffer = io.BytesIO()
            uploaded_image.save(image_buffer, format="JPEG", quality=90)
            image_buffer.seek(0)

            story.append(Paragraph("Gambar yang Dianalisis", styles["CVImageHeading"]))
            pdf_uploaded_image = PDFImage(image_buffer)
            max_image_width, max_image_height = 172*mm, 88*mm
            image_scale = min(max_image_width / pdf_uploaded_image.imageWidth,
                              max_image_height / pdf_uploaded_image.imageHeight)
            pdf_uploaded_image.drawWidth = pdf_uploaded_image.imageWidth * image_scale
            pdf_uploaded_image.drawHeight = pdf_uploaded_image.imageHeight * image_scale
            pdf_uploaded_image.hAlign = "CENTER"
            story.append(pdf_uploaded_image)
            story.append(Spacer(1, 4*mm))
        except (ValueError, OSError, base64.binascii.Error):
            # Laporan tetap dapat dibuat jika data gambar tidak valid.
            pass

    story.append(Spacer(1, 3*mm))

    dominant = data["dominant"]
    summary_rows = [
        ["INFORMASI ANALISIS", "HASIL"],
        ["Dimensi gambar asli", f'{data.get("width", "-")} × {data.get("height", "-")} piksel'],
        ["Dimensi pemrosesan", f'{data.get("processedWidth", "-")} × {data.get("processedHeight", "-")} piksel'],
        ["Jumlah cluster", str(len(data["centroids"]))],
        ["Jumlah sampel scatter plot", str(len(data["scatter"]))],
        ["Warna dominan", dominant.get("hex", "-")],
        ["Nilai RGB dominan", str(dominant.get("rgb", []))],
        ["Proporsi warna dominan", f'{dominant.get("percentage", 0)}%'],
    ]
    summary_table = Table(summary_rows, colWidths=[67*mm, 105*mm], repeatRows=1)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#4035AE")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("FONTNAME",(0,1),(0,-1),"Helvetica-Bold"),
        ("FONTSIZE",(0,0),(-1,-1),8),
        ("BACKGROUND",(0,1),(-1,-1),colors.HexColor("#F7F8FC")),
        ("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#DCE2EC")),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
        ("LEFTPADDING",(0,0),(-1,-1),8),("RIGHTPADDING",(0,0),(-1,-1),8),
        ("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6),
    ]))
    story.append(summary_table)

    story.append(Paragraph("1. Color Palette", styles["CVSection"]))
    # Pisahkan setiap kelompok color theory ke tabel tersendiri agar lebih mudah dibaca.
    palette_groups = [
        ("Dominan", data["palette"]),
        ("Analogous", data["harmonies"].get("analogus", data["harmonies"].get("analogous", []))),
        ("Komplementer", data["harmonies"].get("komplementer", [])),
        ("Triadik", data["harmonies"].get("triadik", [])),
    ]

    for group_name, palette_values in palette_groups:
        story.append(Paragraph(group_name, styles["CVSubsection"]))
        palette_rows = [["Jenis", "Warna", "HEX", "RGB", "Proporsi"]]
        for color_item in palette_values:
            rgb = color_item.get("rgb", [])
            swatch = Table([[""]], colWidths=[18*mm], rowHeights=[7*mm])
            hex_color = color_item.get("hex", "#FFFFFF").lstrip("#")
            try:
                swatch_color = colors.HexColor("#" + hex_color)
            except Exception:
                swatch_color = colors.white
            swatch.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),swatch_color),
                                        ("BOX",(0,0),(-1,-1),0.4,colors.HexColor("#D1D5DB"))]))
            palette_rows.append([
                group_name, swatch, color_item.get("hex", "-"),
                str(rgb), (f'{color_item["percentage"]}%' if color_item.get("percentage") is not None else "—")
            ])

        palette_table = Table(
            palette_rows,
            colWidths=[32*mm, 25*mm, 32*mm, 48*mm, 25*mm],
            repeatRows=1,
            hAlign="LEFT"
        )
        palette_table.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#4035AE")),
            ("TEXTCOLOR",(0,0),(-1,0),colors.white),
            ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
            ("FONTSIZE",(0,0),(-1,-1),7.5),
            ("GRID",(0,0),(-1,-1),0.35,colors.HexColor("#DCE2EC")),
            ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
            ("LEFTPADDING",(0,0),(-1,-1),5),
            ("RIGHTPADDING",(0,0),(-1,-1),5),
            ("TOPPADDING",(0,0),(-1,-1),4),
            ("BOTTOMPADDING",(0,0),(-1,-1),4),
        ]))
        story.append(palette_table)
        story.append(Spacer(1, 2*mm))
    story.append(Paragraph(
        "Catatan: persentase hanya tersedia untuk palette dominan hasil cluster. "
        "Warna harmony merupakan variasi warna yang dihitung dari warna dominan.",
        styles["CVSmall"]))

    # Histogram chart: three RGB channels with intensity bins 0-255.
    hist_fig, hist_ax = plt.subplots(figsize=(8.0, 3.2), dpi=150)
    x_values = list(range(256))
    channel_colors = ["#E53935", "#16A34A", "#2563EB"]
    for idx, label in enumerate(["Red", "Green", "Blue"]):
        bins = data["histogram"][idx]
        hist_ax.plot(x_values, bins, color=channel_colors[idx], linewidth=1.15, label=label)
    hist_ax.set_title("Histogram Distribusi Intensitas RGB", fontsize=11)
    hist_ax.set_xlabel("Intensitas (0–255)")
    hist_ax.set_ylabel("Jumlah piksel")
    hist_ax.set_xlim(0,255)
    hist_ax.grid(alpha=.22)
    hist_ax.legend(frameon=False, ncol=3, loc="upper center")
    hist_fig.tight_layout()
    hist_buffer = io.BytesIO()
    hist_fig.savefig(hist_buffer, format="png", bbox_inches="tight", facecolor="white")
    plt.close(hist_fig)
    hist_buffer.seek(0)

    story.append(PageBreak())
    story.append(Paragraph("2. Histogram RGB", styles["CVSection"]))
    story.append(Paragraph(
        "Histogram menunjukkan jumlah piksel pada setiap tingkat intensitas kanal Red, Green, dan Blue. "
        "Sumbu horizontal menunjukkan intensitas 0–255, sedangkan sumbu vertikal menunjukkan jumlah piksel.",
        styles["BodyText"]))
    story.append(Spacer(1, 3*mm))
    story.append(PDFImage(hist_buffer, width=172*mm, height=69*mm))
    story.append(Spacer(1, 2*mm))

    # Scatter plot projected on R-G axes, with B retained as the point color.
    scatter_fig, scatter_ax = plt.subplots(figsize=(8.0, 4.2), dpi=150)
    points = data["scatter"]
    if points:
        rgb_values = [pt.get("rgb", [0,0,0]) for pt in points]
        normalized = [[max(0,min(255,int(v)))/255 for v in rgb] for rgb in rgb_values]
        scatter_ax.scatter(
            [rgb[0] for rgb in normalized], [rgb[1] for rgb in normalized],
            c=normalized, s=12, alpha=.65, edgecolors="none"
        )
    for idx, center in enumerate(data["centroids"], start=1):
        r, g, b = [max(0,min(255,float(v)))/255 for v in center]
        scatter_ax.scatter([r],[g],marker="x",s=85,linewidths=2,c="#111827")
        scatter_ax.annotate(f"C{idx}", (r,g), xytext=(4,4), textcoords="offset points", fontsize=7)
    scatter_ax.set_title("Scatter Plot Sampel Piksel RGB dan Centroid", fontsize=11)
    scatter_ax.set_xlabel("Kanal Red (R) / ternormalisasi")
    scatter_ax.set_ylabel("Kanal Green (G) / ternormalisasi")
    scatter_ax.set_xlim(0,1); scatter_ax.set_ylim(0,1)
    scatter_ax.grid(alpha=.2)
    scatter_fig.tight_layout()
    scatter_buffer = io.BytesIO()
    scatter_fig.savefig(scatter_buffer, format="png", bbox_inches="tight", facecolor="white")
    plt.close(scatter_fig)
    scatter_buffer.seek(0)

    story.append(Paragraph("3. Scatter Plot", styles["CVSection"]))
    story.append(Paragraph(
        "Setiap titik merepresentasikan satu sampel piksel. Sumbu horizontal memetakan kanal Red dan "
        "sumbu vertikal memetakan kanal Green; warna titik menunjukkan nilai RGB piksel, termasuk kanal Blue. "
        "Tanda silang menunjukkan centroid cluster K-Means.",
        styles["BodyText"]))
    story.append(Spacer(1, 3*mm))
    story.append(PDFImage(scatter_buffer, width=172*mm, height=91*mm))

    story.append(Paragraph("4. Hasil Clustering K-Means", styles["CVSection"]))
    centroid_rows = [["Cluster", "Centroid RGB", "HEX"]]
    for idx, center in enumerate(data["centroids"], start=1):
        rgb = [int(round(v)) for v in center]
        centroid_rows.append([f"Cluster {idx}", str(rgb), rgb_to_hex(rgb)])
    centroid_table = Table(centroid_rows, colWidths=[42*mm, 70*mm, 45*mm], repeatRows=1)
    centroid_table.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#4035AE")),
        ("TEXTCOLOR",(0,0),(-1,0),colors.white),("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
        ("FONTSIZE",(0,0),(-1,-1),8),("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#DCE2EC")),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("TOPPADDING",(0,0),(-1,-1),6),
        ("BOTTOMPADDING",(0,0),(-1,-1),6),
    ]))
    story.append(centroid_table)
    story.append(Spacer(1, 3*mm))
    story.append(Paragraph(
        "K-Means mengelompokkan piksel berdasarkan kedekatan nilai RGB. Centroid merupakan titik pusat "
        "masing-masing cluster dan digunakan sebagai representasi warna cluster tersebut.",
        styles["BodyText"]))

    def add_page_number(canvas, document):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#E2E8F0"))
        canvas.line(18*mm, 13*mm, A4[0]-18*mm, 13*mm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#71809B"))
        canvas.drawString(18*mm, 8*mm, "COLORVISTA · Laporan Analisis Warna")
        canvas.drawRightString(A4[0]-18*mm, 8*mm, f"Halaman {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
    buffer.seek(0)
    return send_file(buffer, mimetype="application/pdf", as_attachment=True,
                     download_name="colorvista-laporan-hasil-analisis.pdf")


if __name__ == "__main__":
    app.run(debug=True)
