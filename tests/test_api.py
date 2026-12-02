from fastapi.testclient import TestClient
from backend.main import create_app


def test_project_and_conversation_isolation(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        a = client.post('/api/projects', json={'id': 'alpha', 'name': 'Alpha'})
        assert a.status_code == 200
        client.post('/api/projects', json={'id': 'beta', 'name': 'Beta'})
        conversation = client.post('/api/projects/alpha/conversations').json()
        assert client.get('/api/projects/beta/conversations/' + conversation['id']).status_code == 404
        assert client.get('/api/projects/alpha/graph').json()['nodes'] == []


def test_bad_upload_and_unknown_project(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post('/api/projects', json={'id': 'alpha', 'name': 'Alpha'})
        assert client.post('/api/projects/alpha/documents', files={'file': ('x.exe', b'bad')}).status_code == 400
        assert client.get('/api/projects/unknown/documents').status_code == 404


def test_graph_default_returns_full_graph_and_search_remains_bounded(tmp_path):
    from backend.store import ProjectStore
    with TestClient(create_app(tmp_path)) as client:
        client.post('/api/projects', json={'id': 'alpha', 'name': 'Alpha'})
        store = ProjectStore(tmp_path, 'alpha')
        doc = store.add_document('course.pdf', 'graph-hash', '.pdf')
        rows = [{'text': f'Entity{i} related Entity{i+1}.', 'page': 1} for i in range(200)]
        store.add_chunks(doc, rows)
        for chunk in store.chunks():
            name = f'Entity{chunk["ordinal"]}'
            store.save_extraction(chunk['id'], {'entities': [{'name': name, 'type': 'CONCEPT', 'description': name, 'evidence': chunk['text']}], 'relationships': []})
        full = client.get('/api/projects/alpha/graph').json()
        assert len(full['nodes']) == 200
        bounded = client.get('/api/projects/alpha/graph?q=Entity').json()
        assert len(bounded['nodes']) == 150 and bounded['truncated']
