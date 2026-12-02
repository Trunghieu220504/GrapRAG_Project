import pytest
import pymupdf
from backend.documents import parse_document, normalize_text


def test_short_readable_page_does_not_require_ocr(tmp_path):
    path = tmp_path / 'short.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 80), '162\nGovernment')
        doc.save(path)
    warnings = []
    result = parse_document(path, on_warning=warnings.append)
    assert result[0]['page'] == 1
    assert 'Government' in result[0]['text']
    assert warnings and warnings[0]['page'] == 1


def test_blank_page_warns_and_keeps_later_page_numbers(tmp_path):
    path = tmp_path / 'blank.pdf'
    with pymupdf.open() as doc:
        doc.new_page()
        page = doc.new_page()
        page.insert_text((60, 80), 'A readable sentence with enough meaningful text.')
        doc.save(path)
    warnings = []
    result = parse_document(path, on_warning=warnings.append)
    assert [c['page'] for c in result] == [2]
    assert warnings[0]['code'] == 'blank_page'


def test_scanned_page_still_requires_ocr_and_preserves_prior_page_callback(tmp_path):
    image_doc = pymupdf.open()
    p = image_doc.new_page()
    for i in range(15):
        p.insert_text((40, 50+i*25), 'Scanned educational document with text', fontsize=15)
    image = p.get_pixmap().tobytes('png')
    path = tmp_path / 'scan.pdf'
    with pymupdf.open() as doc:
        p = doc.new_page()
        p.insert_text((60, 80), 'First page with enough meaningful text preserved.')
        p = doc.new_page()
        p.insert_image(p.rect, stream=image)
        doc.save(path)
    image_doc.close()
    pages = []
    with pytest.raises(ValueError, match='Trang 2'):
        parse_document(path, on_page=lambda number, chunks: pages.append((number, chunks)))
    assert len(pages) == 1 and pages[0][0] == 1


def test_native_order_preserves_lines_when_coordinates_are_misleading(tmp_path):
    path = tmp_path / 'order.pdf'
    with pymupdf.open() as doc:
        p = doc.new_page()
        p.insert_text((60, 150), 'FIRST sentence from the native reading order.')
        p.insert_text((60, 80), 'SECOND sentence stored later in the text stream.')
        doc.save(path)
    text = parse_document(path)[0]['text']
    assert text.index('FIRST') < text.index('SECOND')


def test_normalization_preserves_unicode_and_normalizes_layout_characters():
    assert normalize_text('Ho\u0302\u0300\u00a0Chi\u0301\nMinh\u00ad') == 'H\u1ed3 Ch\u00ed Minh-'


def test_skip_checkpointed_pages_calls_back_only_remaining_pages(tmp_path):
    path = tmp_path / 'resume.pdf'
    with pymupdf.open() as doc:
        for i in range(3):
            p = doc.new_page()
            p.insert_text((60, 80), f'Page {i+1} has a meaningful educational sentence.')
        doc.save(path)
    pages = []
    result = parse_document(path, skip_pages={1, 2}, on_page=lambda page, chunks: pages.append(page))
    assert pages == [3] and result[0]['page'] == 3


def test_ocr_can_read_a_real_scanned_page_when_language_data_is_installed(tmp_path):
    from backend.documents import ocr_status
    if not ocr_status()['ready']:
        pytest.skip('OCR language files not installed')
    path = tmp_path / 'scanned.pdf'
    with pymupdf.open() as image_doc:
        p = image_doc.new_page()
        p.insert_text((60, 100), 'Education and national independence', fontsize=20)
        image = p.get_pixmap().tobytes('png')
    with pymupdf.open() as doc:
        p = doc.new_page()
        p.insert_image(p.rect, stream=image)
        doc.save(path)
    warnings = []
    chunks = parse_document(path, ocr=True, on_warning=warnings.append)
    assert 'Education' in chunks[0]['text']
    assert warnings[0]['code'] == 'ocr_used'


def test_checkpoint_is_idempotent_and_project_scoped(tmp_path):
    from backend.store import ProjectStore
    a, b = ProjectStore(tmp_path, 'one'), ProjectStore(tmp_path, 'two')
    doc = a.add_document('a.pdf', 'hash', '.pdf')
    a.checkpoint_page(doc, 1, [{'text': 'First source page.', 'page': 1}])
    a.checkpoint_page(doc, 1, [{'text': 'Duplicate must not overwrite source.', 'page': 1}])
    a.checkpoint_page(doc, 2, [])
    assert len(a.chunks(doc)) == 1
    assert a.meta('parsed_pages_' + doc) == [1, 2]
    assert not b.chunks() and b.meta('parsed_pages_' + doc) is None
