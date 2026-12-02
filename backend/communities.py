import json
import hashlib
import igraph as ig
import leidenalg


def build_communities(store, check=lambda: None):
    """Partition explicit graph edges and retain verbatim source digests for navigation."""
    graph = store.graph()
    nodes = sorted(graph['nodes'], key=lambda n: n['id'])
    if not nodes:
        return
    index = {n['id']: i for i, n in enumerate(nodes)}
    edges = [(index[e['source']], index[e['target']]) for e in graph['edges']
             if e['source'] in index and e['target'] in index]
    g = ig.Graph(n=len(nodes), edges=edges, directed=False)
    g.simplify(multiple=True, loops=True)
    groups = leidenalg.find_partition(g, leidenalg.ModularityVertexPartition, seed=42)
    records = []
    sources = {}
    root_id = 'community-root'
    for group in groups:
        check()
        subset = sorted(nodes[i]['id'] for i in group)
        identifier = 'community-' + hashlib.sha256('|'.join(subset).encode()).hexdigest()[:24]
        chunk_ids = sorted({r['chunk_id'] for node in subset for r in store.rows(
            'SELECT chunk_id FROM entity_evidence WHERE entity_id=?', (node,))})
        chunks = [store.chunk(cid) for cid in chunk_ids]
        chunks = sorted((c for c in chunks if c), key=lambda c: (c['document_id'], c['ordinal']))
        # An extractive digest avoids hallucinated community facts on the CPU-only host.
        excerpts = []
        budget = 2600
        for c in chunks:
            excerpt = c['text'][:min(600, budget)]
            if not excerpt:
                break
            excerpts.append(f"[chunk:{c['id']};page:{c['page']}] {excerpt}")
            budget -= len(excerpt)
        names = [nodes[i]['name'] for i in group]
        report = 'Entities: ' + '; '.join(names)[:700] + '\nSource excerpts:\n' + '\n'.join(excerpts)
        records.append((identifier, root_id, 1, json.dumps(subset), report))
        sources[identifier] = chunk_ids
    root_report = f'Graph communities: {len(records)}. Entities: {len(nodes)}. Relations: {len(edges)}.'
    records.insert(0, (root_id, None, 0, json.dumps([n['id'] for n in nodes]), root_report))
    check()
    with store.db() as db:
        db.execute('DELETE FROM communities')
        db.executemany('INSERT INTO communities VALUES(?,?,?,?,?)', records)
        db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', ('community_sources', json.dumps(sources)))
        db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', ('community_report_method', json.dumps('extractive-v1')))
        db.execute('DELETE FROM meta WHERE key=?', ('communities_stale',))
        db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', ('vectors_stale', 'true'))     # reports changed
