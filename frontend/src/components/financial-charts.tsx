'use client';
import { useState } from 'react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ChartNoAxesCombined, Info, LoaderCircle } from 'lucide-react';
import type { Dataset, DataState, ResearchEvidence } from '@/types/research';

export function MarketPerformanceChart({ evidence }: { evidence: ResearchEvidence }) {
  const times = evidence.data.close_times;
  const series = evidence.data.records;
  if (!Array.isArray(times) || times.length < 2 || !Array.isArray(series) || !series.length ||
      series.some(row => !Array.isArray(row.close_prices) || row.close_prices.length !== times.length || row.close_prices[0] <= 0)) return null;
  const crypto = evidence.data.dataset === 'crypto_performance';
  const colors = ['#315a94', '#177e68', '#aa5b22'];
  const points = times.map((time, index) => ({
    time: String(time).slice(0, 16).replace('T', ' '),
    ...Object.fromEntries(series.map(row => [row.symbol, Number((100 * row.close_prices[index] / row.close_prices[0]).toFixed(3))])),
  }));
  return <section className="answer-metrics" aria-label="归一化收盘价走势">
    <h4>收盘价走势（起点 = 100）</h4>
    <p className="text-sm text-slate-600">{crypto ? `Binance 现货 · ${evidence.data.interval} · UTC` : 'Twelve Data · 美股日线 · 交易所日期'}</p>
    <div className="chart-box">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <LineChart data={points}>
          <CartesianGrid vertical={false} stroke="#edf0f4" />
          <XAxis dataKey="time" minTickGap={24} tick={{ fontSize: 10 }} />
          <YAxis domain={['auto', 'auto']} tick={{ fontSize: 10 }} />
          <Tooltip />
          <Legend />
          {series.map((row, index) => <Line key={row.symbol} dataKey={row.symbol} stroke={colors[index]} dot={false} isAnimationActive={false} />)}
        </LineChart>
      </ResponsiveContainer>
    </div>
  </section>;
}

export function FinancialMetrics({ data, state }: { data: Dataset | null; state: DataState }) { return <div className="metrics-grid">{['市盈率 PE (TTM)', '市净率 PB', '净资产收益率 ROE'].map((label, i) => <section className="metric-card" key={label}><div>{label}<Info size={13} /></div><p>{state === 'loading' ? '···' : state === 'empty' || !data ? '—' : data.metrics[i].value}<span>{state === 'ready' && data && data.metrics[i].value !== '—' ? (i === 2 ? '%' : '倍') : ''}</span></p><footer><span className="metric-line" />{data?.metrics[i].note || '等待样本'}<span>{!data ? '等待数据' : data.metrics[i].value === '—' ? '未提供' : data.isDemo === false ? '接口数据' : '演示值'}</span></footer></section>)}</div>; }
function ChartState({ state }: { state: DataState }) { return <div className="chart-empty">{state === 'loading' ? <LoaderCircle className="animate-spin" size={24} /> : <ChartNoAxesCombined size={28} />}<strong>{state === 'loading' ? '正在载入证据数据' : '暂无可展示的数据'}</strong><small>{state === 'loading' ? '等待后端返回数据' : '接口未提供该项数据时不绘制虚构曲线'}</small></div>; }
export function FinancialCharts({ data, state }: { data: Dataset | null; state: DataState }) {
  const [range, setRange] = useState('1Y'); const [metric, setMetric] = useState<'revenue' | 'profit'>('revenue');
  const cutoff = new Date(data?.prices.at(-1)?.date || '1970-01-01');
  cutoff.setMonth(cutoff.getMonth() - (range === '3M' ? 3 : range === '6M' ? 6 : 12));
  const prices = data?.isDemo === false ? data.prices.filter(row => new Date(row.date) >= cutoff) : data?.prices.slice(range === '3M' ? -3 : range === '6M' ? -6 : 0) || [];
  const effective = !data && state !== 'loading' ? 'empty' : state;
  const priceState: DataState = effective === 'ready' && !prices.length ? 'empty' : effective;
  const financialState: DataState = effective === 'ready' && !data?.financials.length ? 'empty' : effective;
  return <div className="charts-grid"><section className="card chart-card"><div className="card-heading"><h2>价格走势 <span>Price trend</span></h2><div className="segmented" aria-label="价格时间范围">{['3M', '6M', '1Y'].map(v => <button aria-pressed={range === v} className={range === v ? 'selected' : ''} key={v} onClick={() => setRange(v)}>{v}</button>)}</div></div><div className="chart-subtitle"><span>人民币 / 元</span><span>{prices[0]?.date} — {prices.at(-1)?.date}</span></div>{priceState !== 'ready' ? <ChartState state={priceState} /> : <div className="chart-box"><ResponsiveContainer width="100%" height="100%" minWidth={0}><AreaChart data={prices} margin={{ top: 16, right: 8, left: -15, bottom: 0 }}><CartesianGrid strokeDasharray="3 4" vertical={false} stroke="#edf0f4" /><XAxis dataKey="date" tickFormatter={v => v.slice(5)} axisLine={false} tickLine={false} tick={{ fontSize: 10, fill: '#8491a2' }} minTickGap={20} /><YAxis domain={['auto', 'auto']} axisLine={false} tickLine={false} tick={{ fontSize: 10, fill: '#8491a2' }} /><Tooltip formatter={(value) => [`¥${Number(value).toFixed(2)}`, data?.isDemo === false ? '收盘价（前复权）' : '演示价格']} contentStyle={{ borderRadius: 8, borderColor: '#e5eaf0', fontSize: 12 }} /><Area type="linear" dataKey="price" stroke="#315a94" strokeWidth={2} fill="#eef3fa" isAnimationActive={false} /></AreaChart></ResponsiveContainer></div>}<div className="chart-source"><span className="legend-dot" /> Evidence 数据 <span>{prices.length ? data?.isDemo === false ? '扶摇 · 前复权日线' : 'DEMO · 未复权' : '无历史价格数据'}</span></div></section><section className="card chart-card"><div className="card-heading"><h2>财务趋势 <span>Financials</span></h2><div className="segmented" aria-label="财务指标"><button aria-pressed={metric === 'revenue'} className={metric === 'revenue' ? 'selected' : ''} onClick={() => setMetric('revenue')}>营业收入</button><button aria-pressed={metric === 'profit'} className={metric === 'profit' ? 'selected' : ''} onClick={() => setMetric('profit')}>净利润</button></div></div><div className="chart-subtitle"><span>人民币 / 亿元</span><span>{data?.financials.length ? `${data.financials[0].year} — ${data.financials.at(-1)?.year}` : '暂无序列'}</span></div>{financialState !== 'ready' ? <ChartState state={financialState} /> : <div className="chart-box"><ResponsiveContainer width="100%" height="100%" minWidth={0}><BarChart data={data?.financials} margin={{ top: 16, right: 8, left: -20, bottom: 0 }}><CartesianGrid strokeDasharray="3 4" vertical={false} stroke="#edf0f4" /><XAxis dataKey="year" axisLine={false} tickLine={false} tick={{ fontSize: 10, fill: '#8491a2' }} /><YAxis axisLine={false} tickLine={false} tick={{ fontSize: 10, fill: '#8491a2' }} /><Tooltip cursor={{ fill: '#f6f8fb' }} formatter={value => [`${Number(value).toFixed(2)} 亿元`, metric === 'revenue' ? '营业收入' : '归母净利润']} contentStyle={{ borderRadius: 8, borderColor: '#e5eaf0', fontSize: 12 }} /><Bar dataKey={metric} fill={metric === 'revenue' ? '#527bb0' : '#439488'} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} /></BarChart></ResponsiveContainer></div>}<div className="chart-source"><span className="legend-dot" /> {metric === 'revenue' ? '营业收入' : '净利润'}<span>{data?.financials.length ? data?.isDemo === false ? '扶摇 · 年度利润表' : 'DEMO DATA' : 'Evidence 未提供历史序列'}</span></div></section></div>;
}
