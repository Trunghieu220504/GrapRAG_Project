import pytest
from backend.store import ProjectStore
from backend.pipeline import answer_question
from backend.llm import validate_extraction, validate_answer


class FixedModel:
    def health(self):
        return {'ready': True}

    def generate(self, *args, **kwargs):
        return {'answer': 'Education is in the source [1].', 'citation_ids': [1]}


def test_answer_returns_source_and_evidence_subgraph(tmp_path):
    store = ProjectStore(tmp_path, 'course')
    doc = store.add_document('course.pdf', 'hash', '.pdf')
    store.add_chunks(doc, [{'text': 'Education develops culture.', 'page': 2}])
    chunk = store.chunks()[0]
    extraction = {'entities': [
        {'name': 'Education', 'type': 'CONCEPT', 'description': 'education', 'evidence': 'Education develops culture.'},
        {'name': 'culture', 'type': 'CONCEPT', 'description': 'culture', 'evidence': 'Education develops culture.'}],
        'relationships': [{'source': 'Education', 'target': 'culture', 'relation': 'DEVELOPS', 'evidence': 'Education develops culture.'}]}
    store.save_extraction(chunk['id'], validate_extraction(extraction, chunk['text']))
    result = answer_question(store, FixedModel(), 'Education')
    assert result['citations'][0]['page'] == 2
    assert result['citations'][0]['graph']['edges'] == []
    assert len(store.evidence_graph(chunk['id'])['edges']) == 1


def test_no_evidence_abstains_without_calling_model(tmp_path):
    result = answer_question(ProjectStore(tmp_path, 'empty'), None, 'anything')
    assert result['abstained'] and result['citations'] == []


def test_explicit_model_abstention_has_no_citations():
    result = validate_answer({'answer': 'Not enough evidence.', 'citation_ids': [], 'abstained': True}, {1})
    assert result['abstained']
