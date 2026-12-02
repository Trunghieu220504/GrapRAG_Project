import threading
from backend.pipeline import Pipeline
from backend.store import ProjectStore, uid


class OfflineModel:
    def health(self):
        return {'ready': False}


def test_pipeline_resumes_parsing_before_attempting_extraction(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path, 'resume')
    document = store.add_document('source.pdf', 'hash', '.pdf')
    options = {'start_page': 1, 'end_page': 2, 'ocr': False, 'vectors': False, 'communities': False}
    job = uid()
    store.execute('INSERT INTO jobs(id,document_id,status,stage) VALUES(?,?,?,?)', (job, document, 'queued', 'read'))
    pipeline = Pipeline(OfflineModel())
    pipeline.cancel_flags[job] = threading.Event()
    def fail_on_second_page(*args, **kwargs):
        kwargs['on_page'](1, [{'text': 'Original first page.', 'page': 1}])
        raise ValueError('Trang 2 needs OCR')
    monkeypatch.setattr('backend.pipeline.parse_document', fail_on_second_page)
    pipeline.run(store, job, document, options)
    assert store.meta('parsed_pages_' + document) == [1]
    assert not store.meta('parse_complete_' + document)
    assert len(store.chunks(document)) == 1
    def resume_second_page(*args, **kwargs):
        assert kwargs['skip_pages'] == {1}
        assert args[3] is True
        kwargs['on_page'](2, [{'text': 'Second page read using OCR.', 'page': 2}])
        return []
    monkeypatch.setattr('backend.pipeline.parse_document', resume_second_page)
    pipeline.run(store, job, document, {**options, 'ocr': True})
    assert store.meta('parse_complete_' + document) is True
    assert [c['page'] for c in store.chunks(document)] == [1, 2]
    assert store.meta('scope_' + document)['ocr'] is True
    assert 'Can cai Ollama' in store.rows('SELECT error FROM jobs WHERE id=?', (job,))[0]['error']
    pipeline.worker.shutdown()
