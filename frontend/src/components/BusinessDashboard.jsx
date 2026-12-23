import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Award, CircleDollarSign, Clock3, GraduationCap, Percent, TrendingUp, Users, Wallet, X } from 'lucide-react';
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useApi } from '../hooks/useApi';
import { ErrorState, Loading } from './ui';
import { formatCompactINR, formatINR, formatPercent } from '../utils/files';
import './business-dashboard.css';

const tick = { fontSize: 11, fill: 'var(--muted)' };
const money = value => formatINR(value);
const legendText = value => <span style={{ color: 'var(--text)' }}>{value}</span>;
const trim = (text, size = 16) => text.length > size ? text.slice(0, size - 1) + '…' : text;

function Tile({ icon: Icon, label, value, note, tone }) {
  return <section className={`bi-tile ${tone || ''}`}>
    <div className="bi-tile-head"><span>{label}</span><Icon size={16} aria-hidden="true"/></div>
    <strong>{value}</strong>{note && <small>{note}</small>}
  </section>;
}

function Visual({ title, subtitle, children, className = '' }) {
  return <section className={`bi-visual ${className}`}><header><h3>{title}</h3>{subtitle && <p>{subtitle}</p>}</header>{children}</section>;
}

function DataBar({ value, tone = 'received' }) {
  if (value == null) return <span className="muted">—</span>;
  return <span className="bi-databar"><span className={tone} style={{ width: `${Math.max(0, Math.min(100, value)) * 0.5}px` }}/><em>{value}%</em></span>;
}

/** Power BI-style overview of fee collections and learning performance per batch. */
export default function BusinessDashboard() {
  const [course, setCourse] = useState('');
  const [batch, setBatch] = useState('');
  const [branch, setBranch] = useState('');
  const query = new URLSearchParams(Object.entries({ course, batch, branch }).filter(([, value]) => value)).toString();
  const { data, loading, error, reload } = useApi(`/finance/dashboard/?${query}`);
  const options = useMemo(() => data?.filters ?? { courses: [], batches: [], branches: [] }, [data?.filters]);
  if (error) return <ErrorState message={error} retry={reload}/>;
  if (!data) return <Loading/>;
  const k = data.kpis;
  const rows = data.batches;
  const chartRows = rows.filter(row => row.billed || row.received).map(row => ({ ...row, name: trim(row.title) }));
  const perfRows = rows.filter(row => row.average_score != null).map(row => ({ ...row, name: trim(row.title) }));
  const share = [{ name: 'Received', value: k.received, key: 'received' }, { name: 'Pending', value: k.pending, key: 'pending' }].filter(item => item.value > 0);
  const pick = row => { setCourse(''); setBatch(batch === String(row.id) ? '' : String(row.id)); };
  const pickBranch = row => { setBatch(''); const id = String(row.id ?? -1); setBranch(branch === id ? '' : id); };
  const branchRows = (data.branches ?? []).map(row => ({ ...row, label: trim(row.name, 18) }));
  const showBranches = (options.branches ?? []).length > 0;

  return <div className="bi-dashboard" aria-busy={loading || undefined}>
    <div className="bi-bar">
      <div><h2>Business overview</h2><p>Fee collections and performance by batch · updates as payments are recorded or uploaded</p></div>
      <div className="bi-slicers" role="group" aria-label="Dashboard filters">
        {showBranches && <label>Branch<select value={branch} onChange={event => { setBranch(event.target.value); setBatch(''); }}>
          <option value="">All branches</option>{options.branches.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          <option value="-1">No branch</option></select></label>}
        <label>Course<select value={course} onChange={event => { setCourse(event.target.value); setBatch(''); }}>
          <option value="">All courses</option>{options.courses.map(([id, title]) => <option key={id} value={id}>{title}</option>)}</select></label>
        <label>Batch<select value={batch} onChange={event => setBatch(event.target.value)}>
          <option value="">All batches</option>{options.batches.filter(item => (!course || String(item.course) === course) && (!branch || String(item.branch ?? -1) === branch))
            .map(item => <option key={item.id} value={item.id}>{item.title}</option>)}</select></label>
        {(course || batch || branch) && <button type="button" className="bi-clear" onClick={() => { setCourse(''); setBatch(''); setBranch(''); }}><X size={14}/>Clear</button>}
      </div>
    </div>

    <div className="bi-tiles">
      <Tile icon={CircleDollarSign} label="Total billed" value={formatCompactINR(k.billed)} note={`${k.students} students · ${k.batches} batches`}/>
      <Tile icon={Wallet} label="Payments received" value={formatCompactINR(k.received)} note={`${formatCompactINR(k.this_month)} this month`} tone="received"/>
      <Tile icon={Clock3} label="Pending dues" value={formatCompactINR(k.pending)} note={`${k.defaulters} students have paid nothing`} tone="pending"/>
      <Tile icon={Percent} label="Collection rate" value={formatPercent(k.collection_rate)} note="Received ÷ billed"/>
      <Tile icon={TrendingUp} label="Average score" value={formatPercent(k.average_score)} note="Best evaluated result per assessment"/>
      <Tile icon={GraduationCap} label="Pass rate" value={formatPercent(k.pass_rate)} note="Results at or above the pass mark"/>
      <Tile icon={Award} label="Certificates" value={k.certificates} note="Valid certificates issued"/>
      <Tile icon={Users} label="Active batches" value={k.active_batches} note={`of ${k.batches} in view`}/>
    </div>

    {showBranches && branchRows.length > 0 && <div className="bi-grid">
      <Visual title="Branch-wise collections" subtitle="Received and pending fees per branch · select a bar to filter" className="span-2">
        <div className="bi-chart"><ResponsiveContainer width="100%" height="100%">
          <BarChart data={branchRows} margin={{ top: 8, right: 8, left: 4, bottom: 0 }} barCategoryGap="32%">
            <CartesianGrid vertical={false} stroke="var(--border)"/>
            <XAxis dataKey="label" tick={tick} axisLine={false} tickLine={false} interval={0}/>
            <YAxis tick={tick} axisLine={false} tickLine={false} tickFormatter={formatCompactINR} width={64}/>
            <Tooltip formatter={money} cursor={{ fill: 'var(--surface-subtle)' }}/>
            <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} formatter={legendText}/>
            <Bar dataKey="received" name="Received" stackId="fees" fill="var(--bi-received)" stroke="var(--bi-gap)" strokeWidth={2} onClick={pickBranch} cursor="pointer"/>
            <Bar dataKey="pending" name="Pending" stackId="fees" fill="var(--bi-pending)" stroke="var(--bi-gap)" strokeWidth={2} radius={[4, 4, 0, 0]} onClick={pickBranch} cursor="pointer"/>
          </BarChart></ResponsiveContainer></div>
      </Visual>
      <Visual title="Branch team & admissions" subtitle="Admission Team size and new students this month">
        <ol className="bi-list">{branchRows.map(row => <li key={row.id ?? 'none'}>
          <span><strong>{row.name}</strong><small>{row.sales_team} Admission Team · {row.trainers} trainers · {row.students} students</small></span>
          <em>{row.admissions_this_month} new</em></li>)}</ol>
      </Visual>
    </div>}

    {showBranches && branchRows.length > 0 && <section className="bi-visual">
      <header><h3>Branch matrix</h3><p>Select a branch to filter the dashboard</p></header>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Branch matrix"><table className="bi-table"><thead><tr>
        <th scope="col">Branch</th><th scope="col">Admission Team</th><th scope="col">Batches</th><th scope="col">Students</th><th scope="col">New this month</th>
        <th scope="col">Billed</th><th scope="col">Received</th><th scope="col">Pending</th><th scope="col">Collection</th><th scope="col">Avg score</th><th scope="col">Pass rate</th>
      </tr></thead><tbody>{branchRows.map(row => <tr key={row.id ?? 'none'} className={branch === String(row.id ?? -1) ? 'selected' : undefined}>
        <td><button type="button" className="bi-row-button" onClick={() => pickBranch(row)} aria-pressed={branch === String(row.id ?? -1)}>{row.name}</button></td>
        <td>{row.sales_team}</td><td>{row.active_batches}/{row.batches}</td><td>{row.students}</td><td>{row.admissions_this_month}</td>
        <td>{formatINR(row.billed)}</td><td>{formatINR(row.received)}</td><td className={row.pending ? 'bi-pending-text' : undefined}>{formatINR(row.pending)}</td>
        <td><DataBar value={row.collection_rate}/></td><td><DataBar value={row.average_score} tone="score"/></td><td><DataBar value={row.pass_rate} tone="pass"/></td>
      </tr>)}</tbody></table></div>
    </section>}

    <div className="bi-grid">
      <Visual title="Received vs pending by batch" subtitle="Select a bar to filter the dashboard to that batch" className="span-2">
        {chartRows.length ? <div className="bi-chart tall"><ResponsiveContainer width="100%" height="100%">
          <BarChart data={chartRows} margin={{ top: 8, right: 8, left: 4, bottom: 0 }} barCategoryGap="28%">
            <CartesianGrid vertical={false} stroke="var(--border)"/>
            <XAxis dataKey="name" tick={tick} axisLine={false} tickLine={false} interval={0}/>
            <YAxis tick={tick} axisLine={false} tickLine={false} tickFormatter={formatCompactINR} width={64}/>
            <Tooltip formatter={money} cursor={{ fill: 'var(--surface-subtle)' }} />
            <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} formatter={legendText}/>
            <Bar dataKey="received" name="Received" stackId="fees" fill="var(--bi-received)" stroke="var(--bi-gap)" strokeWidth={2} onClick={pick} cursor="pointer"/>
            <Bar dataKey="pending" name="Pending" stackId="fees" fill="var(--bi-pending)" stroke="var(--bi-gap)" strokeWidth={2} radius={[4, 4, 0, 0]} onClick={pick} cursor="pointer"/>
          </BarChart></ResponsiveContainer></div>
          : <p className="bi-empty">Set batch fees and record payments in Finance to see collections here.</p>}
      </Visual>

      <Visual title="Collection status" subtitle="Share of billed fees">
        {share.length ? <div className="bi-chart donut"><ResponsiveContainer width="100%" height="100%"><PieChart>
          <Pie data={share} dataKey="value" nameKey="name" innerRadius="62%" outerRadius="88%" stroke="var(--bi-gap)" strokeWidth={2} paddingAngle={1}>
            {share.map(item => <Cell key={item.key} fill={`var(--bi-${item.key})`}/>)}
          </Pie><Tooltip formatter={money}/><Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} formatter={legendText}/></PieChart></ResponsiveContainer>
          <div className="bi-donut-label"><strong>{formatPercent(k.collection_rate)}</strong><span>collected</span></div></div>
          : <p className="bi-empty">No fees billed yet.</p>}
      </Visual>

      <Visual title="Monthly collections" subtitle="Payments received per month" className="span-2">
        {data.monthly.length ? <div className="bi-chart"><ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data.monthly} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
            <defs><linearGradient id="biCollections" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--bi-received)" stopOpacity={0.22}/><stop offset="100%" stopColor="var(--bi-received)" stopOpacity={0}/></linearGradient></defs>
            <CartesianGrid vertical={false} stroke="var(--border)"/>
            <XAxis dataKey="label" tick={tick} axisLine={false} tickLine={false}/>
            <YAxis tick={tick} axisLine={false} tickLine={false} tickFormatter={formatCompactINR} width={64}/>
            <Tooltip formatter={money} />
            <Area type="monotone" dataKey="amount" name="Collected" stroke="var(--bi-received)" strokeWidth={2} fill="url(#biCollections)" dot={{ r: 4, fill: 'var(--bi-received)', stroke: 'var(--bi-gap)', strokeWidth: 2 }}/>
          </AreaChart></ResponsiveContainer></div> : <p className="bi-empty">No payments in this view yet.</p>}
      </Visual>

      <Visual title="Payment methods" subtitle="Amount collected by method">
        {data.methods.length ? <div className="bi-chart"><ResponsiveContainer width="100%" height="100%">
          <BarChart data={data.methods} layout="vertical" margin={{ left: 4, right: 16 }}>
            <XAxis type="number" hide/><YAxis type="category" dataKey="label" width={96} tick={tick} axisLine={false} tickLine={false}/>
            <Tooltip formatter={money} cursor={{ fill: 'var(--surface-subtle)' }}/>
            <Bar dataKey="amount" name="Collected" fill="var(--bi-received)" radius={[0, 4, 4, 0]} barSize={14}/>
          </BarChart></ResponsiveContainer></div> : <p className="bi-empty">No payments yet.</p>}
      </Visual>

      <Visual title="Batch performance" subtitle="Average score and pass rate (%)" className="span-2">
        {perfRows.length ? <div className="bi-chart perf"><ResponsiveContainer width="100%" height="100%">
          <BarChart data={perfRows} margin={{ top: 8, right: 8, left: -16, bottom: 0 }} barGap={2}>
            <CartesianGrid vertical={false} stroke="var(--border)"/>
            <XAxis dataKey="name" tick={tick} axisLine={false} tickLine={false} interval={0}/>
            <YAxis domain={[0, 100]} tick={tick} axisLine={false} tickLine={false}/>
            <Tooltip formatter={value => `${value}%`} cursor={{ fill: 'var(--surface-subtle)' }}/>
            <Legend iconType="circle" wrapperStyle={{ fontSize: 12 }} formatter={legendText}/>
            <Bar dataKey="average_score" name="Average score" fill="var(--bi-score)" radius={[4, 4, 0, 0]} maxBarSize={28}/>
            <Bar dataKey="pass_rate" name="Pass rate" fill="var(--bi-pass)" radius={[4, 4, 0, 0]} maxBarSize={28}/>
          </BarChart></ResponsiveContainer></div> : <p className="bi-empty">Performance appears once assessments are evaluated.</p>}
      </Visual>

      <Visual title="Highest pending dues" subtitle="Students to follow up">
        {data.top_pending.length ? <ol className="bi-list">{data.top_pending.slice(0, 6).map(row => <li key={`${row.batch}-${row.student}`}>
          <span><strong>{row.name}</strong><small>{row.batch_title}</small></span><em>{formatINR(row.pending)}</em></li>)}</ol>
          : <p className="bi-empty">No pending dues. </p>}
        <Link className="bi-link" to="/finance">Open finance</Link>
      </Visual>
    </div>

    <section className="bi-visual">
      <header><h3>Batch matrix</h3><p>Select a row to filter the dashboard</p></header>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Batch matrix"><table className="bi-table"><thead><tr>
        <th scope="col">Batch</th><th scope="col">Course</th><th scope="col">Students</th><th scope="col">Billed</th><th scope="col">Received</th>
        <th scope="col">Pending</th><th scope="col">Collection</th><th scope="col">Avg score</th><th scope="col">Pass rate</th><th scope="col">Certificates</th>
      </tr></thead><tbody>{rows.map(row => <tr key={row.id} className={batch === String(row.id) ? 'selected' : undefined}>
        <td><button type="button" className="bi-row-button" onClick={() => pick(row)} aria-pressed={batch === String(row.id)}>{row.title}</button>{!row.is_active && <small className="muted"> archived</small>}</td>
        <td>{row.course_title}</td><td>{row.students}</td><td>{formatINR(row.billed)}</td>
        <td>{formatINR(row.received)}</td><td className={row.pending ? 'bi-pending-text' : undefined}>{formatINR(row.pending)}</td>
        <td><DataBar value={row.collection_rate}/></td><td><DataBar value={row.average_score} tone="score"/></td>
        <td><DataBar value={row.pass_rate} tone="pass"/></td><td>{row.certificates}</td>
      </tr>)}</tbody>
      {rows.length > 1 && <tfoot><tr><th scope="row">Total</th><td/><td>{k.students}</td><td>{formatINR(k.billed)}</td><td>{formatINR(k.received)}</td>
        <td>{formatINR(k.pending)}</td><td><DataBar value={k.collection_rate}/></td><td><DataBar value={k.average_score} tone="score"/></td><td><DataBar value={k.pass_rate} tone="pass"/></td><td>{k.certificates}</td></tr></tfoot>}
      </table></div>
    </section>
  </div>;
}
