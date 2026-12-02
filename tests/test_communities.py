import json
import pytest
from backend.store import ProjectStore
from backend.communities import build_communities
from backend.pipeline import answer_question


def populated(tmp_path):
    store = ProjectStore(tmp_path, 'community')
    doc = store.add_document('course.pdf', 'hash', '.pdf')
    text = 'Education develops culture. Solidarity requires cooperation.'
    store.add_chunks(doc, [{'text': text, 'page': 2}])
    chunk = store.chunks()[0]
    store.save_extraction(chunk['id'], {'entities': [
        {'name': n, 'type': 'CONCEPT', 'description': text, 'evidence': text}
        for n in ('Education', 'culture', 'Solidarity')],
        'relationships': [{'source': 'Education', 'target': 'culture', 'relation': 'DEVELOPS', 'evidence': text}]})
    return store


def test_partition_covers_isolated_nodes_and_retains_source_provenance(tmp_path):
    store = populated(tmp_path)
    build_communities(store)
    leaves = store.rows('SELECT * FROM communities WHERE level=1')
    members = [n for row in leaves for n in json.loads(row['nodes'])]
    assert len(members) == len(set(members)) == 3
    assert len(leaves) == 2
    for leaf in leaves:
        assert store.meta('community_sources')[leaf['id']]
        assert 'Education develops culture.' in leaf['report']
    before = store.rows('SELECT * FROM communities ORDER BY id')
    build_communities(store)
    assert store.rows('SELECT * FROM communities ORDER BY id') == before
    def cancel():
        raise InterruptedError('cancelled')
    with pytest.raises(InterruptedError):
        build_communities(store, cancel)
    assert store.rows('SELECT * FROM communities ORDER BY id') == before


def test_global_answers_from_original_sources_and_bounded_model_calls(tmp_path):
    store = populated(tmp_path)
    build_communities(store)
    class Model:
        calls = 0
        def health(self):
            return {'ready': True}
        def generate(self, system, prompt, schema, max_tokens):
            self.calls += 1
            assert 'combine premises' in system
            assert 'Education develops culture.' in prompt
            return {'answer': 'Education develops culture [1].', 'citation_ids': [1]}
    model = Model()
    answer = answer_question(store, model, 'Education', mode='global')
    assert model.calls == 1
    assert answer['citations'][0]['page'] == 2
