"""Rebuild project-local search indexes without retrying failed graph extraction."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.store import ProjectStore
from backend.communities import build_communities
from backend.vectors import embeddings


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project')
    args = parser.parse_args()
    store = ProjectStore(Path(__file__).resolve().parents[1] / 'data' / 'projects', args.project)
    if store.rows("SELECT id FROM jobs WHERE status IN ('running','queued')"):
        raise SystemExit('Wait for or cancel the active indexing job first.')
    print('Building Leiden communities and verbatim digests...', flush=True)
    build_communities(store)
    print('Building multilingual E5 vectors...', flush=True)
    embeddings.build(store)
    print(json.dumps({'project': args.project, 'communities': len(store.rows('SELECT id FROM communities')),
                      'vector_generation': store.meta('vector_generation')}, ensure_ascii=True), flush=True)
