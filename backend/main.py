import asyncio
import hashlib
import json
import os
import re
import shutil
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from backend.graph import expand_bfs
from backend.llm import Ollama
from backend.pipeline import Pipeline, answer_question
from backend.store import ProjectStore, uid, validate_project_id
from backend.documents import ocr_status, render_page_image
from backend.evaluation import list_runs, load_run, run_evaluation

ROOT = Path(__file__).resolve().parents[1]


class ProjectInput(BaseModel):
    id: str
    name: str = Field(min_length=1, max_length=100)


class IndexInput(BaseModel):
    start_page: int = Field(default=1, ge=1)
    end_page: int | None = Field(default=5, ge=1)
    ocr: bool = False
    vectors: bool = True
    communities: bool = True
    indexes_only: bool = False
    relink: bool = False
    consolidate: bool = True    # drop noise entities and merge variants after extraction
    cooccur: bool = True        # add deterministic same-sentence RELATES_TO links


class Maintenance(BaseModel):
    consolidate: bool = True
    cooccur: bool = True
    rebuild: bool = True        # rebuild communities and vectors afterwards


class EvaluationInput(BaseModel):
    answers: bool = False
    label: str = Field(default='', max_length=80)


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=1500)
    mode: Literal['local', 'global'] = 'local'
    depth: int = Field(default=2, ge=1, le=3)


def create_app(data_root=None):
    root = Path(data_root or os.environ.get('GRAPHRAG_DATA', ROOT / 'data' / 'projects')).resolve()
    root.mkdir(parents=True, exist_ok=True)
    llm = Ollama()
    pipeline = Pipeline(llm)

    @asynccontextmanager
    async def lifespan(app):
        for directory in root.iterdir():
            if directory.is_dir() and (directory / 'project.sqlite').exists():
                try:
                    store = ProjectStore(root, directory.name)
                    store.execute("UPDATE jobs SET status='interrupted',error='Ung dung da khoi dong lai; bam Tiep tuc.' WHERE status IN ('running','queued')")
                except ValueError:
                    pass
        yield
        for event in pipeline.cancel_flags.values():
            event.set()
        pipeline.worker.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title='Course GraphRAG', lifespan=lifespan)
    app.state.llm = llm

    @app.middleware('http')
    async def local_origin(request: Request, call_next):
        # Block cross-origin mutations to the loopback service, including DNS rebinding hosts.
        host = request.url.hostname
        if host not in ('127.0.0.1', 'localhost', 'testserver'):
            from fastapi.responses import JSONResponse
            return JSONResponse({'detail': 'Local access only'}, status_code=403)
        origin = request.headers.get('origin')
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and origin:
            from urllib.parse import urlparse
            if urlparse(origin).netloc != request.url.netloc:
                from fastapi.responses import JSONResponse
                return JSONResponse({'detail': 'Cross-origin request rejected'}, status_code=403)
        return await call_next(request)

    def project(identifier):
        try:
            validate_project_id(identifier)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        if not (root / identifier / 'project.sqlite').exists():
            raise HTTPException(404, 'Khong tim thay du an')
        return ProjectStore(root, identifier)

    def busy(store):
        return bool(store.rows("SELECT id FROM jobs WHERE status IN ('queued','running')"))

    evaluating = {}     # project id -> progress of the evaluation currently running in a thread

    def conversation(store, identifier):
        rows = store.rows('SELECT * FROM conversations WHERE id=?', (identifier,))
        if not rows:
            raise HTTPException(404, 'Khong tim thay hoi thoai')
        return rows[0]

    @app.get('/api/health')
    def health():
        import importlib.util
        return {'ollama': llm.health(), 'embedding_package': importlib.util.find_spec('sentence_transformers') is not None,
                'data_root': str(root), 'model': llm.model, 'ocr': ocr_status()}

    @app.get('/api/projects')
    def projects():
        result = []
        for directory in root.iterdir():
            if directory.is_dir() and (directory / 'project.sqlite').exists():
                try:
                    store = ProjectStore(root, directory.name)
                    result.append({'id': directory.name, 'name': store.meta('name') or directory.name})
                except ValueError:
                    continue
        return result

    @app.post('/api/projects')
    def add_project(body: ProjectInput):
        try:
            validate_project_id(body.id)
            if (root / body.id).exists():
                raise HTTPException(409, 'Ma du an da ton tai')
            store = ProjectStore(root, body.id)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        store.meta('name', body.name)
        return body.model_dump()

    @app.get('/api/projects/{pid}/documents')
    def documents(pid: str):
        store = project(pid)
        result = store.documents()
        for item in result:
            item['scope'] = store.meta('scope_' + item['id'])
            item['warnings'] = store.meta('parse_warnings_' + item['id']) or []
            item['parsed_pages'] = len(store.meta('parsed_pages_' + item['id']) or [])
            item['parse_complete'] = bool(store.meta('parse_complete_' + item['id']))
            item['extraction_errors'] = store.extraction_errors(item['id'])
        return result

    @app.post('/api/projects/{pid}/documents')
    async def upload(pid: str, file: UploadFile = File(...)):
        store = project(pid)
        name = (file.filename or 'document').replace('\\', '/').split('/')[-1]
        ext = Path(name).suffix.lower()
        if ext not in ('.pdf', '.docx', '.doc'):
            raise HTTPException(400, 'Chi ho tro PDF, DOCX, DOC')
        temporary = store.path / 'documents' / (uid() + '.upload')
        digest, size = hashlib.sha256(), 0
        try:
            with temporary.open('wb') as out:
                while content := await file.read(1024 * 1024):
                    size += len(content)
                    if size > 100 * 1024 * 1024:
                        raise HTTPException(413, 'Tai lieu vuot 100 MB')
                    digest.update(content)
                    out.write(content)
            if not size:
                raise HTTPException(400, 'Tep rong')
            identifier = store.add_document(name[:240], digest.hexdigest(), ext)
            target = store.path / 'documents' / (identifier + ext)
            if not target.exists():
                temporary.replace(target)
            return {'id': identifier, 'name': name}
        finally:
            temporary.unlink(missing_ok=True)
            await file.close()

    @app.get('/api/projects/{pid}/readiness')
    def readiness(pid: str):
        store = project(pid)
        return {'chunks': store.rows('SELECT COUNT(*) n FROM chunks')[0]['n'],
                'extracted': store.rows('SELECT COUNT(*) n FROM chunks WHERE processed=1')[0]['n'],
                'pending_extraction': store.rows('SELECT COUNT(*) n FROM chunks WHERE processed=0')[0]['n'],
                'entities': store.rows('SELECT COUNT(*) n FROM entities')[0]['n'],
                'relationships': store.rows('SELECT COUNT(*) n FROM relationships')[0]['n'],
                'vector_ready': bool(store.meta('vector_generation')),
                'communities': store.rows('SELECT COUNT(*) n FROM communities WHERE parent_id IS NOT NULL')[0]['n'],
                'community_report_method': store.meta('community_report_method'),
                'stale': store.stale(), 'busy': busy(store)}

    @app.delete('/api/projects/{pid}')
    def delete_project(pid: str):
        store = project(pid)
        if busy(store) or evaluating.get(pid, {}).get('status') == 'running':
            raise HTTPException(409, 'Du an dang xu ly mot tac vu.')
        target = store.path.resolve()
        if target.parent != root:
            raise HTTPException(400, 'Invalid project path')
        shutil.rmtree(target)
        return {'deleted': pid}

    @app.delete('/api/projects/{pid}/documents/{did}')
    def delete_document(pid: str, did: str):
        return remove_document(pid, did, keep_file=False)

    @app.post('/api/projects/{pid}/documents/{did}/reset')
    def reset_document(pid: str, did: str):
        return remove_document(pid, did, keep_file=True)

    def remove_document(pid, did, keep_file):
        store = project(pid)
        if busy(store):
            raise HTTPException(409, 'Du an dang xu ly mot tac vu. Hay huy hoac doi.')
        try:
            result = store.purge_document(did, keep_file=keep_file)
        except ValueError as exc:
            raise HTTPException(404, str(exc))
        return {**result, 'stale': store.stale()}

    @app.post('/api/projects/{pid}/maintenance')
    def maintenance(pid: str, body: Maintenance):
        """Clean, enrich and re-derive the graph indexes from the chunks already stored (no Ollama needed)."""
        store = project(pid)
        owner = next((d for d in store.documents() if d['chunks']), None)
        if not owner:
            raise HTTPException(409, 'Chua co doan van ban nao de bao tri.')
        options = {'start_page': 1, 'indexes_only': True, 'consolidate': body.consolidate, 'cooccur': body.cooccur,
                   'communities': body.rebuild, 'vectors': body.rebuild}
        try:
            return {'id': pipeline.submit(store, owner['id'], options)}
        except ValueError as exc:
            raise HTTPException(409, str(exc))

    @app.get('/api/projects/{pid}/evaluations')
    def evaluations(pid: str):
        return {'runs': list_runs(project(pid)), 'running': evaluating.get(pid)}

    @app.get('/api/projects/{pid}/evaluations/{run}')
    def evaluation(pid: str, run: str):
        try:
            return load_run(project(pid), run)
        except (ValueError, FileNotFoundError):
            raise HTTPException(404, 'Khong tim thay luot danh gia')

    @app.post('/api/projects/{pid}/evaluations')
    def start_evaluation(pid: str, body: EvaluationInput):
        store = project(pid)
        if pid in evaluating and evaluating[pid]['status'] == 'running':
            raise HTTPException(409, 'Dang co mot luot danh gia.')
        if body.answers and not llm.health()['ready']:
            raise HTTPException(503, 'Danh gia cau tra loi can Ollama va model dang chay.')
        state = evaluating[pid] = {'status': 'running', 'stage': 'graph', 'done': 0, 'total': 1, 'error': None}

        def progress(stage, done, total):
            state.update(stage=stage, done=done, total=total)

        def work():
            try:
                report = run_evaluation(store, llm, None, body.answers, True, body.label.strip(), progress=progress)
                state.update(status='completed', run=report['id'])
            except Exception as exc:     # surfaced to the UI instead of dying silently in the thread
                state.update(status='failed', error=str(exc)[:500])
        threading.Thread(target=work, daemon=True, name='evaluation').start()
        return state

    @app.delete('/api/projects/{pid}/conversations/{cid}')
    def delete_conversation(pid: str, cid: str):
        store = project(pid)
        conversation(store, cid)
        store.delete_conversation(cid)
        return {'deleted': cid}

    @app.get('/api/projects/{pid}/documents/{did}/source')
    def source(pid: str, did: str):
        store = project(pid)
        rows = store.rows('SELECT * FROM documents WHERE id=?', (did,))
        if not rows:
            raise HTTPException(404, 'Khong tim thay tai lieu')
        row = rows[0]
        return FileResponse(store.path / 'documents' / (did + row['ext']), filename=row['name'],
                            media_type='application/pdf' if row['ext'] == '.pdf' else None,
                            content_disposition_type='inline')

    @app.get('/api/projects/{pid}/documents/{did}/pages/{page}/image')
    def page_image(pid: str, did: str, page: int):
        store = project(pid)
        rows = store.rows('SELECT * FROM documents WHERE id=?', (did,))
        if not rows:
            raise HTTPException(404, 'Khong tim thay tai lieu')
        if rows[0]['ext'] != '.pdf':
            raise HTTPException(400, 'Chi tai lieu PDF moi co anh trang')
        try:
            image = render_page_image(store.path / 'documents' / (did + '.pdf'), page,
                                      store.path / 'page_cache' / f'{did}-{page}.jpg')
        except ValueError as exc:
            raise HTTPException(404, str(exc))
        return FileResponse(image, media_type='image/jpeg', headers={'Cache-Control': 'private, max-age=86400'})

    @app.post('/api/projects/{pid}/documents/{did}/index')
    def index(pid: str, did: str, body: IndexInput):
        store = project(pid)
        if not store.rows('SELECT id FROM documents WHERE id=?', (did,)):
            raise HTTPException(404, 'Khong tim thay tai lieu')
        if body.end_page and body.end_page < body.start_page:
            raise HTTPException(400, 'Khoang trang khong hop le')
        previous = store.meta('scope_' + did)
        if previous and (previous['start_page'], previous.get('end_page')) != (body.start_page, body.end_page):
            raise HTTPException(409, 'Tai lieu da nhap voi khoang trang khac. Tao du an moi de nhap pham vi khac va giu nguyen trich dan cu.')
        try:
            identifier = pipeline.submit(store, did, body.model_dump())
            return {'id': identifier}
        except ValueError as exc:
            raise HTTPException(409, str(exc))

    @app.get('/api/projects/{pid}/jobs')
    def jobs(pid: str):
        return project(pid).rows('SELECT * FROM jobs ORDER BY rowid DESC LIMIT 30')

    @app.post('/api/projects/{pid}/jobs/{jid}/cancel')
    def cancel(pid: str, jid: str):
        store = project(pid)
        if not store.rows('SELECT id FROM jobs WHERE id=?', (jid,)):
            raise HTTPException(404, 'Khong tim thay tac vu')
        pipeline.cancel(jid)
        return {'ok': True}

    @app.get('/api/projects/{pid}/events')
    async def events(pid: str, request: Request):
        store = project(pid)
        async def stream():
            while not await request.is_disconnected():
                data = store.rows('SELECT * FROM jobs ORDER BY rowid DESC LIMIT 30')
                yield 'data: ' + json.dumps(data, ensure_ascii=False) + '\n\n'
                await asyncio.sleep(2)
        return StreamingResponse(stream(), media_type='text/event-stream')

    @app.get('/api/projects/{pid}/graph')
    def graph(pid: str, q: str = '', seed: str = '', depth: int = 1):
        data = project(pid).graph()
        if seed:
            result = expand_bfs(data['nodes'], data['edges'], [seed], depth=max(1, min(depth, 3)), max_nodes=150, max_edges=250)
        else:
            selected = [n for n in data['nodes'] if q.casefold() in n['name'].casefold()]
            truncated = False
            if q:
                truncated = len(selected) > 150
                selected = selected[:150]
            else:
                truncated = False
            ids = {n['id'] for n in selected}
            edges = [e for e in data['edges'] if e['source'] in ids and e['target'] in ids]
            result = {'nodes': selected, 'edges': edges, 'truncated': truncated}
        return {**result, 'total_nodes': len(data['nodes']), 'total_edges': len(data['edges'])}

    @app.get('/api/projects/{pid}/evidence/{kind}/{identifier}')
    def evidence(pid: str, kind: Literal['entity', 'relationship'], identifier: str):
        store = project(pid)
        table, column = ('entity_evidence', 'entity_id') if kind == 'entity' else ('relationship_evidence', 'relationship_id')
        records = store.rows(f'SELECT * FROM {table} WHERE {column}=?', (identifier,))
        return [{'quote': row['quote'], 'chunk': store.chunk(row['chunk_id'])} for row in records]

    @app.get('/api/projects/{pid}/conversations')
    def conversations(pid: str):
        return project(pid).rows('SELECT * FROM conversations ORDER BY rowid DESC')

    @app.post('/api/projects/{pid}/conversations')
    def new_conversation(pid: str):
        store, identifier = project(pid), uid()
        store.execute('INSERT INTO conversations(id,title) VALUES(?,?)', (identifier, 'Hoi thoai moi'))
        return {'id': identifier}

    @app.get('/api/projects/{pid}/conversations/{cid}')
    def messages(pid: str, cid: str):
        store = project(pid)
        conversation(store, cid)
        result = store.rows('SELECT * FROM messages WHERE conversation_id=? ORDER BY rowid', (cid,))
        for row in result:
            row['payload'] = json.loads(row['payload']) if row['payload'] else None
        return result

    chat_lock = __import__('threading').Lock()

    @app.post('/api/projects/{pid}/conversations/{cid}/ask')
    async def ask(pid: str, cid: str, body: Question):
        store = project(pid)
        conversation(store, cid)
        if not chat_lock.acquire(blocking=False):
            raise HTTPException(409, 'Dang tra loi mot cau hoi khac. Hay doi.')
        try:
            history = store.rows('SELECT role,content FROM messages WHERE conversation_id=? ORDER BY rowid DESC LIMIT 4', (cid,))[::-1]
            result = await run_in_threadpool(answer_question, store, llm, body.question, body.mode, body.depth, history)
            with store.db() as db:
                db.execute('INSERT INTO messages(id,conversation_id,role,content,payload) VALUES(?,?,?,?,?)',
                           (uid(), cid, 'user', body.question, None))
                db.execute('INSERT INTO messages(id,conversation_id,role,content,payload) VALUES(?,?,?,?,?)',
                           (uid(), cid, 'assistant', result['answer'], json.dumps(result, ensure_ascii=False)))
                if not history:
                    db.execute('UPDATE conversations SET title=? WHERE id=?', (body.question[:65], cid))
            return result
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(503 if isinstance(exc, RuntimeError) else 422, str(exc))
        finally:
            chat_lock.release()

    dist = ROOT / 'frontend' / 'dist'
    if dist.exists():
        app.mount('/', StaticFiles(directory=dist, html=True), name='frontend')
    return app


app = create_app()
