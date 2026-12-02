import threading
from backend.entities import canonical_key, clean_name, is_front_matter, is_noise, normalize_type
from backend.llm import Ollama, explicit_relation_types, resolve_mentions
from backend.pipeline import Pipeline
from backend.store import ProjectStore, uid


def test_noise_filter_drops_markers_but_keeps_real_entities():
    for name, kind in [('165-QĐ/BTGTW', 'WORK'), ('t.2', 'WORK'), ('tr.613', 'WORK'), ('Sđd', 'WORK'),
                       ('1993', 'CONCEPT'), ('Hà Nội', 'PERSON'), ('hệ', 'CONCEPT'), ('biên soạn bộ giáo trình các', 'WORK'),
                       ('GIÁO DỤC VÀ ĐÀO TẠO NHÀ XUẤT BẢN CHÍNH TRỊ QUỐC GIA SỰ THẬT', 'WORK')]:
        assert is_noise(name, kind), name
    for name, kind in [('Hồ Chí Minh', 'PERSON'), ('UNESCO', 'ORGANIZATION'), ('Đại hội XI', 'EVENT'),
                       ('dân chủ', 'CONCEPT'), ('Cần', 'CONCEPT'), ('HIV/AIDS', 'CONCEPT')]:
        assert not is_noise(name, kind), name


def test_generic_people_become_concepts_and_headings_are_sentence_cased():
    assert normalize_type('nhân dân', 'PERSON') == 'CONCEPT'
    assert normalize_type('Hồ Chí Minh', 'PERSON') == 'PERSON'
    assert clean_name(' ĐẠI ĐOÀN KẾT TOÀN DÂN TỘC ') == 'Đại đoàn kết toàn dân tộc'
    assert clean_name('UNESCO') == 'UNESCO'


def test_canonical_key_merges_variants_but_not_distinct_entities():
    same = {canonical_key(n, 'PERSON') for n in ('Hồ Chí Minh', 'Chủ tịch Hồ Chí Minh', 'Hồ Chi Minh', 'Người', 'Hồ Chủ tịch')}
    assert len(same) == 1
    assert canonical_key('tư tưởng Hồ Chí Minh', 'CONCEPT') != canonical_key('Hồ Chí Minh', 'PERSON')
    assert canonical_key('dân chủ', 'CONCEPT') != canonical_key('dân chủ gián tiếp', 'CONCEPT')
    assert canonical_key('Đại hội VI', 'EVENT') != canonical_key('Đại hội VII', 'EVENT')
    assert canonical_key('Chủ tịch nước', 'PERSON') != canonical_key('Hồ Chí Minh', 'PERSON')


def test_relation_cues_cover_common_verbs_and_stay_silent_without_one():
    assert 'BASED_ON' in explicit_relation_types('Hồ Chí Minh chú ý kế thừa tư tưởng nhân trị.')
    assert 'AUTHORED' in explicit_relation_types('Trong Di chúc, Hồ Chí Minh viết:')
    assert 'CONTRASTS_WITH' in explicit_relation_types('Dùng bạo lực cách mạng để chống lại bạo lực phản cách mạng.')
    both = explicit_relation_types('Đảng vận dụng và phát triển chủ nghĩa Mác - Lênin.')
    assert 'BASED_ON' in both and 'DEVELOPS' not in both
    assert explicit_relation_types('Hồ Chí Minh sinh năm 1890 tại Nghệ An.') == set()


def test_resolve_mentions_skips_noise_without_failing_the_chunk():
    text = 'Theo t.2 của Sđd, Hồ Chí Minh viết Di chúc.'
    data = {'entities': [{'name': 't.2', 'type': 'WORK'}, {'name': 'Sđd', 'type': 'WORK'},
                         {'name': 'Hồ Chí Minh', 'type': 'PERSON'}, {'name': 'Chủ tịch Hồ Chí Minh', 'type': 'PERSON'}]}
    # The 4th mention is not in the source, so only the first three are checked here.
    data['entities'].pop()
    assert [e['name'] for e in resolve_mentions(data, text)] == ['Hồ Chí Minh']
    assert resolve_mentions({'entities': [{'name': 't.2', 'type': 'WORK'}]}, text) == []


class ScriptedRelations(Ollama):
    def generate(self, system, prompt, schema, max_tokens=1200):
        names = schema['properties']['relationships']['items']['properties']['source']['enum']
        relation = schema['properties']['relationships']['items']['properties']['relation']['enum'][0]
        return {'relationships': [{'source': names[0], 'target': names[1], 'relation': relation}]}


def test_extract_relations_only_calls_for_licensed_sentences_with_two_known_entities():
    model = ScriptedRelations()
    text = 'Hồ Chí Minh kế thừa tư tưởng nhân trị. Hồ Chí Minh sinh năm 1890.'
    found = model.extract_relations(text, ['Hồ Chí Minh', 'tư tưởng nhân trị'])
    assert [(r['source'], r['target'], r['relation']) for r in found] == [('Hồ Chí Minh', 'tư tưởng nhân trị', 'BASED_ON')]
    assert found[0]['evidence'] == 'Hồ Chí Minh kế thừa tư tưởng nhân trị.'
    assert model.extract_relations('Hồ Chí Minh sinh năm 1890.', ['Hồ Chí Minh', 'Nghệ An']) == []


def seeded(tmp_path):
    store = ProjectStore(tmp_path, 'clean')
    doc = store.add_document('book.pdf', 'hash', '.pdf')
    store.add_chunks(doc, [
        {'text': 'Hồ Chí Minh kế thừa tư tưởng nhân trị. Người viết Di chúc.', 'page': 10},
        {'text': 'BAN CHỈ ĐẠO BIÊN SOẠN 1. Đồng chí Phạm Văn Linh, Trưởng Ban chỉ đạo', 'page': 2}])
    first, front = store.chunks()
    def entity(chunk, name, kind, quote):
        store.save_extraction(chunk['id'], {'entities': [{'name': name, 'type': kind, 'description': quote, 'evidence': quote}],
                                            'relationships': []})
    entity(first, 'Hồ Chí Minh', 'PERSON', 'Hồ Chí Minh kế thừa tư tưởng nhân trị.')
    entity(first, 'tư tưởng nhân trị', 'CONCEPT', 'Hồ Chí Minh kế thừa tư tưởng nhân trị.')
    # A row written before canonical keys existed: same person, different surface form.
    store.execute('INSERT INTO entities VALUES(?,?,?,?,?)', ('legacy-nguoi', 'Người', 'người', 'PERSON', 'Người viết Di chúc.'))
    store.execute('INSERT INTO entity_evidence VALUES(?,?,?)', ('legacy-nguoi', first['id'], 'Người viết Di chúc.'))
    entity(first, 't.2', 'WORK', 'Hồ Chí Minh kế thừa tư tưởng nhân trị.')
    entity(front, 'Phạm Văn Linh', 'PERSON', 'Đồng chí Phạm Văn Linh')
    return store, first


def test_consolidate_merges_variants_keeps_evidence_and_edges_and_is_repeatable(tmp_path):
    store, first = seeded(tmp_path)
    ids = {n['name']: n['id'] for n in store.graph()['nodes']}
    store.execute('INSERT INTO relationships VALUES(?,?,?,?)', ('r1', ids['Người'], ids['tư tưởng nhân trị'], 'DEVELOPS'))
    store.execute('INSERT INTO relationship_evidence VALUES(?,?,?)', ('r1', first['id'], 'Người viết Di chúc.'))
    store.execute('INSERT INTO relationships VALUES(?,?,?,?)', ('r2', ids['Hồ Chí Minh'], ids['Người'], 'AUTHORED'))
    store.execute('INSERT INTO relationship_evidence VALUES(?,?,?)', ('r2', first['id'], 'x'))
    report = store.consolidate_entities()
    names = {n['name'] for n in store.graph()['nodes']}
    assert names == {'Hồ Chí Minh', 'tư tưởng nhân trị'}           # t.2 and front matter gone, Người merged
    assert report['front_matter_chunks'] == 1 and any(x['name'] == 't.2' for x in report['noise'])
    edges = store.graph()['edges']
    assert [(e['relation']) for e in edges] == ['DEVELOPS']          # AUTHORED became a self-loop and was dropped
    keep = [n['id'] for n in store.graph()['nodes'] if n['name'] == 'Hồ Chí Minh'][0]
    assert edges[0]['source'] == keep
    assert len(store.rows('SELECT * FROM entity_evidence WHERE entity_id=?', (keep,))) == 1
    snapshot = (store.graph(), store.rows('SELECT * FROM entity_evidence ORDER BY entity_id'))
    store.consolidate_entities()
    assert (store.graph(), store.rows('SELECT * FROM entity_evidence ORDER BY entity_id')) == snapshot


def test_save_extraction_reuses_merged_entity_instead_of_duplicating(tmp_path):
    store, first = seeded(tmp_path)
    store.consolidate_entities()
    before = len(store.graph()['nodes'])
    store.save_extraction(first['id'], {'entities': [
        {'name': 'Chủ tịch Hồ Chí Minh', 'type': 'PERSON', 'description': 'd', 'evidence': 'Hồ Chí Minh kế thừa tư tưởng nhân trị.'}],
        'relationships': []})
    assert len(store.graph()['nodes']) == before


def test_front_matter_detector():
    assert is_front_matter('5 BAN CHỈ ĐẠO BIÊN SOẠN 1. Đồng chí Phạm Văn Linh')
    assert not is_front_matter('Hồ Chí Minh chỉ đạo biên soạn giáo trình.')


class RelinkModel:
    extracted = []
    relation_calls = []

    def health(self):
        return {'ready': True}

    def extract(self, text):
        self.extracted.append(text)
        raise AssertionError('relink must not re-extract entities of processed chunks')

    def extract_relations(self, text, names):
        self.relation_calls.append(names)
        return [{'source': 'Hồ Chí Minh', 'target': 'tư tưởng nhân trị', 'relation': 'BASED_ON',
                 'evidence': 'Hồ Chí Minh kế thừa tư tưởng nhân trị.'}]


def test_relink_adds_relationships_to_processed_chunks_without_reextracting(tmp_path):
    store, first = seeded(tmp_path)
    doc = first['document_id']
    store.execute('UPDATE chunks SET processed=1')
    model = RelinkModel()
    model.extracted, model.relation_calls = [], []
    pipeline = Pipeline(model)
    job = uid()
    store.execute('INSERT INTO jobs(id,document_id,status,stage) VALUES(?,?,?,?)', (job, doc, 'queued', 'x'))
    pipeline.cancel_flags[job] = threading.Event()
    pipeline.run(store, job, doc, {'start_page': 1, 'end_page': 10, 'ocr': False, 'communities': False,
                                   'vectors': False, 'relink': True})
    assert store.rows('SELECT status FROM jobs WHERE id=?', (job,))[0]['status'] == 'completed'
    assert model.extracted == []
    assert model.relation_calls == [['Hồ Chí Minh', 'tư tưởng nhân trị']]   # merged + de-noised names only
    edges = store.graph()['edges']
    assert [e['relation'] for e in edges] == ['BASED_ON']
    assert store.rows('SELECT quote FROM relationship_evidence')[0]['quote'].startswith('Hồ Chí Minh kế thừa')
    pipeline.worker.shutdown()


def test_save_extraction_merges_alias_at_write_time(tmp_path):
    store = ProjectStore(tmp_path, 'alias')
    doc = store.add_document('book.pdf', 'hash', '.pdf')
    store.add_chunks(doc, [{'text': 'Hồ Chí Minh viết Di chúc. Người để lại Di chúc.', 'page': 3}])
    chunk = store.chunks()[0]
    for name in ('Hồ Chí Minh', 'Người'):
        store.save_extraction(chunk['id'], {'entities': [{'name': name, 'type': 'PERSON', 'description': 'd',
                                                         'evidence': 'Hồ Chí Minh viết Di chúc.'}], 'relationships': []})
    assert [n['name'] for n in store.graph()['nodes']] == ['Hồ Chí Minh']
