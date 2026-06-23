import os
import io
import json
import zipfile
from flask import Flask, request, jsonify, send_file, render_template
from werkzeug.utils import secure_filename
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas
from reportlab.lib import colors as rl_colors
from docx import Document
from pdf2docx import Converter

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['OUTPUT_FOLDER'] = 'outputs'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['OUTPUT_FOLDER'], exist_ok=True)


def allowed_file(filename, types):
    ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
    return ext in types


def save_upload(file):
    filename = secure_filename(file.filename)
    path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(path)
    return path


@app.route('/')
def index():
    return render_template('index.html')


# ── 1. MERGE ──────────────────────────────────────────────────────────────
# BUG FIX: FileStorage objects need seek(0) before PdfReader AND we must
# keep readers alive until writer.write() is done (PdfWriter holds references).
# Also save all files to disk first to avoid stream issues entirely.
@app.route('/api/merge', methods=['POST'])
def merge_pdfs():
    files = request.files.getlist('files')
    order_raw = request.form.get('order', '')

    if len(files) < 2:
        return jsonify({'error': 'Please upload at least 2 PDF files'}), 400

    # Save all to disk first — avoids FileStorage stream position issues
    saved = {}
    for f in files:
        if not allowed_file(f.filename, {'pdf'}):
            return jsonify({'error': f'{f.filename} is not a PDF'}), 400
        path = save_upload(f)
        saved[secure_filename(f.filename)] = path

    # Determine merge order
    if order_raw:
        try:
            ordered_names = json.loads(order_raw)
            paths = [saved[secure_filename(n)] for n in ordered_names if secure_filename(n) in saved]
        except Exception:
            paths = list(saved.values())
    else:
        paths = list(saved.values())

    writer = PdfWriter()
    readers = []
    for path in paths:
        reader = PdfReader(path)
        readers.append(reader)
        for page in reader.pages:
            writer.add_page(page)

    out_path = os.path.join(app.config['OUTPUT_FOLDER'], 'merged.pdf')
    with open(out_path, 'wb') as out:
        writer.write(out)

    return send_file(out_path, as_attachment=True, download_name='merged.pdf',
                     mimetype='application/pdf')


# ── 2. PDF → WORD ─────────────────────────────────────────────────────────
@app.route('/api/pdf-to-word', methods=['POST'])
def pdf_to_word():
    f = request.files.get('file')
    if not f or not allowed_file(f.filename, {'pdf'}):
        return jsonify({'error': 'Please upload a PDF file'}), 400

    pdf_path = save_upload(f)
    out_name = os.path.splitext(secure_filename(f.filename))[0] + '.docx'
    out_path = os.path.join(app.config['OUTPUT_FOLDER'], out_name)

    try:
        cv = Converter(pdf_path)
        cv.convert(out_path, start=0, end=None)
        cv.close()
    except Exception:
        reader = PdfReader(pdf_path)
        doc = Document()
        doc.add_heading('Converted Document', 0)
        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ''
            doc.add_heading(f'Page {i + 1}', level=1)
            for para in text.split('\n'):
                if para.strip():
                    doc.add_paragraph(para.strip())
        doc.save(out_path)

    return send_file(out_path, as_attachment=True, download_name=out_name)


# ── 3. COMPRESS ───────────────────────────────────────────────────────────
# BUG FIX: compress_content_streams() must be called AFTER add_page()
# because the page must belong to a PdfWriter first.
@app.route('/api/compress', methods=['POST'])
def compress_pdf():
    f = request.files.get('file')
    if not f or not allowed_file(f.filename, {'pdf'}):
        return jsonify({'error': 'Please upload a PDF file'}), 400

    level = request.form.get('level', 'medium')
    pdf_path = save_upload(f)
    reader = PdfReader(pdf_path)
    writer = PdfWriter()

    for page in reader.pages:
        writer.add_page(page)

    # Compress AFTER adding pages — page must be owned by writer first
    
    for page in writer.pages:
        page.compress_content_streams()

    writer.add_metadata({'/Producer': 'iLuvPDF Compressor'})
    out_path = os.path.join(app.config['OUTPUT_FOLDER'], 'compressed.pdf')
    with open(out_path, 'wb') as out:
        writer.write(out)

    orig_size = os.path.getsize(pdf_path)
    comp_size = os.path.getsize(out_path)
    reduction = round((1 - comp_size / orig_size) * 100, 1) if orig_size > 0 else 0

    return jsonify({
        'success': True,
        'original_size': orig_size,
        'compressed_size': comp_size,
        'reduction': reduction,
        'filename': 'compressed.pdf'
    })


# ── 4. PPTX → PDF ─────────────────────────────────────────────────────────
# BUG FIX: Guard against None font size, None bold, None shape coordinates.
# Also handle shapes with no left/top/width/height gracefully.
@app.route('/api/pptx-to-pdf', methods=['POST'])
def pptx_to_pdf():
    f = request.files.get('file')
    if not f or not allowed_file(f.filename, {'pptx'}):
        return jsonify({'error': 'Please upload a PPTX file'}), 400

    import subprocess
    pptx_path = save_upload(f)
    out_name = os.path.splitext(secure_filename(f.filename))[0] + '.pdf'

    result = subprocess.run([
        r'C:\Program Files\LibreOffice\program\soffice.exe',
        '--headless', '--convert-to', 'pdf',
        '--outdir', app.config['OUTPUT_FOLDER'],
        pptx_path
    ], capture_output=True, text=True, timeout=60)

    out_path = os.path.join(app.config['OUTPUT_FOLDER'], out_name)
    if not os.path.exists(out_path):
        return jsonify({'error': 'Conversion failed — is LibreOffice installed?'}), 500

    return send_file(out_path, as_attachment=True, download_name=out_name,
                     mimetype='application/pdf')

# ── 5. NUMBER PAGES ───────────────────────────────────────────────────────
@app.route('/api/number-pages', methods=['POST'])
def number_pages():
    f = request.files.get('file')
    if not f or not allowed_file(f.filename, {'pdf'}):
        return jsonify({'error': 'Please upload a PDF file'}), 400

    position  = request.form.get('position', 'bottom-center')
    start_num = int(request.form.get('start', 1))
    font_size = int(request.form.get('font_size', 11))
    fmt       = request.form.get('format', 'Page {n}')

    pdf_path = save_upload(f)
    reader = PdfReader(pdf_path)
    writer = PdfWriter()
    total = len(reader.pages)

    for i, page in enumerate(reader.pages):
        pw = float(page.mediabox.width)
        ph = float(page.mediabox.height)
        packet = io.BytesIO()
        c = canvas.Canvas(packet, pagesize=(pw, ph))
        c.setFont("Helvetica", font_size)
        c.setFillColorRGB(0.3, 0.3, 0.3)
        label = fmt.replace('{n}', str(i + start_num)).replace('{total}', str(total))
        margin = 30
        if   position == 'bottom-center': c.drawCentredString(pw/2,    margin,    label)
        elif position == 'bottom-right':  c.drawRightString(pw-margin, margin,    label)
        elif position == 'bottom-left':   c.drawString(margin,         margin,    label)
        elif position == 'top-center':    c.drawCentredString(pw/2,    ph-margin, label)
        elif position == 'top-right':     c.drawRightString(pw-margin, ph-margin, label)
        elif position == 'top-left':      c.drawString(margin,         ph-margin, label)
        c.save()
        packet.seek(0)
        page.merge_page(PdfReader(packet).pages[0])
        writer.add_page(page)

    out_path = os.path.join(app.config['OUTPUT_FOLDER'], 'numbered.pdf')
    with open(out_path, 'wb') as fp:
        writer.write(fp)
    return send_file(out_path, as_attachment=True, download_name='numbered.pdf',
                     mimetype='application/pdf')


# ── 6. SPLIT PDF ──────────────────────────────────────────────────────────
@app.route('/api/split', methods=['POST'])
def split_pdf():
    f = request.files.get('file')
    if not f or not allowed_file(f.filename, {'pdf'}):
        return jsonify({'error': 'Please upload a PDF file'}), 400

    mode   = request.form.get('mode', 'range')
    ranges = request.form.get('ranges', '')
    pdf_path = save_upload(f)
    reader = PdfReader(pdf_path)
    total = len(reader.pages)

    def parse_ranges(s, total):
        pages = set()
        for part in s.split(','):
            part = part.strip()
            if '-' in part:
                a, b = part.split('-', 1)
                try:
                    pages.update(range(int(a)-1, min(int(b), total)))
                except ValueError:
                    pass
            elif part.isdigit():
                idx = int(part) - 1
                if 0 <= idx < total:
                    pages.add(idx)
        return sorted(pages)

    if mode == 'every':
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, 'w') as zf:
            for i, page in enumerate(reader.pages):
                w = PdfWriter()
                w.add_page(page)
                buf = io.BytesIO()
                w.write(buf)
                zf.writestr(f'page_{i+1}.pdf', buf.getvalue())
        zip_buf.seek(0)
        out_path = os.path.join(app.config['OUTPUT_FOLDER'], 'split_pages.zip')
        with open(out_path, 'wb') as fp:
            fp.write(zip_buf.getvalue())
        return send_file(out_path, as_attachment=True, download_name='split_pages.zip')
    else:
        page_indices = parse_ranges(ranges, total)
        if not page_indices:
            return jsonify({'error': 'No valid page range provided'}), 400
        writer = PdfWriter()
        for idx in page_indices:
            writer.add_page(reader.pages[idx])
        out_path = os.path.join(app.config['OUTPUT_FOLDER'], 'split.pdf')
        with open(out_path, 'wb') as fp:
            writer.write(fp)
        return send_file(out_path, as_attachment=True, download_name='split.pdf',
                         mimetype='application/pdf')


# ── 7. IMAGES TO PDF ──────────────────────────────────────────────────────
# BUG FIX: PIL Image.open() on a FileStorage object needs f.stream, not f
# directly. Also we must seek the stream to 0 before opening.
# Additionally, save each image to disk to avoid stream exhaustion on multi-file.
@app.route('/api/images-to-pdf', methods=['POST'])
def images_to_pdf():
    files = request.files.getlist('files')
    if not files or all(f.filename == '' for f in files):
        return jsonify({'error': 'Please upload at least one image'}), 400

    from PIL import Image as PILImage

    pil_images = []
    ALLOWED_IMG = {'jpg', 'jpeg', 'png', 'webp', 'bmp', 'tiff', 'gif'}

    for f in files:
        if f.filename == '':
            continue
        if not allowed_file(f.filename, ALLOWED_IMG):
            return jsonify({'error': f'{f.filename} is not a supported image type'}), 400
        try:
            # Save to disk first to avoid stream issues
            img_path = save_upload(f)
            img = PILImage.open(img_path).convert('RGB')
            pil_images.append(img)
        except Exception as e:
            return jsonify({'error': f'Could not open {f.filename}: {str(e)}'}), 400

    if not pil_images:
        return jsonify({'error': 'No valid images found'}), 400

    out_path = os.path.join(app.config['OUTPUT_FOLDER'], 'images.pdf')
    pil_images[0].save(
        out_path,
        save_all=True,
        append_images=pil_images[1:],
        format='PDF'
    )

    return send_file(out_path, as_attachment=True, download_name='images.pdf',
                     mimetype='application/pdf')


# ── 8. ADD WATERMARK ──────────────────────────────────────────────────────
@app.route('/api/watermark', methods=['POST'])
def add_watermark():
    f = request.files.get('file')
    if not f or not allowed_file(f.filename, {'pdf'}):
        return jsonify({'error': 'Please upload a PDF file'}), 400

    text      = request.form.get('text', 'CONFIDENTIAL')
    opacity   = float(request.form.get('opacity', 0.15))
    font_size = int(request.form.get('font_size', 48))
    color_hex = request.form.get('color', '#888888').lstrip('#')
    r = int(color_hex[0:2], 16) / 255
    g = int(color_hex[2:4], 16) / 255
    b = int(color_hex[4:6], 16) / 255

    pdf_path = save_upload(f)
    reader   = PdfReader(pdf_path)
    writer   = PdfWriter()

    for page in reader.pages:
        pw = float(page.mediabox.width)
        ph = float(page.mediabox.height)
        packet = io.BytesIO()
        c = canvas.Canvas(packet, pagesize=(pw, ph))
        c.saveState()
        c.setFillColorRGB(r, g, b, alpha=opacity)
        c.setFont("Helvetica-Bold", font_size)
        c.translate(pw / 2, ph / 2)
        c.rotate(45)
        c.drawCentredString(0, 0, text)
        c.restoreState()
        c.save()
        packet.seek(0)
        overlay = PdfReader(packet).pages[0]
        page.merge_page(overlay)
        writer.add_page(page)

    out_path = os.path.join(app.config['OUTPUT_FOLDER'], 'watermarked.pdf')
    with open(out_path, 'wb') as fp:
        writer.write(fp)
    return send_file(out_path, as_attachment=True, download_name='watermarked.pdf',
                     mimetype='application/pdf')


# ── 9. REORDER PAGES ──────────────────────────────────────────────────────
@app.route('/api/reorder', methods=['POST'])
def reorder_pages():
    f = request.files.get('file')
    if not f or not allowed_file(f.filename, {'pdf'}):
        return jsonify({'error': 'Please upload a PDF file'}), 400

    order_raw = request.form.get('order', '')
    pdf_path  = save_upload(f)
    reader    = PdfReader(pdf_path)
    total     = len(reader.pages)

    try:
        order = [int(x) - 1 for x in order_raw.split(',') if x.strip().isdigit()]
    except Exception:
        return jsonify({'error': 'Invalid page order'}), 400

    if not order or any(i < 0 or i >= total for i in order):
        return jsonify({'error': f'Page numbers must be between 1 and {total}'}), 400

    writer = PdfWriter()
    for idx in order:
        writer.add_page(reader.pages[idx])

    out_path = os.path.join(app.config['OUTPUT_FOLDER'], 'reordered.pdf')
    with open(out_path, 'wb') as fp:
        writer.write(fp)
    return send_file(out_path, as_attachment=True, download_name='reordered.pdf',
                     mimetype='application/pdf')


# ── 10. PAGE COUNT ────────────────────────────────────────────────────────
@app.route('/api/page-count', methods=['POST'])
def page_count():
    f = request.files.get('file')
    if not f or not allowed_file(f.filename, {'pdf'}):
        return jsonify({'error': 'Not a PDF'}), 400
    reader = PdfReader(f)
    return jsonify({'pages': len(reader.pages)})


# ── DOWNLOAD ──────────────────────────────────────────────────────────────
@app.route('/api/download/<filename>')
def download_file(filename):
    safe = secure_filename(filename)
    path = os.path.join(app.config['OUTPUT_FOLDER'], safe)
    if not os.path.exists(path):
        return jsonify({'error': 'File not found'}), 404
    return send_file(path, as_attachment=True, download_name=safe)


if __name__ == '__main__':
    app.run(debug=True, port=5000)
