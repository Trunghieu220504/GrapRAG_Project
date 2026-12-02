import {useCallback, useEffect, useMemo, useRef, useState} from 'react';
import {LoaderCircle, Play} from 'lucide-react';
import {api, EvalState, Report, RunItem, RunSummary} from './api';
import {Card, Columns, GroupedBars, Legend, Lines, Meters, RankedBars, SERIES, Series, Tile, num, pct} from './charts';
import './evaluation.css';

const SOURCES: {key: string; label: string; color: string}[] = [
  {key: 'fused', label: 'Kết hợp (RRF)', color: SERIES.blue}, {key: 'lexical', label: 'Từ khóa (BM25)', color: SERIES.orange},
  {key: 'vector', label: 'Vector', color: SERIES.aqua}, {key: 'graph', label: 'Đồ thị', color: SERIES.yellow}];
const STAGES: Record<string, string> = {graph: 'Đo đồ thị', retrieval: 'Đo truy xuất', answers: 'Sinh câu trả lời'};
const STRATEGIES: Record<string, string> = {factual: 'Sự kiện', hybrid: 'Kết hợp', vector_graph: 'Vector + đồ thị', definition: 'Định nghĩa', balanced: 'Cân bằng'};
const when = (iso: string) => new Date(iso).toLocaleString('vi-VN', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
const runName = (r: RunItem) => r.label || when(r.created);

export default function Evaluation({base, ready, onError}: {base: string; ready: boolean; onError: (m: string) => void}) {
  const [runs, setRuns] = useState<RunItem[]>([]), [selected, setSelected] = useState(''), [report, setReport] = useState<Report | null>(null);
  const [running, setRunning] = useState<EvalState | null>(null), [label, setLabel] = useState(''), [answers, setAnswers] = useState(false);
  const [trend, setTrend] = useState<'retrieval' | 'graph'>('retrieval'), [onlyMisses, setOnlyMisses] = useState(false);
  const chosen = useRef('');

  const load = useCallback(async (pick?: string) => {
    const list = await api<{runs: RunItem[]; running: EvalState | null}>(base + '/evaluations');
    setRuns(list.runs);
    setRunning(list.running);
    const id = pick || chosen.current || list.runs[list.runs.length - 1]?.id || '';
    if (id) {chosen.current = id; setSelected(id); setReport(await api<Report>(base + '/evaluations/' + id));}
    else {setReport(null);}
    return list.running;
  }, [base]);

  useEffect(() => {chosen.current = ''; setReport(null); setRuns([]); void load().catch(e => onError(e.message));}, [base]);
  useEffect(() => {
    if (running?.status !== 'running') return;
    const timer = setInterval(async () => {
      try {
        const state = (await api<{running: EvalState | null}>(base + '/evaluations')).running;
        setRunning(state);
        if (state && state.status !== 'running') {
          if (state.status === 'failed') onError(state.error || 'Đánh giá thất bại');
          chosen.current = state.run || '';
          await load(state.run);
        }
      } catch (e) {onError((e as Error).message);}
    }, 1500);
    return () => clearInterval(timer);
  }, [running?.status, base]);

  async function start() {
    try {setRunning(await api<EvalState>(base + '/evaluations', {method: 'POST', body: JSON.stringify({answers, label})})); setLabel('');}
    catch (e) {onError((e as Error).message);}
  }

  const index = runs.findIndex(r => r.id === selected), previous: RunSummary | null = index > 0 ? runs[index - 1].summary : null;
  const delta = (key: keyof RunSummary) => {const a = report?.summary?.[key], b = previous?.[key]; return typeof a === 'number' && typeof b === 'number' ? a - b : null;};
  const sources = report?.retrieval.by_source ?? {}, active = SOURCES.filter(s => sources[s.key]);
  const hasVectors = !!report?.vector_ready;
  const trendSeries: Series[] = useMemo(() => {
    const pick = (k: keyof RunSummary) => runs.map(r => (typeof r.summary?.[k] === 'number' ? (r.summary[k] as number) : null));
    return trend === 'retrieval'
      ? [{key: 'hit1', label: 'Hit@1', color: SERIES.blue, values: pick('hit1')}, {key: 'hit3', label: 'Hit@3', color: SERIES.orange, values: pick('hit3')},
         {key: 'hit6', label: 'Hit@6', color: SERIES.aqua, values: pick('hit6')}]
      : [{key: 'non', label: 'Không cô lập', color: SERIES.blue, values: pick('non_isolated_ratio')},
         {key: 'big', label: 'Thành phần lớn nhất', color: SERIES.orange, values: pick('largest_component_ratio')},
         {key: 'link', label: 'Liên kết chuẩn', color: SERIES.aqua, values: pick('link_recall')}];
  }, [runs, trend]);
  const g = report?.graph, a = report?.answers;
  const rows = (report?.retrieval.detail ?? []).filter(r => !onlyMisses || !r.ranks.fused || r.ranks.fused > 3);

  return <section className="page eval-page">
    <div className="page-heading"><div><span className="eyebrow">CHỈ SỐ CHẤT LƯỢNG</span><h1>Đánh giá</h1></div>
      <div className="eval-run">
        {!!runs.length && <label>Lượt đo<select aria-label="Chọn lượt đánh giá" value={selected} onChange={e => {chosen.current = e.target.value; void load(e.target.value).catch(x => onError(x.message));}}>
          {[...runs].reverse().map(r => <option key={r.id} value={r.id}>{runName(r)} · {when(r.created)}</option>)}</select></label>}
        <input aria-label="Nhãn lượt đo" placeholder="Nhãn (vd. sau khi liên kết)" maxLength={80} value={label} onChange={e => setLabel(e.target.value)}/>
        <label className="check" title="Hỏi từng câu trong bộ đánh giá; cần Ollama đang chạy và chậm hơn nhiều"><input type="checkbox" checked={answers} onChange={e => setAnswers(e.target.checked)}/>Kèm câu trả lời</label>
        <button className="primary" disabled={!ready || running?.status === 'running'} onClick={() => void start()}>
          {running?.status === 'running' ? <LoaderCircle size={15} className="spin"/> : <Play size={15}/>}Chạy đánh giá</button>
      </div></div>

    {running?.status === 'running' && <div className="eval-progress" role="status"><span>{STAGES[running.stage] || running.stage} · {running.done}/{running.total}</span>
      <progress max={running.total || 1} value={running.done}/></div>}
    {!report && running?.status !== 'running' && <div className="empty-state"><h2>Chưa có lượt đánh giá nào</h2><p className="muted">Bấm “Chạy đánh giá” để đo đồ thị và truy xuất trên bộ câu hỏi chuẩn (evaluation/dataset.json). Không cần Ollama.</p></div>}

    {report && g && <>
      {(report.stale?.communities || report.stale?.vectors) && <p className="eval-note warn">Lượt đo này chạy khi cộng đồng/vector chưa được cập nhật sau lần sửa đồ thị gần nhất; hãy cập nhật chỉ mục rồi đo lại.</p>}
      {!hasVectors && <p className="eval-note warn">Chưa có chỉ mục vector nên cột “Vector” bằng 0 và truy xuất kết hợp thiếu một nguồn.</p>}
      <p className="eval-note">Bộ chuẩn “{report.dataset}” · {report.retrieval.covered_questions}/{report.questions_total} câu có đáp án trong tài liệu đã nhập
        {report.retrieval.skipped_questions.length > 0 && <> (bỏ qua {report.retrieval.skipped_questions.join(', ')})</>}. So với lượt đo liền trước{previous ? '' : ' (chưa có)'}.</p>

      <div className="viz-tiles">
        <Tile label="Hit@3 truy xuất" value={pct(report.summary.hit3)} delta={delta('hit3')} hint="Tỉ lệ câu hỏi có đoạn đúng trong 3 kết quả đầu"/>
        <Tile label="MRR" value={num(report.summary.mrr, 3)} delta={delta('mrr')} unit="raw" hint="Trung bình 1/hạng của đoạn đúng đầu tiên"/>
        <Tile label="Liên kết chuẩn" value={pct(report.summary.link_recall)} delta={delta('link_recall')} hint="Cặp khái niệm chuẩn nối được trong 2 bước (gồm cả cạnh đồng xuất hiện)"/>
        <Tile label="Thực thể không cô lập" value={pct(report.summary.non_isolated_ratio)} delta={delta('non_isolated_ratio')} hint="Thực thể có ít nhất một cạnh"/>
        <Tile label="Trích dẫn nguyên văn" value={pct(report.summary.quote_verbatim_ratio)} delta={delta('quote_verbatim_ratio')} hint="Bằng chứng nằm đúng trong đoạn nguồn"/>
        <Tile label="Độ phủ thực thể chuẩn" value={pct(report.summary.entity_recall)} delta={delta('entity_recall')} hint="Thực thể trong bộ chuẩn có mặt trong đồ thị"/>
      </div>

      <h2 className="eval-h">Truy xuất</h2>
      <div className="viz-grid">
        <Card wide title="Từng nguồn đóng góp bao nhiêu" note={<>Tỉ lệ câu có đoạn đúng trong top 1 / 3 / 6, theo nguồn. Cột cao nhất mỗi nhóm có ghi số.</>}
          table={{head: ['Nguồn', 'Hit@1', 'Hit@3', 'Hit@6', 'MRR'], rows: active.map(s => [s.label, pct(sources[s.key].hit1), pct(sources[s.key].hit3), pct(sources[s.key].hit6), num(sources[s.key].mrr, 3)])}}>
          <Legend items={active}/>
          <GroupedBars label="Hit@k theo nguồn truy xuất" categories={['Hit@1', 'Hit@3', 'Hit@6']}
            series={active.map(s => ({key: s.key, label: s.label, color: s.color, values: [sources[s.key].hit1, sources[s.key].hit3, sources[s.key].hit6]}))}/>
        </Card>
        <Card title="Theo loại câu hỏi và chiến lược" note={`Độ trễ truy xuất p50 ${num(report.retrieval.latency_ms.p50)} ms · p95 ${num(report.retrieval.latency_ms.p95)} ms`}>
          <table className="viz-table"><thead><tr><th>Nhóm</th><th>Câu</th><th>Hit@3</th><th>Hit@6</th><th>MRR</th></tr></thead><tbody>
            {Object.entries(report.retrieval.by_type).map(([k, m]) => <tr key={'t' + k}><td>{k === 'factoid' ? 'Sự kiện' : k === 'concept' ? 'Khái niệm' : k}</td><td>{m.questions}</td><td>{pct(m.hit3)}</td><td>{pct(m.hit6)}</td><td>{num(m.mrr, 3)}</td></tr>)}
            {Object.entries(report.retrieval.by_strategy).map(([k, m]) => <tr key={'s' + k} className="sub"><td>↳ {STRATEGIES[k] || k}</td><td>{m.questions}</td><td>{pct(m.hit3)}</td><td>{pct(m.hit6)}</td><td>{num(m.mrr, 3)}</td></tr>)}</tbody></table>
        </Card>
        <Card title="Xu hướng qua các lượt đo" note={runs.length < 2 ? 'Chạy thêm lượt đo sau khi thay đổi để thấy xu hướng.' : 'Mỗi điểm là một lượt đo.'}
          table={{head: ['Lượt đo', ...trendSeries.map(s => s.label)], rows: runs.map((r, i) => [runName(r), ...trendSeries.map(s => pct(s.values[i]))])}}>
          <div className="viz-switch inline" role="group" aria-label="Nhóm chỉ số"><button className={trend === 'retrieval' ? 'on' : ''} onClick={() => setTrend('retrieval')}>Truy xuất</button><button className={trend === 'graph' ? 'on' : ''} onClick={() => setTrend('graph')}>Đồ thị</button></div>
          <Legend items={trendSeries}/>
          <Lines label="Xu hướng chỉ số theo lượt đo" categories={runs.map(runName)} series={trendSeries}/>
        </Card>
      </div>

      <h2 className="eval-h">Đồ thị tri thức</h2>
      <div className="viz-counts"><span><b>{num(g.nodes)}</b> thực thể</span><span><b>{num(g.typed_edges)}</b> quan hệ có kiểu</span><span><b>{num(g.inferred_edges)}</b> liên kết đồng xuất hiện</span>
        <span><b>{num(g.components)}</b> thành phần liên thông</span><span><b>{num(g.communities)}</b> cộng đồng</span><span><b>{num(g.avg_degree, 2)}</b> bậc trung bình</span><span><b>{num(g.modularity, 3)}</b> modularity</span></div>
      <div className="viz-grid">
        <Card title="Độ liên thông và độ tin cậy" note="Tỉ lệ càng cao càng tốt, trừ “Cộng đồng chỉ 1 thực thể” (càng thấp càng tốt)."
          table={{head: ['Chỉ số', 'Giá trị'], rows: [['Không cô lập', pct(g.non_isolated_ratio)], ['Thành phần lớn nhất', pct(g.largest_component_ratio)], ['Chỉ tính quan hệ có kiểu: không cô lập', pct(g.typed_non_isolated_ratio)],
            ['Chỉ tính quan hệ có kiểu: thành phần lớn nhất', pct(g.typed_largest_component_ratio)], ['Thực thể có bằng chứng', pct(g.entity_evidence_ratio)], ['Cạnh có bằng chứng', pct(g.edge_evidence_ratio)],
            ['Trích dẫn nguyên văn', pct(g.quote_verbatim_ratio)], ['Đoạn có thực thể', pct(g.chunks_with_entities_ratio)], ['Đoạn đã trích xuất', pct(g.chunks_processed_ratio)],
            ['Cộng đồng chỉ 1 thực thể', pct(g.community_singleton_ratio)], ['Liên kết chuẩn (mọi cạnh)', pct(report.gold.link_recall)], ['Liên kết chuẩn (chỉ cạnh có kiểu)', pct(report.gold.typed_link_recall)]]}}>
          <Meters items={[
            {label: 'Không cô lập', value: g.non_isolated_ratio, hint: 'Thực thể có ít nhất một cạnh'},
            {label: 'Thành phần lớn nhất', value: g.largest_component_ratio, hint: 'Phần đồ thị nằm trong khối liên thông lớn nhất'},
            {label: 'Chỉ quan hệ có kiểu: không cô lập', value: g.typed_non_isolated_ratio, hint: 'Bỏ các cạnh đồng xuất hiện'},
            {label: 'Liên kết chuẩn (mọi cạnh)', value: report.gold.link_recall, hint: `${report.gold.links_total} cặp chuẩn, nối trong 2 bước`},
            {label: 'Liên kết chuẩn (chỉ cạnh có kiểu)', value: report.gold.typed_link_recall},
            {label: 'Bằng chứng nguyên văn', value: g.quote_verbatim_ratio}, {label: 'Cạnh có bằng chứng', value: g.edge_evidence_ratio},
            {label: 'Đoạn có thực thể', value: g.chunks_with_entities_ratio}, {label: 'Cộng đồng chỉ 1 thực thể ↓', value: g.community_singleton_ratio, hint: 'Càng thấp càng tốt'}]}/>
        </Card>
        <Card title="Kích thước các thành phần liên thông" note="Số thành phần theo số thực thể. Nhiều thành phần cỡ 1 nghĩa là còn nhiều thực thể rời rạc."
          table={{head: ['Số thực thể', 'Số thành phần'], rows: g.size_histogram.map(h => [h.label, h.count])}}>
          <Columns label="Số thành phần liên thông theo kích thước" categories={g.size_histogram.map(h => h.label)} values={g.size_histogram.map(h => h.count)}/>
        </Card>
        <Card title="Loại thực thể" table={{head: ['Loại', 'Số lượng'], rows: g.entity_types.map(t => [t.label, t.count])}}><RankedBars items={g.entity_types}/></Card>
        <Card title="Loại quan hệ" note="RELATES_TO là liên kết yếu từ việc hai thực thể cùng nằm trong một câu." table={{head: ['Quan hệ', 'Số lượng'], rows: g.relation_types.map(t => [t.label, t.count])}}><RankedBars items={g.relation_types} color={SERIES.blue}/></Card>
      </div>

      <h2 className="eval-h">Câu trả lời</h2>
      {a ? <div className="viz-grid"><Card title="Chất lượng câu trả lời" note={`${a.answerable_questions} câu trong phạm vi · ${a.out_of_scope_questions} câu ngoài phạm vi · độ trễ p50 ${num(a.latency_ms?.p50)} ms`}>
          <Meters items={[{label: 'Có trả lời', value: a.answered_ratio}, {label: 'Phủ từ khóa chuẩn', value: a.keyword_recall}, {label: 'Có trích dẫn', value: a.has_citation_ratio},
            {label: 'Trích dẫn đúng đoạn chuẩn', value: a.cites_gold_ratio}, {label: 'Độ chính xác trích dẫn', value: a.citation_precision}, {label: 'Đoạn văn đều có trích dẫn', value: a.paragraphs_cited_ratio},
            {label: 'Từ chối đúng câu ngoài phạm vi', value: a.correct_abstention_ratio}]}/></Card></div>
        : <p className="eval-note">Lượt đo này chưa chấm câu trả lời. Bật “Kèm câu trả lời” (cần Ollama) rồi chạy lại.</p>}

      <h2 className="eval-h">Từng câu hỏi</h2>
      <label className="check eval-filter"><input type="checkbox" checked={onlyMisses} onChange={e => setOnlyMisses(e.target.checked)}/>Chỉ hiện câu chưa vào top 3 (kết hợp)</label>
      <div className="viz-table-wrap"><table className="viz-table questions"><thead><tr><th>Mã</th><th>Câu hỏi</th><th>Chiến lược</th>{active.map(s => <th key={s.key} title="Hạng của đoạn đúng đầu tiên">{s.label}</th>)}<th>Trang chuẩn</th></tr></thead>
        <tbody>{rows.map(r => <tr key={r.id}><td>{r.id}</td><td>{r.question}</td><td>{STRATEGIES[r.strategy] || r.strategy}</td>
          {active.map(s => <td key={s.key} className={'rank ' + (r.ranks[s.key] ? (r.ranks[s.key]! <= 3 ? 'hit' : 'late') : 'miss')}>{r.ranks[s.key] ? '#' + r.ranks[s.key] : '—'}</td>)}
          <td>{r.gold_pages.join(', ')}</td></tr>)}
          {!rows.length && <tr><td colSpan={4 + active.length} className="muted">Mọi câu đều vào top 3.</td></tr>}</tbody></table></div>
    </>}
  </section>;
}
