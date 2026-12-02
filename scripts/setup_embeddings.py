"""Explicit network setup; never download a model during a query."""
import os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault('HF_HOME', str(ROOT / 'data' / 'models' / 'huggingface'))
if __name__ == '__main__':
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        raise SystemExit('Install the embedding extra: pip install -e .[embedding]')
    print('Downloading intfloat/multilingual-e5-small; internet required.')
    model = SentenceTransformer('intfloat/multilingual-e5-small', device='cpu')
    print('Ready; dimension:', model.get_sentence_embedding_dimension())
