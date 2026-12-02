"""Reproducible quality metrics for a project: knowledge graph, retrieval and (optionally) answers.

Graph and retrieval metrics are deterministic and need no LLM. Answer metrics call the model once per question.
Every run is written to <project>/evaluations/<id>.json so runs can be compared over time.
"""
import json
import math
import re
import statistics
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import igraph as ig
import leidenalg

from backend.entities import canonical_key, is_noise
from backend.retrieval import retrieve

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / 'evaluation' / 'dataset.json'
INFERRED = 'RELATES_TO'
SOURCES = ('lexical', 'vector', 'graph')
CITATION = re.compile(r'\[(\d+)\]')


def norm(text):
    return unicodedata.normalize('NFC', ' '.join(str(text).split())).casefold()


def load_dataset(path=None):
    data = json.loads(Path(path or DATASET).read_text(encoding='utf-8'))
    if not data.get('questions'):
        raise ValueError('Dataset has no questions')
    return data


def ratio(a, b):
    return round(a / b, 4) if b else None


def percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1)]


# ---------------------------------------------------------------- graph

def components(node_ids, edges):
    parent = {n: n for n in node_ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for e in edges:
        if e['source'] in parent and e['target'] in parent:
            parent[find(e['source'])] = find(e['target'])
    sizes = {}
    for n in parent:
        sizes[find(n)] = sizes.get(find(n), 0) + 1
    return sorted(sizes.values(), reverse=True)


def size_histogram(sizes):
    bins = [('1', 1, 1), ('2', 2, 2), ('3-5', 3, 5), ('6-20', 6, 20), ('21-100', 21, 100), ('>100', 101, 10 ** 9)]
    return [{'label': label, 'count': sum(1 for s in sizes if lo <= s <= hi)} for label, lo, hi in bins]


def graph_metrics(store):
    graph = store.graph()
    nodes, edges = graph['nodes'], graph['edges']
    n = len(nodes)
    typed = [e for e in edges if e['relation'] != INFERRED]
    inferred = [e for e in edges if e['relation'] == INFERRED]
    ids = [x['id'] for x in nodes]
    sizes = components(ids, edges)
    typed_sizes = components(ids, typed)
    degree = {}
    for e in edges:
        for end in (e['source'], e['target']):
            degree[end] = degree.get(end, 0) + 1
    chunk_text = {c['id']: norm(c['text']) for c in store.chunks()}
    quotes = [(r['quote'], r['chunk_id']) for r in store.rows('SELECT quote,chunk_id FROM entity_evidence')]
    quotes += [(r['quote'], r['chunk_id']) for r in store.rows('SELECT quote,chunk_id FROM relationship_evidence')]
    verbatim = sum(1 for q, c in quotes if c in chunk_text and norm(q) in chunk_text[c])
    with_evidence = {r['entity_id'] for r in store.rows('SELECT DISTINCT entity_id FROM entity_evidence')}
    edge_evidence = {r['relationship_id'] for r in store.rows('SELECT DISTINCT relationship_id FROM relationship_evidence')}
    keys = {}
    for x in nodes:
        keys.setdefault(canonical_key(x['name'], x['type']), []).append(x['id'])
    chunks_with_entities = {r['chunk_id'] for r in store.rows('SELECT DISTINCT chunk_id FROM entity_evidence')}
    processed = store.rows('SELECT COUNT(*) n FROM chunks WHERE processed=1')[0]['n']
    leaf = [dict(c, size=len(json.loads(c['nodes']))) for c in store.rows(
        'SELECT * FROM communities c WHERE parent_id IS NOT NULL')]
    modularity = None
    if edges:
        index = {x: i for i, x in enumerate(sorted(ids))}
        g = ig.Graph(n=n, edges=[(index[e['source']], index[e['target']]) for e in edges
                                 if e['source'] in index and e['target'] in index], directed=False)
        g.simplify(multiple=True, loops=True)
        if g.ecount():
            modularity = round(leidenalg.find_partition(g, leidenalg.ModularityVertexPartition, seed=42).modularity, 4)
    by_type, by_relation = {}, {}
    for x in nodes:
        by_type[x['type']] = by_type.get(x['type'], 0) + 1
    for e in edges:
        by_relation[e['relation']] = by_relation.get(e['relation'], 0) + 1
    return {
        'nodes': n, 'edges': len(edges), 'typed_edges': len(typed), 'inferred_edges': len(inferred),
        'components': len(sizes), 'isolated': sum(1 for s in sizes if s == 1),
        'non_isolated_ratio': ratio(n - sum(1 for s in sizes if s == 1), n),
        'largest_component_ratio': ratio(sizes[0], n) if sizes else None,
        'typed_largest_component_ratio': ratio(typed_sizes[0], n) if typed_sizes else None,
        'typed_non_isolated_ratio': ratio(n - sum(1 for s in typed_sizes if s == 1), n),
        'avg_degree': round(2 * len(edges) / n, 3) if n else None,
        'size_histogram': size_histogram(sizes),
        'entity_evidence_ratio': ratio(len(with_evidence & set(ids)), n),
        'edge_evidence_ratio': ratio(len(edge_evidence & {e['id'] for e in edges}), len(edges)),
        'quote_verbatim_ratio': ratio(verbatim, len(quotes)),
        'noise_ratio': ratio(sum(1 for x in nodes if is_noise(x['name'], x['type'])), n),
        'duplicate_ratio': ratio(sum(len(v) - 1 for v in keys.values()), n),
        'chunks': len(chunk_text), 'chunks_processed_ratio': ratio(processed, len(chunk_text)),
        'chunks_with_entities_ratio': ratio(len(chunks_with_entities), len(chunk_text)),
        'communities': len(leaf), 'community_singleton_ratio': ratio(sum(1 for c in leaf if c['size'] < 2), len(leaf)),
        'largest_community': max((c['size'] for c in leaf), default=0), 'modularity': modularity,
        'entity_types': [{'label': k, 'count': v} for k, v in sorted(by_type.items(), key=lambda kv: -kv[1])],
        'relation_types': [{'label': k, 'count': v} for k, v in sorted(by_relation.items(), key=lambda kv: -kv[1])],
    }


# ---------------------------------------------------------------- gold-labelled graph checks

def matching_ids(name, nodes):
    wanted = {norm(name), canonical_key(name, 'PERSON'), canonical_key(name, 'CONCEPT')}
    return [x['id'] for x in nodes if norm(x['name']) in wanted
            or canonical_key(x['name'], x['type']) in wanted]


def within(adjacency, sources, targets, depth):
    seen, frontier = set(sources), set(sources)
    for _ in range(depth + 1):
        if frontier & set(targets):
            return True
        frontier = {m for x in frontier for m in adjacency.get(x, ())} - seen
        seen |= frontier
    return False


def gold_graph_metrics(store, questions, depth=2):
    graph = store.graph()
    nodes = graph['nodes']

    def adjacency(edges):
        result = {}
        for e in edges:
            result.setdefault(e['source'], set()).add(e['target'])
            result.setdefault(e['target'], set()).add(e['source'])
        return result
    full = adjacency(graph['edges'])
    typed = adjacency([e for e in graph['edges'] if e['relation'] != INFERRED])
    names = sorted({name for q in questions for name in q.get('entities', [])})
    links = {tuple(link) for q in questions for link in q.get('links', [])}
    present = {name: matching_ids(name, nodes) for name in names}
    hits = typed_hits = 0
    detail = []
    for a, b in sorted(links):
        ia, ib = matching_ids(a, nodes), matching_ids(b, nodes)
        ok = bool(ia and ib) and within(full, ia, ib, depth)
        ok_typed = bool(ia and ib) and within(typed, ia, ib, depth)
        hits += ok
        typed_hits += ok_typed
        detail.append({'a': a, 'b': b, 'found': bool(ia and ib), 'connected': ok, 'connected_typed': ok_typed})
    return {'entity_recall': ratio(sum(1 for v in present.values() if v), len(names)),
            'entities_total': len(names), 'missing_entities': [n for n, v in present.items() if not v],
            'link_recall': ratio(hits, len(links)), 'typed_link_recall': ratio(typed_hits, len(links)),
            'links_total': len(links), 'links': detail}


# ---------------------------------------------------------------- retrieval

def relevant_chunks(chunk_text, item):
    phrases = [norm(p) for p in item.get('evidence', [])]
    return {cid for cid, text in chunk_text.items() if any(p in text for p in phrases)}


def retrieval_metrics(store, questions, depth=2, limit=6, ablation=True, progress=None):
    chunk_text = {c['id']: norm(c['text']) for c in store.chunks()}
    pages = {c['id']: c['page'] for c in store.chunks()}
    scored, skipped = [], []
    for item in questions:
        if item.get('answerable', True) is False:
            continue
        relevant = relevant_chunks(chunk_text, item)
        (scored if relevant else skipped).append((item, relevant))
    configs = [('fused', None)] + ([(s, {s}) for s in SOURCES] if ablation else [])
    results = {name: [] for name, _ in configs}
    detail, total, done = [], len(scored) * len(configs), 0
    for item, relevant in scored:
        row = {'id': item['id'], 'question': item['question'], 'type': item.get('type', 'concept'), 'ranks': {}}
        for name, subset in configs:
            started = time.perf_counter()
            result = retrieve(store, item['question'], depth, limit, sources=subset)
            elapsed = (time.perf_counter() - started) * 1000
            ids = [c['id'] for c in result['chunks']]
            rank = next((i + 1 for i, cid in enumerate(ids) if cid in relevant), None)
            results[name].append({'rank': rank, 'ms': elapsed, 'type': row['type'], 'strategy': result['strategy']})
            row['ranks'][name] = rank
            if name == 'fused':
                row['strategy'] = result['strategy']
                row['retrieved_pages'] = [pages.get(i) for i in ids]
                row['gold_pages'] = item.get('pages', [])
            done += 1
            if progress:
                progress(done, total)
        detail.append(row)

    def summarize(rows):
        n = len(rows)
        out = {'questions': n, 'mrr': round(sum(1 / r['rank'] for r in rows if r['rank']) / n, 4) if n else None}
        for k in (1, 3, 6):
            out[f'hit{k}'] = ratio(sum(1 for r in rows if r['rank'] and r['rank'] <= k), n)
        return out
    by_source = {name: summarize(rows) for name, rows in results.items()}
    fused = results['fused']
    return {
        'covered_questions': len(scored), 'skipped_questions': [i['id'] for i, _ in skipped],
        'by_source': by_source,
        'by_type': {t: summarize([r for r in fused if r['type'] == t]) for t in sorted({r['type'] for r in fused})},
        'by_strategy': {s: summarize([r for r in fused if r['strategy'] == s]) for s in sorted({r['strategy'] for r in fused})},
        'latency_ms': {'p50': round(statistics.median([r['ms'] for r in fused]), 1) if fused else None,
                       'p95': round(percentile([r['ms'] for r in fused], 0.95), 1) if fused else None},
        'detail': detail,
    }


# ---------------------------------------------------------------- answers (needs the LLM)

def answer_metrics(store, llm, questions, depth=2, progress=None):
    from backend.pipeline import answer_question
    chunk_text = {c['id']: norm(c['text']) for c in store.chunks()}
    rows, latencies = [], []
    for i, item in enumerate(questions):
        answerable = item.get('answerable', True)
        relevant = relevant_chunks(chunk_text, item) if answerable else set()
        if answerable and not relevant:
            continue
        started = time.perf_counter()
        row = {'id': item['id'], 'question': item['question'], 'answerable': answerable}
        try:
            result = answer_question(store, llm, item['question'], 'local', depth, [])
        except (RuntimeError, ValueError) as exc:
            row.update(error=str(exc)[:300], abstained=None)
            rows.append(row)
            continue
        latencies.append((time.perf_counter() - started) * 1000)
        answer = result['answer']
        cited = [c['chunk_id'] for c in result['citations']]
        numbers = {int(x) for x in CITATION.findall(answer)}
        paragraphs = [p for p in re.split(r'\n+', answer) if p.strip()]
        keywords = [norm(k) for k in item.get('keywords', [])]
        row.update(abstained=bool(result.get('abstained')), answer=answer,
                   keyword_recall=ratio(sum(1 for k in keywords if k in norm(answer)), len(keywords)) if keywords else None,
                   has_citation=bool(numbers and cited),
                   cites_gold=bool(set(cited) & relevant) if answerable else None,
                   citation_precision=ratio(sum(1 for c in cited if c in relevant), len(cited)) if cited and answerable else None,
                   paragraphs_cited=ratio(sum(1 for p in paragraphs if CITATION.search(p)), len(paragraphs)) if paragraphs else None)
        rows.append(row)
        if progress:
            progress(i + 1, len(questions))
    ok = [r for r in rows if r['answerable'] and r.get('abstained') is not None]
    off = [r for r in rows if not r['answerable'] and r.get('abstained') is not None]

    def mean(key, subset):
        values = [r[key] for r in subset if r.get(key) is not None]
        return round(sum(values) / len(values), 4) if values else None
    return {
        'answered_ratio': ratio(sum(1 for r in ok if not r['abstained']), len(ok)),
        'keyword_recall': mean('keyword_recall', [r for r in ok if not r['abstained']]),
        'has_citation_ratio': ratio(sum(1 for r in ok if not r['abstained'] and r['has_citation']), sum(1 for r in ok if not r['abstained'])),
        'cites_gold_ratio': ratio(sum(1 for r in ok if r.get('cites_gold')), len(ok)),
        'citation_precision': mean('citation_precision', ok),
        'paragraphs_cited_ratio': mean('paragraphs_cited', [r for r in ok if not r['abstained']]),
        'correct_abstention_ratio': ratio(sum(1 for r in off if r['abstained']), len(off)),
        'errors': sum(1 for r in rows if r.get('error')),
        'latency_ms': {'p50': round(statistics.median(latencies), 0) if latencies else None,
                       'p95': round(percentile(latencies, 0.95), 0) if latencies else None},
        'answerable_questions': len(ok), 'out_of_scope_questions': len(off), 'detail': rows,
    }


# ---------------------------------------------------------------- orchestration and history

def headline(report):
    graph, gold = report['graph'], report['gold']
    fused = (report.get('retrieval') or {}).get('by_source', {}).get('fused', {})
    answers = report.get('answers') or {}
    return {'hit1': fused.get('hit1'), 'hit3': fused.get('hit3'), 'hit6': fused.get('hit6'), 'mrr': fused.get('mrr'),
            'non_isolated_ratio': graph['non_isolated_ratio'], 'largest_component_ratio': graph['largest_component_ratio'],
            'link_recall': gold['link_recall'], 'entity_recall': gold['entity_recall'],
            'quote_verbatim_ratio': graph['quote_verbatim_ratio'], 'noise_ratio': graph['noise_ratio'],
            'keyword_recall': answers.get('keyword_recall'), 'cites_gold_ratio': answers.get('cites_gold_ratio'),
            'correct_abstention_ratio': answers.get('correct_abstention_ratio'),
            'nodes': graph['nodes'], 'edges': graph['edges']}


def run_evaluation(store, llm=None, dataset=None, answers=False, ablation=True, label='', depth=2, progress=None):
    data = load_dataset(dataset)
    questions = data['questions']
    started = datetime.now()
    report = {'id': started.strftime('%Y%m%d-%H%M%S'), 'created': started.isoformat(timespec='seconds'),
              'label': label, 'dataset': data.get('name'), 'questions_total': len(questions),
              'vector_ready': bool(store.meta('vector_generation')),
              'stale': {'communities': bool(store.meta('communities_stale')), 'vectors': bool(store.meta('vectors_stale'))}}
    if progress:
        progress('graph', 0, 1)
    report['graph'] = graph_metrics(store)
    report['gold'] = gold_graph_metrics(store, questions, depth)
    report['retrieval'] = retrieval_metrics(store, questions, depth, ablation=ablation,
                                            progress=(lambda d, t: progress('retrieval', d, t)) if progress else None)
    if answers:
        if llm is None or not llm.health()['ready']:
            raise RuntimeError('Danh gia cau tra loi can Ollama va model dang chay.')
        report['answers'] = answer_metrics(store, llm, questions, depth,
                                           progress=(lambda d, t: progress('answers', d, t)) if progress else None)
    report['summary'] = headline(report)
    directory = store.path / 'evaluations'
    directory.mkdir(exist_ok=True)
    (directory / (report['id'] + '.json')).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    return report


def list_runs(store):
    directory = store.path / 'evaluations'
    runs = []
    for path in sorted(directory.glob('*.json')) if directory.exists() else []:
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            runs.append({k: data.get(k) for k in ('id', 'created', 'label', 'summary', 'questions_total', 'stale')})
        except (OSError, ValueError):
            continue
    return runs


def load_run(store, identifier):
    if not re.fullmatch(r'[0-9]{8}-[0-9]{6}', identifier or ''):
        raise ValueError('Invalid evaluation id')
    path = store.path / 'evaluations' / (identifier + '.json')
    if not path.exists():
        raise FileNotFoundError(identifier)
    return json.loads(path.read_text(encoding='utf-8'))
