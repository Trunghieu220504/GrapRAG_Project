import math
import re
import unicodedata
from collections import defaultdict
from backend.graph import expand_bfs
from backend.vectors import embeddings


FUSION_K = 10     # reciprocal-rank-fusion constant; small, so a source's top passages dominate agreement of weak ranks
# Tuned with evaluation/dataset.json (scripts/evaluate.py): the semantic ranking is the most reliable signal here,
# while keyword (OR over every token) and graph rankings are noisier and act as complements.
SOURCE_SCALE = {'lexical': 0.5, 'vector': 1.5, 'graph': 0.5}


def fold_text(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.casefold())
                   if unicodedata.category(c) != 'Mn').replace('\u0111', 'd')


def question_facets(question):
    text = fold_text(question)
    facets = []
    if any(t in text for t in ('ten that', 'ten khai sinh', 'ten luc nho', 'ten cu')):
        facets.append(('name', ('ten la', 'ten that', 'khai sinh', 'doi ten', 'doi thanh')))
    if any(t in text for t in ('sinh ngay', 'ngay sinh', 'sinh nam', 'sinh khi', 'sinh vao')):
        facets.append(('birth', ('sinh ngay', 'ngay sinh', 'sinh nam', 'sinh vao')))
    return facets


def route_question(question):
    lower = question.casefold()
    folded = ''.join(c for c in unicodedata.normalize('NFD', lower) if unicodedata.category(c) != 'Mn').replace('\u0111', 'd')
    definition = any(term in folded for term in ('la gi', 'khai niem', 'dinh nghia', 'y nghia', 'noi dung co ban'))
    relation = any(term in folded for term in ('quan he', 'moi quan he', 'lien quan', 'dua tren', 'anh huong', 'tac dong', 'gom nhung', 'bao gom'))
    compare = any(term in folded for term in ('so sanh', 'khac nhau', 'giong nhau', 'phan biet', 'doi chieu'))
    synthesis = any(term in folded for term in ('phan tich', 'giai thich', 'tai sao', 'vi sao', 'nhu the nao', 'trinh bay', 'tong hop', 'vai tro', 'y nghia', 'suy luan', 'suy ra', 'rut ra', 'bai hoc', 'van dung', 'lien he'))
    entities = len(re.findall(r'\b[A-Z][^\s,;?!]{1,}(?:\s+[A-Z][^\s,;?!]{1,})*', question))
    score = (1 if definition else 0) + (2 if relation else 0) + (2 if compare else 0) + (1 if synthesis else 0) + min(entities, 2)
    if question_facets(question) and not (compare or synthesis):
        strategy = 'factual'
        weights = {'lexical': 1.5, 'vector': 1.0, 'graph': 0.3}
    elif compare or synthesis:
        strategy = 'hybrid'
        weights = {'lexical': 1.0, 'vector': 1.25, 'graph': 1.0}
    elif relation:
        strategy = 'vector_graph'
        weights = {'lexical': 0.8, 'vector': 1.2, 'graph': 1.35}
    elif definition:
        strategy = 'definition'
        weights = {'lexical': 1.45, 'vector': 1.15, 'graph': 0.25}
    elif entities >= 1 or score >= 4:
        strategy = 'hybrid'
        weights = {'lexical': 1.0, 'vector': 1.25, 'graph': 1.0}
    else:
        strategy = 'balanced'
        weights = {'lexical': 1.0, 'vector': 1.0, 'graph': 0.7}
    return {'strategy': strategy, 'score': score, 'weights': weights,
            'definition': definition, 'relation': relation, 'compare': compare,
            'synthesis': synthesis}


def retrieve(store, question, depth=2, limit=6, sources=None):
    """Fuse lexical, vector and graph rankings. `sources` restricts the fusion (used by the evaluation ablation)."""
    sources = set(sources or ('lexical', 'vector', 'graph'))
    route = route_question(question)
    route['weights'] = {k: (v * SOURCE_SCALE[k] if k in sources else 0.0) for k, v in route['weights'].items()}
    tokens = list(dict.fromkeys(re.findall(r'[^\W_]+', question.lower(), re.UNICODE)))[:24]
    expression = ' OR '.join('"' + token + '"' for token in tokens)
    lexical = store.rows('SELECT id FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT 16',
                         (expression,)) if expression and 'lexical' in sources else []
    graph = store.graph()
    matched_names = sorted({n['name'] for n in graph['nodes'] if n['name'].casefold() in question.casefold()}, key=len, reverse=True)
    # Prefer the named subject over common individual words in Vietnamese questions.
    focused, definitions = [], []
    if matched_names:
        phrase = '"' + matched_names[0].replace('"', '""') + '"'
        definition = re.search(r'\bl\u00e0 g\u00ec\b|\bkh\u00e1i ni\u1ec7m\b|\b\u0111\u1ecbnh ngh\u0129a\b', question.casefold())
        if definition:
            definitions = store.rows('SELECT id FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT 8',
                                 (phrase + ' AND ("kh\u00e1i ni\u1ec7m" OR "\u0111\u1ecbnh ngh\u0129a")',))
        focused += store.rows('SELECT id FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT 12', (phrase,))
    seeds = [n['id'] for n in graph['nodes'] if n['name'].casefold() in question.casefold()][:5]
    warnings, vectors, entity_vectors = [], [], []
    if store.meta('vector_generation') and sources & {'vector', 'graph'}:
        try:
            vectors = embeddings.search(store, question) if 'vector' in sources else []
            entity_vectors = embeddings.search(store, question, 'entity', 3)
        except (RuntimeError, ValueError, OSError) as exc:
            warnings.append(str(exc))
    else:
        warnings.append('Chua co chi muc vector; dang tim theo tu khoa va graph.')
    seeds = list(dict.fromkeys(seeds + [x[0] for x in entity_vectors if x[1] >= 0.72]))[:5]
    expanded = expand_bfs(graph['nodes'], graph['edges'], seeds, depth=depth)
    # Rank the passages of the expanded subgraph: close to a seed counts more, and an entity that
    # appears in many passages says little about any one of them (inverse-frequency damping).
    graph_score = defaultdict(float)
    for node in expanded['nodes']:
        passages = [x['chunk_id'] for x in store.rows('SELECT chunk_id FROM entity_evidence WHERE entity_id=?', (node['id'],))]
        share = 1 / (1 + expanded['distances'][node['id']]) / math.log2(2 + len(passages))
        for chunk_id in passages:
            graph_score[chunk_id] += share
    graph_sources = sorted(graph_score, key=graph_score.get, reverse=True)
    scores = defaultdict(float)
    weights = route['weights']
    facets = question_facets(question)
    if facets and 'lexical' in sources:
        # Attribute cues complement semantic vectors, including when graph extraction missed the fact.
        # Never insert an answer: only rank original source passages for generation.
        for chunk in store.chunks():
            text = fold_text(chunk['text'])
            hits = sum(any(cue in text for cue in cues) for _, cues in facets)
            subject = not matched_names or any(fold_text(n) in text for n in matched_names[:3])
            if hits and subject:
                scores[chunk['id']] += 5.0 * hits
    for rank, row in enumerate(definitions):
        scores[row['id']] += weights['lexical'] * 3 / (FUSION_K + rank + 1)
        chunk = store.chunk(row['id'])
        if chunk and re.search(re.escape(matched_names[0].casefold()) + r'[\s\u201d"\u2019]*l\u00e0\b', chunk['text'].casefold()):
            scores[row['id']] += 0.05
    for rank, identifier in enumerate(dict.fromkeys(x['id'] for x in focused)):
        scores[identifier] += weights['lexical'] * 2 / (FUSION_K + rank + 1)
    for ranking, source_weight in (([x['id'] for x in lexical], weights['lexical']),
                                   ([x[0] for x in vectors], weights['vector']),
                                   (list(dict.fromkeys(graph_sources)), weights['graph'])):
        for rank, identifier in enumerate(ranking):
            scores[identifier] += source_weight / (FUSION_K + rank + 1)
    # A zero score means only a source switched off for an ablation touched the passage; it is not a result.
    ranked = [identifier for identifier in sorted(scores, key=scores.get, reverse=True) if scores[identifier] > 0]
    chunks = [store.chunk(identifier) for identifier in ranked[:limit]]
    return {'chunks': [x for x in chunks if x], 'graph': expanded,
            'vector_available': bool(vectors), 'warnings': warnings,
            'strategy': route['strategy'], 'routing_score': route['score']}


def needs_decomposition(question):
    """Heuristic gate: only multi-part / comparative / explanatory questions pay for an extra model call."""
    route = route_question(question)
    folded = fold_text(question)
    parts = len(re.findall(r'\b(va|dong thoi|roi|sau do|cung nhu|tu do|tu day)\b|[,;]', folded))
    return bool(route['compare'] or route['synthesis'] or route['relation'] or len(question) > 110 or parts >= 2)


def merge_rounds(groups, cap=10):
    """Interleave ranked chunk lists so each sub-question keeps its best passages before any list gets a second one."""
    merged, seen = [], set()
    for rank in range(max((len(g) for g in groups), default=0)):
        for group in groups:
            if rank < len(group) and group[rank]['id'] not in seen:
                seen.add(group[rank]['id'])
                merged.append(group[rank])
                if len(merged) >= cap:
                    return merged
    return merged


def merge_graphs(graphs):
    nodes, edges = {}, {}
    for graph in graphs:
        for node in graph['nodes']:
            nodes.setdefault(node['id'], node)
        for edge in graph['edges']:
            edges.setdefault(edge['id'], edge)
    return {'nodes': list(nodes.values()), 'edges': list(edges.values()),
            'truncated': any(g.get('truncated') for g in graphs)}
