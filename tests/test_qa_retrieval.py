from backend.store import ProjectStore
from backend.retrieval import retrieve
from backend.pipeline import answer_question


def test_definition_question_prioritizes_definition_and_uses_small_answer_schema(tmp_path):
    store = ProjectStore(tmp_path, 'qa')
    doc = store.add_document('course.pdf', 'hash', '.pdf')
    subject = 'T\u01b0 t\u01b0\u1edfng H\u1ed3 Ch\u00ed Minh'
    definition = 'Kh\u00e1i ni\u1ec7m: ' + subject + ' l\u00e0 m\u1ed9t h\u1ec7 th\u1ed1ng quan \u0111i\u1ec3m.'
    store.add_chunks(doc, [{'text': subject + ' trong h\u1ecdc t\u1eadp.', 'page': 27}, {'text': definition, 'page': 8}])
    store.save_extraction(store.chunks()[1]['id'], {'entities': [{'name': subject, 'type': 'CONCEPT', 'description': definition, 'evidence': definition}], 'relationships': []})
    question = subject + ' l\u00e0 g\u00ec?'
    assert retrieve(store, question)['chunks'][0]['page'] == 8

    class Model:
        def health(self):
            return {'ready': True}

        def generate(self, system, prompt, schema, max_tokens):
            assert 'supports' not in schema['properties']
            assert 'Graph IDs' not in prompt
            return {'answer': definition + ' [1]', 'citation_ids': [1], 'abstained': False}

    result = answer_question(store, Model(), question)
    assert result['citations'][0]['page'] == 8
    assert result['citations'][0]['graph']['edges'] == []


def test_factual_name_and_birth_facets_rank_biography_source(tmp_path):
    store = ProjectStore(tmp_path, 'biography')
    doc = store.add_document('course.pdf', 'bio-hash', '.pdf')
    store.add_chunks(doc, [
        {'text': 'H\u1ed3 Ch\u00ed Minh c\u00f3 nhi\u1ec1u \u0111\u00f3ng g\u00f3p cho c\u00e1ch m\u1ea1ng.', 'page': 10},
        {'text': 'H\u1ed3 Ch\u00ed Minh (l\u00fac nh\u1ecf t\u00ean l\u00e0 Nguy\u1ec5n Sinh Cung, sau \u0111\u1ed5i th\u00e0nh Nguy\u1ec5n T\u1ea5t Th\u00e0nh), sinh ng\u00e0y 19/5/1890.', 'page': 47},
    ])
    result = retrieve(store, 'H\u1ed3 Ch\u00ed Minh t\u00ean th\u1eadt l\u00e0 g\u00ec v\u00e0 sinh ng\u00e0y bao nhi\u00eau?')
    assert result['strategy'] == 'factual'
    assert result['chunks'][0]['page'] == 47
