import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { AreaChart, Area, BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import { useAuth } from '../context/AuthContext';
import { useApi } from '../hooks/useApi';
import { PageHeader, Loading, ErrorState, Empty } from '../components/ui';
import { MentorDashboard } from './Mentors';
import BusinessDashboard from '../components/BusinessDashboard';

const axisTick = { fontSize: 12, fill: 'var(--muted)' };

export function PerformanceCharts({ data }) {
  return <><div className="chart-grid equal">
    <section className="panel"><div className="panel-heading"><div><h2>Performance over time</h2><p>Average evaluated score</p></div></div>
      {data.trends.length ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><AreaChart data={data.trends} margin={{ top:10, right:20, left:-25, bottom:0 }}><defs><linearGradient id="scoreFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--chart-1)" stopOpacity={0.12}/><stop offset="100%" stopColor="var(--chart-1)" stopOpacity={0}/></linearGradient></defs><CartesianGrid vertical={false} stroke="var(--border)"/><XAxis dataKey="date" tick={axisTick} axisLine={false} tickLine={false}/><YAxis domain={[0,100]} tick={axisTick} axisLine={false} tickLine={false}/><Tooltip/><Area type="monotone" dataKey="score" name="Average score" stroke="var(--chart-1)" strokeWidth={2} fill="url(#scoreFill)" dot={{ r:3, fill:'var(--chart-1)' }}/></AreaChart></ResponsiveContainer></div>
        : <Empty title="No scores yet" description="The trend appears once results are evaluated and released."/>}</section>
      <section className="panel"><div className="panel-heading"><div><h2>Topic scores</h2><p>Average score per topic</p></div></div>
        {data.topic_scores.length ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.topic_scores} layout="vertical" margin={{left:10,right:25}}><XAxis type="number" domain={[0,100]} hide/><YAxis type="category" dataKey="name" width={110} tick={axisTick} axisLine={false} tickLine={false}/><Tooltip cursor={{fill:'var(--surface-subtle)'}}/><Bar dataKey="score" name="Score" fill="var(--chart-1)" radius={[0,3,3,0]} barSize={14}/></BarChart></ResponsiveContainer></div>
          : <Empty title="No topic scores yet" description="Topic averages use evaluated results only."/>}</section>
      <section className="panel"><div className="panel-heading"><div><h2>Score distribution</h2><p>Results in each score band</p></div></div>
        {data.distribution.some(x=>x.count) ? <div className="chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.distribution}><CartesianGrid vertical={false} stroke="var(--border)"/><XAxis dataKey="name" axisLine={false} tickLine={false} tick={axisTick}/><YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={axisTick}/><Tooltip cursor={{fill:'var(--surface-subtle)'}}/><Bar dataKey="count" name="Results" fill="var(--chart-2)" radius={[3,3,0,0]} barSize={36}/></BarChart></ResponsiveContainer></div>
          : <Empty title="No results yet" description="The distribution fills in as results are evaluated."/>}</section></div></>;
}

export default function Dashboard() {
  const { user } = useAuth();
  return user.role === 'mentor' ? <MentorDashboard/> : <LearningDashboard/>;
}

function LearningDashboard() {
  const { user } = useAuth(); const trainer = user.role !== 'student'; const manager = ['admin','sales'].includes(user.role); const admission = user.role==='sales';
  const { data, loading, error, reload } = useApi(trainer ? '/admin/dashboard/' : '/student/dashboard/');
  if (loading) return <Loading/>; if (error) return <ErrorState message={error} retry={reload}/>;
  const m = data.metrics;
  // A 0% average with nothing evaluated reads as failure; show a dash until there is evidence.
  const scored = data.distribution.some(x => x.count);
  const average = scored ? `${m.average_score}%` : '—';
  const stats = trainer
    ? [['Students', m.total_students, `${m.active_students} active`], ['Courses', m.total_courses, `${m.total_topics} topics`], ['Average score', average, 'Evaluated results']]
    : [['Average score', average, 'Released results']];
  const nextSteps = admission ? [
    { to:'/students', title:'Student accounts', detail:'Create accounts and manage student access.', label:'Manage students' },
    { to:'/batches', title:'Batch enrollment', detail:'Create batches and enroll students.', label:'Manage batches' },
    { to:'/courses', title:'Course enrollment', detail:'Grant students access to their courses.', label:'Manage courses' },
  ] : manager ? [
    { to:'/students', title:'Students', detail:'Approve emails and manage access.', label:'Manage students' },
    { to:'/batches', title:'Batches', detail:'Group a course, a trainer, and students.', label:'Manage batches' },
    { to:'/performance', title:'Performance', detail:'Find students who need support.', label:'View performance' },
  ] : trainer ? [
    { to:'/classroom', title:'Class recordings', detail:'Manage videos for your batches.', label:'Open recordings' },
    { to:'/batches', title:'Your batches', detail:'Manage course groups and rosters.', label:'Open batches' },
  ] : [
    { to:'/classroom', title:'My classroom', detail:'Watch recordings from your batches.', label:'Open classroom' },
    { to:'/learning-path', title:'Learning path', detail:'What to practise next, based on your results.', label:'View learning path' },
  ];
  return <>
    <PageHeader title={admission?'Admission Team':`Welcome back, ${user.name.split(' ')[0]}.`} description={admission?'Student accounts, courses, and batch enrollment.':manager ? 'Students, courses, batches, and results across the organisation.' : trainer ? 'Your batches, class recordings, and student performance.' : 'Your classroom, recordings, and learning progress.'}>
      <Link className="btn btn-secondary" to="/performance">Performance</Link>
      {trainer && <Link className="btn btn-primary" to={admission?'/students':manager ? '/team' : '/batches'}>{admission?'Manage students':manager ? 'Manage team' : 'My batches'}</Link>}
    </PageHeader>
    {manager && <BusinessDashboard/>}
    <div className={trainer ? "stats-grid three" : "stats-grid"}>{stats.map(([label,value,note]) => <section className="stat-card" key={label}><span>{label}</span><strong>{value}</strong><small>{note}</small></section>)}</div>
    <section className="next-steps" aria-labelledby="next-steps-title"><div className="section-heading"><h2 id="next-steps-title">Next up</h2></div>
      <div className="next-step-grid">{nextSteps.map(({to,title,detail,label}) => <Link to={to} className="next-step-card" key={to}><h3>{title}</h3><p>{detail}</p><span className="next-step-link">{label}<ArrowRight size={15}/></span></Link>)}</div></section>
    <PerformanceCharts data={data}/>
  </>;
}
