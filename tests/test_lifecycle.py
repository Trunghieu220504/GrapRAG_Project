import json
from fastapi.testclient import TestClient
from backend.evaluation import graph_metrics, load_run, retrieval_metrics, run_evaluation, list_runs
from backend.linking import enrich, sentence_hits, _pattern
from backend.main import create_app
from backend.store import ProjectStore

TEXTS = [
    'Dân chủ gắn với nhân dân. Nhà nước phục vụ nhân dân.',
    'Văn hóa và đạo đức là gốc của con người.',
    'Dân chủ cũng cần kỷ luật.',
]


def entity(name, evidence):
    return {'name': name, 'type': 'CONCEPT', 'description': name, 'evidence': evidence}


def build(tmp_path, texts=TEXTS, name='course'):
    store = ProjectStore(tmp_path, name)
    doc = store.add_document(name + '.pdf', 'hash-' + name, '.pdf')
    store.add_chunks(doc, [{'text': t, 'page': i + 1} for i, t in enumerate(texts)])
    return store, doc


def extract_one(store, chunk, names):
    store.save_extraction(chunk['id'], {'entities': [entity(n, chunk['text']) for n in names], 'relationships': []})


# ------------------------------------------------------------------ linking

def test_longest_name_wins_when_one_entity_sits_inside_another():
    patterns = [('a', _pattern('Hồ Chí Minh')), ('b', _pattern('tư tưởng Hồ Chí Minh')), ('c', _pattern('nhân dân'))]
    hits = sentence_hits('Tư tưởng Hồ Chí Minh vì nhân dân.', patterns)
    assert [h[0] for h in hits] == ['b', 'c']


def test_names_match_whole_words_only():
    assert not _pattern('dân chủ').search('phi dân chủng')
    assert _pattern('dân chủ').search('Nền Dân Chủ mới')


def test_cooccurrence_adds_weak_edges_with_sentence_evidence_and_is_idempotent(tmp_path):
    store, _ = build(tmp_path)
    first = store.chunks()[0]
    extract_one(store, first, ['Dân chủ', 'nhân dân'])
    store.clear_stale('communities_stale')
    store.clear_stale('vectors_stale')
    report = enrich(store)
    assert report['inferred_edges'] == 1
    edge = store.graph()['edges'][0]
    assert edge['relation'] == 'RELATES_TO'
    quotes = [r['quote'] for r in store.rows('SELECT quote FROM relationship_evidence WHERE relationship_id=?', (edge['id'],))]
    assert quotes == ['Dân chủ gắn với nhân dân.']
    assert store.stale() == {'communities': True, 'vectors': True}
    again = enrich(store)
    assert again['inferred_edges'] == 1 and len(store.graph()['edges']) == 1


def test_mention_scan_gives_evidence_in_chunks_the_model_did_not_extract_from(tmp_path):
    store, _ = build(tmp_path)
    extract_one(store, store.chunks()[0], ['Dân chủ', 'nhân dân'])
    enrich(store)
    third = store.chunks()[2]
    assert [e['name'] for e in store.chunk_entities(third['id'])] == ['Dân chủ']


def test_typed_relations_are_not_duplicated_by_cooccurrence(tmp_path):
    store, _ = build(tmp_path)
    chunk = store.chunks()[0]
    store.save_extraction(chunk['id'], {'entities': [entity('Dân chủ', chunk['text']), entity('nhân dân', chunk['text'])],
                                         'relationships': [{'source': 'Dân chủ', 'target': 'nhân dân', 'relation': 'BASED_ON',
                                                            'evidence': 'Dân chủ gắn với nhân dân.'}]})
    report = enrich(store)
    assert report['pairs_already_typed'] == 1 and report['inferred_edges'] == 0
    assert [e['relation'] for e in store.graph()['edges']] == ['BASED_ON']


def test_hub_entities_get_no_mention_evidence_and_need_repeated_pairs(tmp_path):
    texts = [f'Tư tưởng chung xuất hiện cùng ý {i:03d} duy nhất.' for i in range(40)]
    store, _ = build(tmp_path, texts, 'hub')
    chunks = store.chunks()
    extract_one(store, chunks[0], ['Tư tưởng chung', f'ý {0:03d}'])
    report = enrich(store)
    assert report['hubs'] == 1
    assert not [e for e in store.chunk_entities(chunks[5]['id']) if e['name'] == 'Tư tưởng chung']
    assert report['hub_pairs_dropped'] >= 1 and report['inferred_edges'] == 0


def test_enrichment_runs_offline_through_the_pipeline_without_a_model(tmp_path):
    from backend.pipeline import Pipeline

    class Down:
        def health(self):
            return {'ready': False}
    store, doc = build(tmp_path)
    extract_one(store, store.chunks()[0], ['Dân chủ', 'nhân dân'])
    pipeline = Pipeline(Down())
    job = pipeline.submit(store, doc, {'start_page': 1, 'indexes_only': True, 'cooccur': True, 'consolidate': True,
                                       'communities': True, 'vectors': False})
    pipeline.futures[job].result(timeout=30)
    assert store.rows('SELECT status FROM jobs')[0]['status'] == 'completed'
    assert any(e['relation'] == 'RELATES_TO' for e in store.graph()['edges'])
    assert store.stale()['communities'] is False       # communities were rebuilt, vectors still outdated
    assert store.stale()['vectors'] is True
    pipeline.worker.shutdown()


# ------------------------------------------------------------------ stale flags and pruning

def test_graph_changes_mark_indexes_stale_and_rebuilds_clear_them(tmp_path):
    from backend.communities import build_communities
    store, _ = build(tmp_path)
    assert store.stale() == {'communities': True, 'vectors': True}      # new chunks outdate whatever existed
    extract_one(store, store.chunks()[0], ['Dân chủ', 'nhân dân'])
    build_communities(store)
    assert store.stale() == {'communities': False, 'vectors': True}
    store.consolidate_entities(dry_run=True)
    assert store.stale()['communities'] is False                         # a dry run changes nothing
    store.consolidate_entities()
    assert store.stale()['communities'] is True


def test_prune_keeps_only_the_active_vector_generation(tmp_path):
    from backend.vectors import Embeddings
    store, _ = build(tmp_path)
    for name in ('old1', 'old2', 'active'):
        (store.path / 'vectors' / name).mkdir()
        (store.path / 'vectors' / name / 'x.txt').write_text(name)
    store.meta('vector_generation', 'active')
    assert Embeddings.prune(store) == 2
    assert [d.name for d in (store.path / 'vectors').iterdir()] == ['active']


# ------------------------------------------------------------------ delete and reset

def test_purge_document_keeps_entities_shared_with_other_documents(tmp_path):
    store, doc_a = build(tmp_path)
    doc_b = store.add_document('second.pdf', 'hash-second', '.pdf')
    store.add_chunks(doc_b, [{'text': 'Dân chủ cần pháp luật. Pháp luật bảo vệ nhân dân.', 'page': 1}])
    chunk_a, chunk_b = store.chunks(doc_a)[0], store.chunks(doc_b)[0]
    store.save_extraction(chunk_a['id'], {'entities': [entity('Dân chủ', chunk_a['text']), entity('nhân dân', chunk_a['text'])],
                                           'relationships': [{'source': 'Dân chủ', 'target': 'nhân dân', 'relation': 'BASED_ON',
                                                              'evidence': 'Dân chủ gắn với nhân dân.'}]})
    store.save_extraction(chunk_b['id'], {'entities': [entity('Dân chủ', chunk_b['text']), entity('pháp luật', chunk_b['text'])],
                                           'relationships': []})
    (store.path / 'documents' / (doc_a + '.pdf')).write_bytes(b'%PDF')
    result = store.purge_document(doc_a)
    assert result['chunks_removed'] == len(TEXTS)
    assert sorted(e['name'] for e in store.graph()['nodes']) == ['Dân chủ', 'pháp luật']
    assert store.graph()['edges'] == []
    assert [d['id'] for d in store.documents()] == [doc_b]
    assert not (store.path / 'documents' / (doc_a + '.pdf')).exists()
    assert store.rows("SELECT id FROM chunks_fts WHERE chunks_fts MATCH '\"Dân\"'") == [{'id': chunk_b['id']}]
    assert store.stale()['vectors'] is True


def test_reset_keeps_the_file_and_row_but_clears_everything_derived(tmp_path):
    store, doc = build(tmp_path)
    store.meta('parse_complete_' + doc, True)
    store.meta('scope_' + doc, {'start_page': 1})
    extract_one(store, store.chunks()[0], ['Dân chủ'])
    (store.path / 'documents' / (doc + '.pdf')).write_bytes(b'%PDF')
    store.purge_document(doc, keep_file=True)
    assert store.chunks() == [] and store.graph()['nodes'] == []
    assert store.meta('parse_complete_' + doc) is None and store.meta('scope_' + doc) is None
    assert [d['id'] for d in store.documents()] == [doc]
    assert (store.path / 'documents' / (doc + '.pdf')).exists()


def test_delete_endpoints_and_busy_guard(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post('/api/projects', json={'id': 'alpha', 'name': 'Alpha'})
        store, doc = build(tmp_path, name='alpha')
        conversation = client.post('/api/projects/alpha/conversations').json()['id']
        store.execute("INSERT INTO jobs(id,document_id,status,stage) VALUES('j1',?,'running','x')", (doc,))
        assert client.delete(f'/api/projects/alpha/documents/{doc}').status_code == 409
        assert client.delete('/api/projects/alpha').status_code == 409
        store.execute("UPDATE jobs SET status='completed'")
        assert client.post(f'/api/projects/alpha/documents/{doc}/reset').json()['chunks_removed'] == len(TEXTS)
        assert client.delete(f'/api/projects/alpha/documents/{doc}').status_code == 200
        assert client.delete(f'/api/projects/alpha/documents/{doc}').status_code == 404
        assert client.delete(f'/api/projects/alpha/conversations/{conversation}').status_code == 200
        assert client.delete(f'/api/projects/alpha/conversations/{conversation}').status_code == 404
        assert client.get('/api/projects/alpha/readiness').json()['stale']['vectors'] is True
        assert client.delete('/api/projects/alpha').status_code == 200
        assert client.get('/api/projects/alpha/documents').status_code == 404
        assert not (tmp_path / 'alpha').exists()


def test_maintenance_needs_text_then_enriches_offline(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post('/api/projects', json={'id': 'alpha', 'name': 'Alpha'})
        assert client.post('/api/projects/alpha/maintenance', json={}).status_code == 409
        store, _ = build(tmp_path, name='alpha')
        extract_one(store, store.chunks()[0], ['Dân chủ', 'nhân dân'])
        job = client.post('/api/projects/alpha/maintenance', json={'rebuild': False})
        assert job.status_code == 200
        import time
        for _ in range(100):
            status = client.get('/api/projects/alpha/jobs').json()[0]['status']
            if status not in ('queued', 'running'):
                break
            time.sleep(0.1)
        assert status == 'completed'
        assert any(e['relation'] == 'RELATES_TO' for e in client.get('/api/projects/alpha/graph').json()['edges'])


# ------------------------------------------------------------------ evaluation

DATASET = {'name': 'tiny', 'questions': [
    {'id': 'q1', 'type': 'concept', 'question': 'Dân chủ gắn với gì?', 'pages': [1], 'evidence': ['gắn với nhân dân'],
     'keywords': ['nhân dân'], 'entities': ['Dân chủ', 'nhân dân'], 'links': [['Dân chủ', 'nhân dân'], ['Dân chủ', 'Văn hóa']]},
    {'id': 'q2', 'type': 'factoid', 'question': 'Đạo đức là gì?', 'pages': [2], 'evidence': ['gốc của con người'],
     'keywords': ['gốc'], 'entities': ['Đạo đức'], 'links': []},
    {'id': 'q3', 'type': 'factoid', 'question': 'Không có trong sách?', 'pages': [9], 'evidence': ['cụm từ không tồn tại'],
     'keywords': [], 'entities': [], 'links': []},
    {'id': 'x1', 'type': 'out_of_scope', 'question': 'Thời tiết hôm nay?', 'answerable': False},
]}


def tiny_project(tmp_path):
    store, _ = build(tmp_path)
    extract_one(store, store.chunks()[0], ['Dân chủ', 'nhân dân'])
    extract_one(store, store.chunks()[1], ['Văn hóa', 'Đạo đức'])
    enrich(store)
    path = tmp_path / 'dataset.json'
    path.write_text(json.dumps(DATASET, ensure_ascii=False), encoding='utf-8')
    return store, str(path)


def test_graph_metrics_count_connectivity_and_provenance(tmp_path):
    store, _ = tiny_project(tmp_path)
    m = graph_metrics(store)
    assert m['nodes'] == 4 and m['inferred_edges'] == 2 and m['typed_edges'] == 0
    assert m['components'] == 2 and m['isolated'] == 0 and m['non_isolated_ratio'] == 1.0
    assert m['largest_component_ratio'] == 0.5
    assert m['quote_verbatim_ratio'] == 1.0 and m['entity_evidence_ratio'] == 1.0


def test_graph_metrics_flag_isolated_entities_and_fabricated_quotes(tmp_path):
    store, _ = build(tmp_path)
    chunk = store.chunks()[0]
    extract_one(store, chunk, ['Dân chủ'])
    store.execute("UPDATE entity_evidence SET quote='câu không có trong văn bản'")
    m = graph_metrics(store)
    assert m['isolated'] == 1 and m['non_isolated_ratio'] == 0.0
    assert m['quote_verbatim_ratio'] == 0.0


def test_retrieval_metrics_work_without_vectors_and_skip_uncovered_questions(tmp_path):
    store, path = tiny_project(tmp_path)
    from backend.evaluation import load_dataset
    result = retrieval_metrics(store, load_dataset(path)['questions'])
    assert result['covered_questions'] == 2 and result['skipped_questions'] == ['q3']
    assert set(result['by_source']) == {'fused', 'lexical', 'vector', 'graph'}
    assert result['by_source']['vector']['hit6'] == 0.0           # no vector index in this project
    assert result['by_source']['lexical']['hit6'] > 0
    assert 0 <= result['by_source']['fused']['mrr'] <= 1


def test_run_is_saved_listed_and_loadable_and_ids_are_validated(tmp_path):
    store, path = tiny_project(tmp_path)
    report = run_evaluation(store, dataset=path, label='thu')
    assert report['gold']['entity_recall'] == 1.0
    assert report['gold']['link_recall'] == 0.5                       # Dân chủ-nhân dân yes, Dân chủ-Văn hóa no
    assert report['stale']['vectors'] is True
    runs = list_runs(store)
    assert runs[0]['id'] == report['id'] and runs[0]['label'] == 'thu'
    assert load_run(store, report['id'])['summary']['nodes'] == 4
    for bad in ('../project', '2026', ''):
        try:
            load_run(store, bad)
            raise AssertionError(bad)
        except ValueError:
            pass


class Scripted:
    def health(self):
        return {'ready': True}

    def generate(self, *args, **kwargs):
        return {'answer': 'Dân chủ gắn với nhân dân [1].', 'citation_ids': [1]}


def test_answer_metrics_score_keywords_citations_and_abstention(tmp_path):
    from backend.evaluation import answer_metrics, load_dataset
    store, path = tiny_project(tmp_path)
    result = answer_metrics(store, Scripted(), load_dataset(path)['questions'])
    assert result['answerable_questions'] == 2 and result['out_of_scope_questions'] == 1
    assert result['has_citation_ratio'] == 1.0
    assert result['keyword_recall'] == 0.5                            # 'nhân dân' appears, 'gốc' does not
    assert result['correct_abstention_ratio'] == 1.0                  # nothing is retrieved for the off-topic question, so no model call


def test_evaluation_endpoint_runs_in_background_and_reports_progress(tmp_path):
    import time
    with TestClient(create_app(tmp_path)) as client:
        client.post('/api/projects', json={'id': 'alpha', 'name': 'Alpha'})
        store, _ = build(tmp_path, name='alpha')
        extract_one(store, store.chunks()[0], ['Dân chủ', 'nhân dân'])
        assert client.get('/api/projects/alpha/evaluations').json() == {'runs': [], 'running': None}
        assert client.post('/api/projects/alpha/evaluations', json={'label': 'api'}).status_code == 200
        for _ in range(300):
            state = client.get('/api/projects/alpha/evaluations').json()['running']
            if state['status'] != 'running':
                break
            time.sleep(0.1)
        assert state['status'] == 'completed', state
        listing = client.get('/api/projects/alpha/evaluations').json()['runs']
        assert listing[0]['label'] == 'api'
        assert client.get('/api/projects/alpha/evaluations/' + state['run']).json()['graph']['nodes'] == 2
        assert client.get('/api/projects/alpha/evaluations/bad-id').status_code == 404
