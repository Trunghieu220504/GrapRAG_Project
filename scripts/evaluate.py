"""Run the evaluation suite on a project and print the headline metrics.

    python scripts/evaluate.py <project> [--label baseline] [--answers] [--dataset file.json] [--no-ablation]

Graph and retrieval metrics need no LLM. --answers also asks every question (needs Ollama).
The full report is saved to data/projects/<project>/evaluations/ and shown in the "Danh gia" tab.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.evaluation import run_evaluation
from backend.llm import Ollama
from backend.store import ProjectStore


def pct(value):
    return '   n/a' if value is None else f'{value * 100:5.1f}%'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('project')
    parser.add_argument('--label', default='')
    parser.add_argument('--dataset')
    parser.add_argument('--answers', action='store_true')
    parser.add_argument('--no-ablation', action='store_true')
    args = parser.parse_args()
    store = ProjectStore(ROOT / 'data' / 'projects', args.project)
    last = {}

    def progress(stage, done, total):
        if last.get(stage) != done and (done == total or done % 10 == 0):
            print(f'  {stage}: {done}/{total}', flush=True)
        last[stage] = done
    report = run_evaluation(store, Ollama() if args.answers else None, args.dataset, args.answers,
                            not args.no_ablation, args.label, progress=progress)
    s, g = report['summary'], report['graph']
    print(f"\nRun {report['id']} {report['label']}  ({report['retrieval']['covered_questions']}/{report['questions_total']} questions covered)")
    print(f"Graph      nodes {g['nodes']}  edges {g['edges']} (typed {g['typed_edges']}, inferred {g['inferred_edges']})  communities {g['communities']}")
    print(f"           non-isolated {pct(s['non_isolated_ratio'])}  largest component {pct(s['largest_component_ratio'])}  gold link recall {pct(s['link_recall'])}")
    print(f"           quote verbatim {pct(s['quote_verbatim_ratio'])}  noise {pct(s['noise_ratio'])}  entity recall {pct(s['entity_recall'])}")
    for name, m in report['retrieval']['by_source'].items():
        print(f"Retrieval  {name:8s} hit@1 {pct(m['hit1'])}  hit@3 {pct(m['hit3'])}  hit@6 {pct(m['hit6'])}  MRR {m['mrr']}")
    if report.get('answers'):
        a = report['answers']
        print(f"Answers    keyword recall {pct(a['keyword_recall'])}  cites gold {pct(a['cites_gold_ratio'])}  correct abstention {pct(a['correct_abstention_ratio'])}")
    if not report['vector_ready']:
        print('Note: no vector index, so vector retrieval was skipped.')
    if any(report['stale'].values()):
        print('Note: communities/vectors are stale; rebuild them before trusting these numbers.')
