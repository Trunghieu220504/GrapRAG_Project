import threading
from backend.pipeline import Pipeline
from backend.store import ProjectStore, uid


class SelectiveModel:
    broken = True
    calls = []

    def health(self):
        return {'ready': True}

    def extract(self, text):
        self.calls.append(text)
        if self.broken and text.startswith('Bad'):
            raise ValueError('Entity invented is not in sentence')
        return {'entities':[{'name':text.split()[0], 'type':'CONCEPT', 'description':text, 'evidence':text}],
                'relationships':[]}


def test_invalid_chunk_does_not_block_later_facts_and_resume_retries_only_failed(tmp_path):
    store = ProjectStore(tmp_path, 'recovery')
    doc = store.add_document('source.pdf', 'hash', '.pdf')
    store.add_chunks(doc, [{'text':'Bad source sentence.', 'page':1}, {'text':'Good source sentence.', 'page':2}])
    model = SelectiveModel()
    model.calls = []
    pipeline = Pipeline(model)
    def run():
        job = uid()
        store.execute('INSERT INTO jobs(id,document_id,status,stage) VALUES(?,?,?,?)', (job,doc,'queued','extract'))
        pipeline.cancel_flags[job] = threading.Event()
        pipeline.run(store,job,doc,{'start_page':1,'end_page':2,'ocr':False,'communities':False,'vectors':False})
        return store.rows('SELECT * FROM jobs WHERE id=?',(job,))[0]
    first = run()
    assert first['status'] == 'partial'
    assert first['done'] == 1 and first['total'] == 2
    assert len(store.graph()['nodes']) == 1
    assert store.graph()['nodes'][0]['name'] == 'Good'
    errors = store.extraction_audit(doc)
    assert len(errors) == 1 and errors[0]['page'] == 1 and 'invented' in errors[0]['error']
    assert store.extraction_audit(doc)[0]['processed'] == 0
    assert model.calls.count('Good source sentence.') == 1
    assert len(store.graph()['nodes']) == 1
    pipeline.worker.shutdown()


def test_all_invalid_chunks_stay_failed_not_fake_completed(tmp_path):
    store = ProjectStore(tmp_path, 'failed')
    doc = store.add_document('source.pdf', 'hash', '.pdf')
    store.add_chunks(doc,[{'text':'Bad source sentence.', 'page':1}])
    model = SelectiveModel()
    pipeline = Pipeline(model)
    job = uid()
    store.execute('INSERT INTO jobs(id,document_id,status,stage) VALUES(?,?,?,?)',(job,doc,'queued','extract'))
    pipeline.cancel_flags[job] = threading.Event()
    pipeline.run(store,job,doc,{'start_page':1,'end_page':1,'ocr':False,'communities':False,'vectors':False})
    row=store.rows('SELECT * FROM jobs WHERE id=?',(job,))[0]
    assert row['status'] == 'failed' and row['done'] == 0
    assert 'invented' in store.extraction_audit(doc)[0]['error']
    assert not store.graph()['nodes']
    pipeline.worker.shutdown()
