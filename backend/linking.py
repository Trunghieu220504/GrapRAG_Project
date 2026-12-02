"""Deterministic graph enrichment: no LLM, only literal mentions in the source text.

1. Mention scan: an entity that is spelled out in a chunk gets that chunk (and sentence) as evidence,
   even when the model only extracted it from a neighbouring chunk.
2. Co-occurrence: two entities spelled out in the same sentence get a weak RELATES_TO edge whose evidence
   is that sentence. It is stored apart from the model's typed relations and can be rebuilt at any time.

Very frequent entities ("hubs", e.g. the book's subject) get no mention evidence (it would swamp retrieval
with unrelated passages) and only join a co-occurrence edge when the pair meets in several separate passages.
"""
import re
from backend.llm import source_sentences
from backend.store import uid

INFERRED = 'RELATES_TO'
MIN_NAME = 4            # shorter names ("cần", "t.2") are too ambiguous to match literally
MAX_PER_SENTENCE = 6    # more entities than this in one sentence is a list, not a relationship
HUB_FLOOR = 30          # an entity found in more chunks than max(HUB_FLOOR, 6% of chunks) is a hub
HUB_SHARE = 0.06
HUB_PAIR_CHUNKS = 2     # a pair that includes a hub needs this many separate passages to count


def _pattern(name):
    return re.compile(r'(?<!\w)' + re.escape(name) + r'(?!\w)', re.IGNORECASE)


def sentence_hits(sentence, patterns):
    """Entities spelled out in a sentence, longest-name-wins when one name sits inside another."""
    spans = []
    for identifier, pattern in patterns:
        for match in pattern.finditer(sentence):
            spans.append((match.start(), match.end(), identifier))
    spans.sort(key=lambda s: (s[0] - s[1], s[0]))        # longest first
    kept = []
    for start, end, identifier in spans:
        if any(start >= k[0] and end <= k[1] for k in kept):
            continue
        kept.append((start, end, identifier))
    return sorted({identifier: start for start, end, identifier in kept}.items(), key=lambda kv: kv[1])


def enrich(store, check=lambda: None, mentions=True, cooccurrence=True):
    entities = [e for e in store.rows('SELECT id,name FROM entities') if len(e['name']) >= MIN_NAME]
    chunks = store.chunks()
    patterns = [(e['id'], _pattern(e['name'])) for e in entities]
    sentences = {c['id']: source_sentences(c['text']) for c in chunks}
    frequency = {}
    for chunk in chunks:
        text = ' '.join(sentences[chunk['id']])
        for identifier, pattern in patterns:
            if pattern.search(text):
                frequency[identifier] = frequency.get(identifier, 0) + 1
    limit = max(HUB_FLOOR, int(HUB_SHARE * len(chunks)))
    present = [(i, p) for i, p in patterns if frequency.get(i, 0) > 0]
    hub_ids = {i for i, _ in present if frequency[i] > limit}
    mention_rows, pairs = [], {}
    for n, chunk in enumerate(chunks):
        if n % 25 == 0:
            check()
        first = {}
        for sentence in sentences[chunk['id']]:
            hits = sentence_hits(sentence, present)
            for identifier, _ in hits:
                if identifier not in hub_ids:
                    first.setdefault(identifier, sentence)
            if len(hits) < 2 or len(hits) > MAX_PER_SENTENCE:
                continue
            ids = [h[0] for h in hits]
            for i, a in enumerate(ids):
                for b in ids[i + 1:]:
                    key = (a, b) if a < b else (b, a)
                    pairs.setdefault(key, {}).setdefault(chunk['id'], sentence)
        mention_rows += [(identifier, chunk['id'], sentence) for identifier, sentence in first.items()]
    report = {'entities_scanned': len(present), 'hubs': len(hub_ids), 'mention_evidence_added': 0,
              'inferred_edges': 0, 'pairs_already_typed': 0, 'hub_pairs_dropped': 0}
    with store.db() as db:
        if mentions:
            before = db.execute('SELECT COUNT(*) FROM entity_evidence').fetchone()[0]
            db.executemany('INSERT OR IGNORE INTO entity_evidence VALUES(?,?,?)', mention_rows)
            report['mention_evidence_added'] = db.execute('SELECT COUNT(*) FROM entity_evidence').fetchone()[0] - before
        if cooccurrence:
            db.execute('DELETE FROM relationship_evidence WHERE relationship_id IN (SELECT id FROM relationships WHERE relation=?)', (INFERRED,))
            db.execute('DELETE FROM relationships WHERE relation=?', (INFERRED,))
            typed = {frozenset((r['source'], r['target'])) for r in db.execute('SELECT source,target FROM relationships')}
            for (a, b), evidence in pairs.items():
                if (a in hub_ids or b in hub_ids) and len(evidence) < HUB_PAIR_CHUNKS:
                    report['hub_pairs_dropped'] += 1
                    continue
                if frozenset((a, b)) in typed:
                    report['pairs_already_typed'] += 1
                    continue
                identifier = uid()
                db.execute('INSERT INTO relationships VALUES(?,?,?,?)', (identifier, a, b, INFERRED))
                db.executemany('INSERT INTO relationship_evidence VALUES(?,?,?)',
                               [(identifier, chunk_id, quote) for chunk_id, quote in evidence.items()])
                report['inferred_edges'] += 1
        store.mark_stale(db)
    return report
