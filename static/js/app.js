const $ = id => document.getElementById(id);
const $$ = s  => document.querySelectorAll(s);

/* ── DARK MODE ─────────────────────────────── */
const html = document.documentElement;
const themeBtn = $('themeToggle');
const saved = localStorage.getItem('theme') || 'light';
html.setAttribute('data-theme', saved);
themeBtn.textContent = saved === 'dark' ? '☀️' : '🌙';
themeBtn.addEventListener('click', () => {
  const next = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
  html.setAttribute('data-theme', next);
  localStorage.setItem('theme', next);
  themeBtn.textContent = next === 'dark' ? '☀️' : '🌙';
});

/* ── ROUTING ────────────────────────────────── */
const toolsSection = document.querySelector('.tools-section');
const heroSection  = document.querySelector('.hero');
const panelSection = $('panel-area');
const mergeFiles = [], imageFiles = [];

function openTool(tool) {
  $$('.tool-panel').forEach(p => p.classList.remove('active'));
  const panel = $(`panel-${tool}`);
  if (!panel) return;
  panelSection.classList.add('active');
  panel.classList.add('active');
  toolsSection.style.display = 'none';
  heroSection.style.display  = 'none';
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

function closeTool() {
  panelSection.classList.remove('active');
  $$('.tool-panel').forEach(p => p.classList.remove('active'));
  toolsSection.style.display = '';
  heroSection.style.display  = '';
  mergeFiles.length = 0; imageFiles.length = 0;
  renderList('list-merge', mergeFiles, () => {});
  renderList('list-images', imageFiles, () => {});
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

$$('.tool-card').forEach(c => c.addEventListener('click', () => openTool(c.dataset.tool)));
document.addEventListener('click', e => { if (e.target.classList.contains('back-btn')) closeTool(); });

/* ── TOAST ──────────────────────────────────── */
function toast(msg, isError = false) {
  const t = $('toast');
  t.textContent = msg;
  t.className = 'toast show' + (isError ? ' error' : '');
  setTimeout(() => { t.className = 'toast'; }, 3500);
}

/* ── LOADING ────────────────────────────────── */
function setLoading(on, msg = 'Processing…') {
  $('loading-msg').textContent = msg;
  $('loading').classList.toggle('active', on);
}

/* ── HELPERS ────────────────────────────────── */
function fileSize(b) {
  if (b < 1024) return b + ' B';
  if (b < 1048576) return (b / 1024).toFixed(1) + ' KB';
  return (b / 1048576).toFixed(2) + ' MB';
}

function getFile(id) {
  const el = $(id);
  return el._file || (el.files && el.files[0]);
}

async function submitForm(url, fd, loadingMsg) {
  setLoading(true, loadingMsg);
  try {
    const res = await fetch(url, { method: 'POST', body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: 'Server error' }));
      throw new Error(err.error || 'Request failed');
    }
    const blob = await res.blob();
    const cd   = res.headers.get('Content-Disposition') || '';
    const m    = cd.match(/filename="?([^"]+)"?/);
    const name = m ? m[1] : 'output';
    const a    = document.createElement('a');
    a.href     = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    URL.revokeObjectURL(a.href);
    toast('Done! Your file is downloading.');
  } catch (err) {
    toast(err.message || 'Something went wrong', true);
  } finally {
    setLoading(false);
  }
}

/* ── DRAG-SORTABLE FILE LIST ─────────────────── */
function renderList(listId, arr, onRemove) {
  const list = $(listId);
  if (!list) return;
  list.innerHTML = '';
  arr.forEach((f, i) => {
    const chip = document.createElement('span');
    chip.className = 'file-chip';
    chip.draggable = true;
    chip.dataset.idx = i;
    chip.innerHTML = `📄 ${f.name} (${fileSize(f.size)}) <span class="remove" data-i="${i}">×</span>`;
    chip.querySelector('.remove').addEventListener('click', () => {
      arr.splice(i, 1);
      onRemove();
    });
    chip.addEventListener('dragstart', () => chip.classList.add('dragging'));
    chip.addEventListener('dragend',   () => chip.classList.remove('dragging'));
    chip.addEventListener('dragover',  e => { e.preventDefault(); chip.classList.add('drag-over'); });
    chip.addEventListener('dragleave', () => chip.classList.remove('drag-over'));
    chip.addEventListener('drop', e => {
      e.preventDefault();
      chip.classList.remove('drag-over');
      const fromIdx = parseInt(list.querySelector('.dragging')?.dataset.idx);
      if (isNaN(fromIdx) || fromIdx === i) return;
      const [moved] = arr.splice(fromIdx, 1);
      arr.splice(i, 0, moved);
      onRemove();
    });
    list.appendChild(chip);
  });
}

/* ── SINGLE FILE DROP ZONE ───────────────────── */
function setupDropZone(zoneId, inputId, selectedId, exts) {
  const zone  = $(zoneId);
  const input = $(inputId);
  const sel   = $(selectedId);

  function setFile(file) {
    sel.innerHTML = '';
    const chip = document.createElement('span');
    chip.className = 'file-chip';
    chip.innerHTML = `📄 ${file.name} (${fileSize(file.size)}) <span class="remove">×</span>`;
    chip.querySelector('.remove').addEventListener('click', () => {
      input._file = null;
      sel.innerHTML = '';
    });
    sel.appendChild(chip);
    input._file = file;
  }

  input.addEventListener('change', () => { if (input.files[0]) setFile(input.files[0]); });
  zone.addEventListener('dragover',  e => { e.preventDefault(); zone.classList.add('dragover'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('dragover'));
  zone.addEventListener('drop', e => {
    e.preventDefault();
    zone.classList.remove('dragover');
    const f = e.dataTransfer.files[0];
    if (f) {
      const ext = f.name.split('.').pop().toLowerCase();
      if (exts.includes(ext)) setFile(f);
      else toast(`Accepted: ${exts.join(', ')}`, true);
    }
  });
}

/* ── MULTI FILE DROP ZONE ────────────────────── */
function setupMultiDropZone(zoneId, inputId, arr, listId, exts) {
  const zone  = $(zoneId);
  const input = $(inputId);
  const rerender = () => renderList(listId, arr, rerender);

  function addFiles(files) {
    Array.from(files).forEach(f => {
      const ext = f.name.split('.').pop().toLowerCase();
      if (exts.includes(ext) && !arr.find(x => x.name === f.name)) arr.push(f);
      else if (!exts.includes(ext)) toast(`Skipped ${f.name} — not a supported type`, true);
    });
    rerender();
  }

  input.addEventListener('change', function() { if (this.files && this.files.length > 0) addFiles(this.files); });  zone.addEventListener('dragover',  e => { e.preventDefault(); zone.classList.add('dragover'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('dragover'));
  zone.addEventListener('drop', e => {
    e.preventDefault();
    zone.classList.remove('dragover');
    addFiles(e.dataTransfer.files);
  });
}

/* ── MERGE ───────────────────────────────────── */
setupMultiDropZone('drop-merge', 'input-merge', mergeFiles, 'list-merge', ['pdf']);

$('btn-merge').addEventListener('click', async () => {
  if (mergeFiles.length < 2) { toast('Please add at least 2 PDF files', true); return; }
  const fd = new FormData();
  mergeFiles.forEach(f => fd.append('files', f));
  fd.append('order', JSON.stringify(mergeFiles.map(f => f.name)));
  await submitForm('/api/merge', fd, 'Merging PDFs…');
});

/* ── SPLIT ───────────────────────────────────── */
setupDropZone('drop-split', 'input-split', 'selected-split', ['pdf']);

$$('input[name="split-mode"]').forEach(r => {
  r.addEventListener('change', () => {
    $('split-range-wrap').style.display = r.value === 'range' ? '' : 'none';
  });
});

$('btn-split').addEventListener('click', async () => {
  const f = getFile('input-split');
  if (!f) { toast('Please select a PDF file', true); return; }
  const mode = document.querySelector('input[name="split-mode"]:checked').value;
  const fd = new FormData();
  fd.append('file', f);
  fd.append('mode', mode);
  if (mode === 'range') {
    const ranges = $('split-ranges').value.trim();
    if (!ranges) { toast('Please enter page ranges', true); return; }
    fd.append('ranges', ranges);
  }
  await submitForm('/api/split', fd, 'Splitting PDF…');
});

/* ── REORDER ─────────────────────────────────── */
setupDropZone('drop-reorder', 'input-reorder', 'selected-reorder', ['pdf']);

let reorderTotal = 0;
let reorderOrder = [];

async function loadReorderChips(file) {
  setLoading(true, 'Reading PDF…');
  try {
    const fd = new FormData();
    fd.append('file', file);
    const res  = await fetch('/api/page-count', { method: 'POST', body: fd });
    const data = await res.json();
    reorderTotal = data.pages;
    reorderOrder = Array.from({ length: reorderTotal }, (_, i) => i + 1);
    renderReorderChips();
    $('reorder-hint').classList.remove('hidden');
    $('btn-reorder').disabled = false;
  } catch {
    toast('Could not read PDF page count', true);
  } finally {
    setLoading(false);
  }
}

function renderReorderChips() {
  const container = $('reorder-chips');
  container.classList.remove('hidden');
  container.innerHTML = '';
  reorderOrder.forEach((pageNum, i) => {
    const chip = document.createElement('div');
    chip.className = 'page-chip';
    chip.draggable = true;
    chip.dataset.idx = i;
    chip.textContent = `Page ${pageNum}`;
    chip.addEventListener('dragstart', () => chip.classList.add('dragging'));
    chip.addEventListener('dragend',   () => chip.classList.remove('dragging'));
    chip.addEventListener('dragover',  e => { e.preventDefault(); chip.classList.add('drag-over'); });
    chip.addEventListener('dragleave', () => chip.classList.remove('drag-over'));
    chip.addEventListener('drop', e => {
      e.preventDefault();
      chip.classList.remove('drag-over');
      const fromIdx = parseInt(container.querySelector('.dragging')?.dataset.idx);
      if (isNaN(fromIdx) || fromIdx === i) return;
      const [moved] = reorderOrder.splice(fromIdx, 1);
      reorderOrder.splice(i, 0, moved);
      renderReorderChips();
    });
    container.appendChild(chip);
  });
}

$('input-reorder').addEventListener('change', function () {
  if (this.files[0]) loadReorderChips(this.files[0]);
});

$('drop-reorder').addEventListener('drop', e => {
  e.preventDefault();
  $('drop-reorder').classList.remove('dragover');
  const f = e.dataTransfer.files[0];
  if (f && f.name.toLowerCase().endsWith('.pdf')) {
    $('input-reorder')._file = f;
    const sel = $('selected-reorder');
    sel.innerHTML = `<span class="file-chip">📄 ${f.name} (${fileSize(f.size)})</span>`;
    loadReorderChips(f);
  }
});

$('btn-reorder').addEventListener('click', async () => {
  const f = getFile('input-reorder');
  if (!f) { toast('Please select a PDF file', true); return; }
  const fd = new FormData();
  fd.append('file', f);
  fd.append('order', reorderOrder.join(','));
  await submitForm('/api/reorder', fd, 'Reordering pages…');
});

/* ── COMPRESS ────────────────────────────────── */
setupDropZone('drop-compress', 'input-compress', 'selected-compress', ['pdf']);

$('btn-compress').addEventListener('click', async () => {
  const f = getFile('input-compress');
  if (!f) { toast('Please select a PDF file', true); return; }
  const level = document.querySelector('input[name="compress-level"]:checked').value;
  const fd = new FormData();
  fd.append('file', f);
  fd.append('level', level);
  setLoading(true, 'Compressing PDF…');
  try {
    const res  = await fetch('/api/compress', { method: 'POST', body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ error: 'Server error' }));
      throw new Error(err.error || 'Compression failed');
    }
    const data = await res.json();
    if (!data.success) throw new Error(data.error || 'Compression failed');
    const stats = $('compress-stats');
    stats.classList.remove('hidden');
    stats.innerHTML = `<strong>✓ ${data.reduction}% smaller</strong> &nbsp;—&nbsp; ${fileSize(data.original_size)} → ${fileSize(data.compressed_size)}`;
    const a = document.createElement('a');
    a.href = `/api/download/${data.filename}`;
    a.download = data.filename;
    a.click();
    toast('PDF compressed!');
  } catch (err) {
    toast(err.message, true);
  } finally {
    setLoading(false);
  }
});

/* ── WATERMARK ───────────────────────────────── */
setupDropZone('drop-watermark', 'input-watermark', 'selected-watermark', ['pdf']);

$('btn-watermark').addEventListener('click', async () => {
  const f = getFile('input-watermark');
  if (!f) { toast('Please select a PDF file', true); return; }
  const fd = new FormData();
  fd.append('file', f);
  fd.append('text',      $('wm-text').value);
  fd.append('font_size', $('wm-size').value);
  fd.append('opacity',   $('wm-opacity').value);
  fd.append('color',     $('wm-color').value);
  await submitForm('/api/watermark', fd, 'Adding watermark…');
});

/* ── PDF TO WORD ─────────────────────────────── */
setupDropZone('drop-word', 'input-word', 'selected-word', ['pdf']);

$('btn-word').addEventListener('click', async () => {
  const f = getFile('input-word');
  if (!f) { toast('Please select a PDF file', true); return; }
  const fd = new FormData();
  fd.append('file', f);
  await submitForm('/api/pdf-to-word', fd, 'Converting to Word…');
});

/* ── IMAGES TO PDF ───────────────────────────── */
setupMultiDropZone('drop-images', 'input-images', imageFiles, 'list-images',
  ['jpg', 'jpeg', 'png', 'webp', 'bmp', 'tiff', 'gif']);

$('btn-images').addEventListener('click', async () => {
  if (!imageFiles.length) { toast('Please add at least one image', true); return; }
  const fd = new FormData();
  imageFiles.forEach(f => fd.append('files', f));
  await submitForm('/api/images-to-pdf', fd, 'Building PDF…');
});

/* ── PPTX TO PDF ─────────────────────────────── */
setupDropZone('drop-pptx', 'input-pptx', 'selected-pptx', ['pptx']);

$('btn-pptx').addEventListener('click', async () => {
  const f = getFile('input-pptx');
  if (!f) { toast('Please select a PPTX file', true); return; }
  const fd = new FormData();
  fd.append('file', f);
  await submitForm('/api/pptx-to-pdf', fd, 'Converting presentation…');
});

/* ── NUMBER PAGES ────────────────────────────── */
setupDropZone('drop-number', 'input-number', 'selected-number', ['pdf']);

$('btn-number').addEventListener('click', async () => {
  const f = getFile('input-number');
  if (!f) { toast('Please select a PDF file', true); return; }
  const fd = new FormData();
  fd.append('file', f);
  fd.append('position',  $('num-position').value);
  fd.append('start',     $('num-start').value);
  fd.append('font_size', $('num-size').value);
  fd.append('format',    $('num-format').value);
  await submitForm('/api/number-pages', fd, 'Adding page numbers…');
});
