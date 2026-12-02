import json
import os
import shutil
import threading
from pathlib import Path
import numpy as np
from backend.store import uid

MODEL = 'intfloat/multilingual-e5-small'
os.environ.setdefault('HF_HOME', str(Path(__file__).resolve().parents[1] / 'data' / 'models' / 'huggingface'))
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY', '1')


class Embeddings:
    def __init__(self):
        self.model = None
        self.lock = threading.Lock()

    def load(self):
        if self.model is None:
            try:
                from sentence_transformers import SentenceTransformer
                self.model = SentenceTransformer(MODEL, device='cpu', local_files_only=True)
            except (ImportError, OSError) as exc:
                raise RuntimeError('Chua co embedding local. Chay scripts/setup_embeddings.py truoc.') from exc
        return self.model

    def encode(self, texts, prefix='passage: '):
        with self.lock:
            model = self.load()
            return model.encode([prefix + text for text in texts], batch_size=4,
                                normalize_embeddings=True, show_progress_bar=False)

    def build(self, store, cancelled=lambda: False):
        with self.lock:
            model = self.load()
            generation = uid()
            directory = store.path / 'vectors' / generation
            directory.mkdir()
            records = []
            for chunk in store.chunks():
                tokens = model.tokenizer.encode(chunk['text'], add_special_tokens=False)
                # Leave room for prefix and special tokens; each child maps to its parent source.
                for start in range(0, len(tokens), 420):
                    text = model.tokenizer.decode(tokens[start:start+420], skip_special_tokens=True)
                    records.append({'id': chunk['id'], 'text': text, 'kind': 'chunk'})
            records.extend({'id': node['id'], 'text': node['name'] + ': ' + node['description'], 'kind': 'entity'}
                           for node in store.graph()['nodes'])
            # A one-entity community is just that entity's digest; it adds noise, not coverage.
            records.extend({'id': row['id'], 'text': row['report'], 'kind': 'community'}
                           for row in store.rows('SELECT * FROM communities WHERE report IS NOT NULL')
                           if row['parent_id'] is None or len(json.loads(row['nodes'])) >= 2)
            for kind in ('chunk', 'entity', 'community'):
                selected = [r for r in records if r['kind'] == kind]
                if not selected:
                    continue
                if cancelled():
                    raise InterruptedError('Cancelled')
                matrix = model.encode(['passage: ' + r['text'] for r in selected], batch_size=4,
                                      normalize_embeddings=True, show_progress_bar=False)
                np.save(directory / (kind + '.npy'), matrix)
                (directory / (kind + '.json')).write_text(json.dumps([r['id'] for r in selected]), encoding='utf-8')
            (directory / 'manifest.json').write_text(json.dumps({'model': MODEL, 'generation': generation,
                'normalized': True, 'dimensions': 384, 'max_child_tokens': 420}), encoding='utf-8')
            store.meta('vector_generation', generation)
            store.clear_stale('vectors_stale')
            self.prune(store)

    @staticmethod
    def prune(store, keep=1):
        """Delete superseded vector generations (each rebuild writes a new directory). Returns how many were removed."""
        active = store.meta('vector_generation')
        root = store.path / 'vectors'
        old = sorted((d for d in root.iterdir() if d.is_dir() and d.name != active),
                     key=lambda d: d.stat().st_mtime, reverse=True)
        removed = 0
        for directory in old[max(0, keep - 1):]:
            if directory.resolve().parent == root.resolve():
                shutil.rmtree(directory, ignore_errors=True)
                removed += 1
        return removed

    def search(self, store, question, kind='chunk', top=12):
        generation = store.meta('vector_generation')
        if not generation:
            return []
        directory = store.path / 'vectors' / generation
        path = directory / (kind + '.npy')
        if not path.exists():
            return []
        vector = self.encode([question], prefix='query: ')[0]
        matrix = np.load(path, mmap_mode='r', allow_pickle=False)
        ids = json.loads((directory / (kind + '.json')).read_text(encoding='utf-8'))
        if len(ids) != len(matrix):
            raise ValueError('Vector mapping mismatch')
        scores = matrix @ vector
        order = np.argsort(scores)[::-1][:top]
        result, seen = [], set()
        for i in order:
            if ids[i] not in seen:
                result.append((ids[i], float(scores[i])))
                seen.add(ids[i])
        return result


embeddings = Embeddings()
