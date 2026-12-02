import pytest
from backend.documents import split_text, parse_document
from backend.store import ProjectStore
from backend.retrieval import retrieve, route_question


def test_question_router_selects_strategy_by_difficulty():
    assert route_question('\u0054\u01b0 \u0074\u01b0\u1edf\u006e\u0067 H\u1ed3 Ch\u00ed Minh l\u00e0 g\u00ec?')['strategy'] == 'definition'
    assert route_question('M\u1ed1i quan h\u1ec7 gi\u1eefa t\u01b0 t\u01b0\u1edfng H\u1ed3 Ch\u00ed Minh v\u00e0 ch\u1ee7 ngh\u0129a M\u00e1c - L\u00eanin l\u00e0 g\u00ec?')['strategy'] == 'vector_graph'
    assert route_question('So s\u00e1nh t\u01b0 t\u01b0\u1edfng H\u1ed3 Ch\u00ed Minh v\u1edbi ch\u1ee7 ngh\u0129a M\u00e1c - L\u00eanin.')['strategy'] == 'hybrid'
    assert route_question('Ph\u00e2n t\u00edch vai tr\u00f2 c\u1ee7a \u0111\u1ea1i \u0111o\u00e0n k\u1ebft to\u00e0n d\u00e2n t\u1ed9c.')['strategy'] == 'hybrid'


def test_retrieval_exposes_selected_strategy(tmp_path):
    store = ProjectStore(tmp_path, 'router')
    doc = store.add_document('course.pdf', 'route-hash', '.pdf')
    store.add_chunks(doc, [{'text': 'T\u01b0 t\u01b0\u1edfng H\u1ed3 Ch\u00ed Minh l\u00e0 m\u1ed9t h\u1ec7 th\u1ed1ng quan \u0111i\u1ec3m.', 'page': 8}])
    result = retrieve(store, 'T\u01b0 t\u01b0\u1edfng H\u1ed3 Ch\u00ed Minh l\u00e0 g\u00ec?')
    assert result['strategy'] == 'definition'
    assert result['routing_score'] >= 1


def test_splits_preserve_words_and_page():
    chunks = split_text('alpha beta gamma delta ' * 100, page=7, limit=100)
    assert len(chunks) > 1
    assert all(c['page'] == 7 and len(c['text']) <= 120 for c in chunks)
    assert ' '.join(c['text'] for c in chunks) == ('alpha beta gamma delta ' * 100).strip()


def test_unsupported_document_has_explicit_error(tmp_path):
    with pytest.raises(ValueError):
        parse_document(tmp_path / 'x.exe')


def test_text_retrieval_without_vector_index(tmp_path):
    store = ProjectStore(tmp_path, 'one')
    doc = store.add_document('course.pdf', 'abc', '.pdf')
    store.add_chunks(doc, [{'text': 'independence education culture', 'page': 1},
                           {'text': 'unrelated astronomy', 'page': 2}])
    result = retrieve(store, 'education', depth=2)
    assert result['chunks'][0]['page'] == 1
    assert result['vector_available'] is False
    assert not result['graph']['nodes']
