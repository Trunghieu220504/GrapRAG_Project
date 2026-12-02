import re
import pymupdf
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.pipeline import answer_question
from backend.retrieval import merge_rounds, needs_decomposition
from backend.store import ProjectStore


def make_store(tmp_path):
    store = ProjectStore(tmp_path, 'multi')
    doc = store.add_document('course.pdf', 'multi-hash', '.pdf')
    store.add_chunks(doc, [
        {'text': 'Alpha topic explains the first cause of the movement.', 'page': 3},
        {'text': 'Beta topic describes the later consequence of the movement.', 'page': 41},
        {'text': 'Unrelated filler paragraph about gardening.', 'page': 9},
    ])
    return store


class MultiStepModel:
    """Fake Ollama: decomposes the question, answers only part 1 first, then both parts after the retry."""
    def __init__(self):
        self.calls, self.prompts, self.systems = 0, [], []

    def health(self):
        return {'ready': True}

    def decompose(self, question):
        return ['Alpha topic first cause', 'Beta topic later consequence']

    def generate(self, system, prompt, schema, max_tokens):
        self.calls += 1
        self.prompts.append(prompt)
        self.systems.append((system, max_tokens))
        alpha = int(re.search(r'\[(\d+)\] Alpha', prompt).group(1))
        beta = int(re.search(r'\[(\d+)\] Beta', prompt).group(1))
        if self.calls == 1:
            return {'answer': f'Alpha only [{alpha}].', 'citation_ids': [alpha], 'abstained': False}
        return {'answer': f'Alpha [{alpha}]. Tong hop: leads to Beta [{beta}].', 'citation_ids': [alpha, beta], 'abstained': False}


def test_multistep_question_retrieves_each_part_and_retries_for_missing_part(tmp_path):
    store, model = make_store(tmp_path), MultiStepModel()
    result = answer_question(store, model, 'Tai sao Alpha topic dan den Beta topic va he qua cua phong trao la gi?')
    pages = sorted(c['page'] for c in result['citations'])
    assert pages == [3, 41]
    assert result['sub_questions'] == ['Alpha topic first cause', 'Beta topic later consequence']
    assert model.calls == 2
    assert 'Parts to answer' in model.prompts[0] and 'Cover every part' in model.prompts[1]
    assert 'Tong hop' in model.systems[0][0] and model.systems[0][1] >= 1500


def test_simple_question_keeps_single_retrieval_and_no_decomposition(tmp_path):
    store = make_store(tmp_path)

    class Simple:
        def health(self):
            return {'ready': True}

        def decompose(self, question):
            raise AssertionError('simple questions must not be decomposed')

        def generate(self, system, prompt, schema, max_tokens):
            assert 'Parts to answer' not in prompt and max_tokens == 1000
            return {'answer': 'Alpha [1].', 'citation_ids': [1], 'abstained': False}

    assert not needs_decomposition('Alpha topic')
    assert answer_question(store, Simple(), 'Alpha topic')['sub_questions'] == []


def test_merge_rounds_interleaves_so_every_part_keeps_its_best_chunk():
    a = [{'id': 'a1'}, {'id': 'a2'}, {'id': 'a3'}]
    b = [{'id': 'b1'}, {'id': 'a1'}]
    assert [c['id'] for c in merge_rounds([a, b], cap=4)] == ['a1', 'b1', 'a2', 'a3']


def test_page_image_endpoint_renders_cited_page_and_rejects_bad_pages(tmp_path):
    pdf = tmp_path / 'sample.pdf'
    document = pymupdf.open()
    for number in range(2):
        document.new_page().insert_text((72, 72), f'Page {number + 1}')
    document.save(pdf)
    with TestClient(create_app(tmp_path / 'data')) as client:
        client.post('/api/projects', json={'id': 'alpha', 'name': 'Alpha'})
        upload = client.post('/api/projects/alpha/documents', files={'file': ('sample.pdf', pdf.read_bytes())}).json()
        base = f"/api/projects/alpha/documents/{upload['id']}/pages"
        ok = client.get(base + '/2/image')
        assert ok.status_code == 200 and ok.headers['content-type'] == 'image/jpeg' and ok.content[:2] == b'\xff\xd8'
        assert client.get(base + '/3/image').status_code == 404
        assert client.get(base + '/0/image').status_code == 404
        assert client.get('/api/projects/beta/documents/x/pages/1/image').status_code == 404
