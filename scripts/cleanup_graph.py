"""Clean an existing knowledge graph without calling the LLM.

Drops noise entities (footnote marks, document numbers, headers, generic nouns, front matter),
merges name variants of the same entity, then optionally rebuilds communities and vectors.
Re-deriving relationships needs Ollama: tick "Lien ket lai quan he" in the UI or send relink=true.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.store import ProjectStore
from backend.communities import build_communities
from backend.vectors import embeddings


def components(store):
    graph = store.graph()
    parent = {n['id']: n['id'] for n in graph['nodes']}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for e in graph['edges']:
        if e['source'] in parent and e['target'] in parent:
            parent[find(e['source'])] = find(e['target'])
    sizes = {}
    for node in parent:
        sizes[find(node)] = sizes.get(find(node), 0) + 1
    return {'nodes': len(parent), 'edges': len(graph['edges']), 'components': len(sizes),
            'isolated': sum(1 for s in sizes.values() if s == 1), 'largest': max(sizes.values(), default=0)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project')
    parser.add_argument('--dry-run', action='store_true', help='report what would change, write nothing')
    parser.add_argument('--rebuild', action='store_true', help='rebuild communities and vectors afterwards')
    args = parser.parse_args()
    store = ProjectStore(ROOT / 'data' / 'projects', args.project)
    if store.rows("SELECT id FROM jobs WHERE status IN ('running','queued')"):
        raise SystemExit('Wait for or cancel the active indexing job first.')
    before = components(store)
    if args.dry_run:
        # Run the real cleanup on a throw-away copy so the "after" numbers are exact.
        import tempfile
        scratch = Path(tempfile.mkdtemp(prefix='cleanup-dry-'))
        (scratch / 'dry').mkdir()
        with store.db() as db:
            db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        shutil.copy2(store.path / 'project.sqlite', scratch / 'dry' / 'project.sqlite')
        store = ProjectStore(scratch, 'dry')
    if not args.dry_run:
        backup = store.path / 'project.before-cleanup.sqlite'
        if not backup.exists():
            with store.db() as db:
                db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            shutil.copy2(store.path / 'project.sqlite', backup)
            print('Backup written to', backup, flush=True)
    report = store.consolidate_entities()
    after = components(store)
    print(json.dumps({'dry_run': args.dry_run, 'before': before, 'after': after,
                      'noise_removed': len(report['noise']), 'merged': len(report['merged']),
                      'renamed': report['renamed'], 'front_matter_chunks': report['front_matter_chunks'],
                      'relationships_dropped': report['relationships_dropped']}, ensure_ascii=False, indent=2))
    connected = [x for x in report['noise'] if x['degree']]
    print('Removed entities that HAD relationships (review):', json.dumps(connected, ensure_ascii=False))
    print('Merges:', json.dumps(report['merged'][:40], ensure_ascii=False))
    if args.rebuild and not args.dry_run:
        print('Building communities...', flush=True)
        build_communities(store)
        print('Building vectors...', flush=True)
        embeddings.build(store)
        print('vector_generation:', store.meta('vector_generation'), flush=True)
