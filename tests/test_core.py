import pytest

from backend.store import ProjectStore, validate_project_id
from backend.graph import expand_bfs
from backend.llm import validate_extraction, validate_answer


def test_project_paths_reject_traversal():
    for value in ['../other', '..', '/tmp', 'a/b', 'a\\b', '']:
        with pytest.raises(ValueError):
            validate_project_id(value)


def test_projects_cannot_read_other_project_chunks(tmp_path):
    a = ProjectStore(tmp_path, 'alpha')
    b = ProjectStore(tmp_path, 'beta')
    doc = a.add_document('private.pdf', 'hash', '.pdf')
    a.add_chunks(doc, [{'text': 'private source', 'page': 1}])
    chunk = a.chunks()[0]
    assert b.chunk(chunk['id']) is None
    assert not b.documents()


def test_bfs_depth_cycles_and_cross_edges():
    nodes = [{'id': x, 'name': x} for x in 'abcd']
    edges = [dict(id=str(i), source=s, target=t) for i, (s, t) in
             enumerate([('a', 'b'), ('b', 'c'), ('c', 'a'), ('c', 'd')])]
    result = expand_bfs(nodes, edges, ['a'], depth=1, max_nodes=10)
    assert {x['id'] for x in result['nodes']} == {'a', 'b', 'c'}
    assert len(result['edges']) == 3
    assert result['distances']['a'] == 0
    assert ('c', 'a') in {(x['source'], x['target']) for x in result['edges']}


def test_bfs_enforces_budget_and_reports_truncation():
    nodes = [{'id': x} for x in 'abcd']
    edges = [dict(id=x, source='a', target=x) for x in 'bcd']
    result = expand_bfs(nodes, edges, ['a'], depth=2, max_nodes=2)
    assert len(result['nodes']) == 2
    assert result['truncated']


def test_extraction_rejects_invented_evidence_and_missing_endpoints():
    data = {'entities': [{'name': 'A', 'type': 'CONCEPT', 'description': '',
                           'evidence': 'A relates to B'}],
            'relationships': [{'source': 'A', 'target': 'B', 'relation': 'RELATED_TO',
                               'evidence': 'invented'}]}
    with pytest.raises(ValueError):
        validate_extraction(data, 'A relates to B')


def test_answer_rejects_unknown_citation_ids():
    with pytest.raises(ValueError):
        validate_answer({'answer': 'Claim [9]', 'citation_ids': [9]}, {1})
    assert validate_answer({'answer': 'Claim [1]', 'citation_ids': [1]}, {1})
