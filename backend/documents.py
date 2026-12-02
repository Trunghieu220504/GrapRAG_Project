import re
import shutil
import subprocess
import tempfile
import os
import unicodedata
from pathlib import Path
import pymupdf
from docx import Document

PARSER_VERSION = 2
TESSDATA = Path(__file__).resolve().parents[1] / 'data' / 'models' / 'tessdata'


def normalize_text(text):
    text = unicodedata.normalize('NFC', text).replace('\u00ad', '-')
    return ' '.join(text.split())


def ocr_status():
    candidates = [os.environ.get('TESSDATA_PREFIX'), str(TESSDATA)]
    try:
        candidates.append(pymupdf.get_tessdata())
    except RuntimeError:
        pass
    for candidate in candidates:
        if candidate and all((Path(candidate) / (lang + '.traineddata')).is_file() for lang in ('vie', 'eng')):
            return {'ready': True, 'path': str(candidate), 'languages': ['vie', 'eng']}
    return {'ready': False, 'path': str(TESSDATA), 'languages': []}


def page_has_visible_content(page):
    # A small grayscale render distinguishes blank pages from scans without loading a full-resolution image.
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(0.4, 0.4), colorspace=pymupdf.csGRAY, alpha=False)
    pixels = pixmap.samples
    return sum(value < 225 for value in pixels) / max(1, len(pixels)) > 0.001


def render_page_image(pdf_path, page, target, zoom=1.5):
    """Render one PDF page (1-based) to a JPEG cached at target. Raises ValueError for an invalid page."""
    target = Path(target)
    if target.exists():
        return target
    with pymupdf.open(pdf_path) as document:
        if document.needs_pass or not 1 <= page <= len(document):
            raise ValueError('Trang PDF khong hop le.')
        pixmap = document[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix('.partial')
        partial.write_bytes(pixmap.tobytes('jpeg', jpg_quality=82))
        partial.replace(target)
    return target


def split_text(text, page=None, limit=1100):
    words = text.split()
    result, current, size = [], [], 0
    for word in words:
        if current and size + len(word) + 1 > limit:
            result.append({'text': ' '.join(current), 'page': page})
            current, size = [], 0
        current.append(word)
        size += len(word) + 1
    if current:
        result.append({'text': ' '.join(current), 'page': page})
    return result


def parse_document(path, start_page=1, end_page=None, ocr=False, *,
                   on_warning=None, on_page=None, skip_pages=None, check_cancel=None):
    path = Path(path)
    warn = on_warning or (lambda warning: None)
    checkpoint = on_page or (lambda page, chunks: None)
    check = check_cancel or (lambda: None)
    skip_pages = skip_pages or set()
    if path.suffix.lower() == '.pdf':
        chunks = []
        with pymupdf.open(path) as document:
            if document.needs_pass:
                raise ValueError('PDF co mat khau; hay mo khoa truoc khi nhap.')
            end = min(end_page or len(document), len(document))
            if start_page > end:
                raise ValueError('Khoang trang khong hop le.')
            for index in range(start_page - 1, end):
                check()
                if index + 1 in skip_pages:
                    continue
                page = document[index]
                # This textbook has a correct native text stream but misleading word coordinates.
                text = normalize_text(page.get_text(sort=False))
                meaningful = re.sub(r'[\W\d_]', '', text)
                if not meaningful and not page_has_visible_content(page):
                    warn({'page': index + 1, 'code': 'blank_page',
                          'message': f'Trang PDF {index+1} trong; khong co noi dung de lap chi muc.'})
                    checkpoint(index + 1, [])
                    continue
                # Sparse real text is not evidence of a scan: keep it and flag it for review.
                if meaningful and len(meaningful) < 25:
                    warn({'page': index + 1, 'code': 'sparse_text',
                          'message': f'Trang PDF {index+1} chi co it van ban; giu nguyen va can kiem tra nguon.'})
                if not meaningful:
                    if not ocr:
                        raise ValueError(f'Trang {index+1} co noi dung hien thi nhung khong co lop van ban. '
                                         'Bat OCR; cac trang da doc duoc giu lai de tiep tuc.')
                    status = ocr_status()
                    if not status['ready']:
                        raise ValueError(f'Trang {index+1} can OCR nhung thieu vie/eng.traineddata. '
                                         'Chay .venv\\Scripts\\python.exe scripts\\setup_ocr.py roi Tiep tuc.')
                    try:
                        textpage = page.get_textpage_ocr(language='vie+eng', dpi=200, full=True, tessdata=status['path'])
                        text = normalize_text(page.get_text(textpage=textpage, sort=False))
                    except Exception as exc:
                        raise ValueError(f'OCR trang {index+1} that bai: {type(exc).__name__}: {str(exc)[:200]}') from exc
                    if not re.sub(r'[\W\d_]', '', text):
                        raise ValueError(f'OCR trang {index+1} khong doc duoc chu; can kiem tra trang nguon.')
                    warn({'page': index + 1, 'code': 'ocr_used', 'message': f'Trang PDF {index+1} da doc bang OCR; can kiem tra do dung.'})
                page_chunks = split_text(text, index + 1)
                check()
                checkpoint(index + 1, page_chunks)
                chunks.extend(page_chunks)
        return chunks
    if path.suffix.lower() == '.docx':
        document = Document(path)
        parts = [p.text for p in document.paragraphs if p.text.strip()]
        parts.extend(' | '.join(cell.text for cell in row.cells) for table in document.tables for row in table.rows)
        chunks = split_text('\n'.join(parts))
        if not chunks:
            raise ValueError('Tai lieu Word khong co van ban doc duoc.')
        return chunks
    if path.suffix.lower() == '.doc':
        executable = shutil.which('soffice') or shutil.which('libreoffice')
        if not executable:
            candidate = Path('C:/Program Files/LibreOffice/program/soffice.exe')
            executable = str(candidate) if candidate.exists() else None
        if not executable:
            raise ValueError('DOC can LibreOffice, hoac hay chuyen thanh DOCX/PDF.')
        with tempfile.TemporaryDirectory() as temporary:
            result = subprocess.run([executable, '--headless', '--convert-to', 'docx', '--outdir', temporary, str(path)],
                                    capture_output=True, timeout=90)
            converted = Path(temporary) / (path.stem + '.docx')
            if result.returncode or not converted.exists():
                raise ValueError('Khong chuyen duoc DOC. Hay luu tai lieu thanh DOCX.')
            return parse_document(converted)
    raise ValueError('Chi ho tro PDF, DOCX va DOC.')
