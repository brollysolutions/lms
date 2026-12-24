import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus, Users, Layers, ArrowUpRight } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useApi } from '../../hooks/useApi';
import { api, allPages, errorText } from '../../api/client';
import { PageHeader, Loading, ErrorState, Empty, Modal, Field, Button, ActionButton, Badge, Pagination, useToast } from '../../components/ui';
import { StudentPicker } from './Management';
import { FileForm } from './StudentProfiles';
import { SPREADSHEET_ACCEPT, templateCsv } from '../../utils/files';

const UPLOAD_COLUMNS = [
  ['Name', 'Required', 'Asha Rao'],
  ['Email', 'Required — the student’s login email', 'asha@example.com'],
  ['Phone', 'Optional', '+919876543210'],
  ['Month', 'Optional — payment month, dates the payment when Payment Date is empty', 'Jan 2027'],
  ['Batch', 'Optional — leave empty or use this batch’s name', ''],
  ['Reg Fee', 'Optional — added on top of Total Amount', '5000'],
  ['Total Amount', 'Optional — course fee; sets the student’s fee for this batch', '35000'],
  ['Paid', 'Optional — total paid so far; only the increase is recorded', '15000'],
  ['Pending', 'Optional — checked against Total + Reg Fee − Paid', '25000'],
  ['Payment Date', 'Optional', '2027-01-10'],
  ['Payment Mode', 'Optional — UPI, GPay, cash, NEFT…', 'GPay'],
  ['Paid to', 'Optional', 'HDFC account'],
  ['Payment Screenshots', 'Optional — https:// link', ''],
  ['Admission Number', 'Optional', 'DB-0001'],
];

function BatchUpload({ batch, onDone }) {
  const toast = useToast();
  const [result, setResult] = useState(null);
  const [failure, setFailure] = useState(null);
  return <div className="enroll-upload">
    <p>Upload your admissions sheet as <strong>Excel (.xlsx) or CSV</strong>. The first row must hold these column names; only <strong>Name</strong> and <strong>Email</strong> are required, and you can leave out or leave empty any other column.</p>
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Upload columns"><table><thead><tr><th scope="col">Column</th><th scope="col">Rule</th><th scope="col">Example</th></tr></thead>
      <tbody>{UPLOAD_COLUMNS.map(([name, rule, example]) => <tr key={name}><td><strong>{name}</strong></td><td>{rule}</td><td className="muted">{(name === 'Batch' ? batch.title : example) || '—'}</td></tr>)}</tbody></table></div>
    <p className="muted">Every row joins <strong>{batch.title}</strong> and {batch.course_title}. New emails get a student account. Fees and payments are recorded only on rows that fill Total Amount or Paid, and re-uploading the same sheet does not count a payment twice. If any row has an error, nothing is imported.</p>
    <Button variant="ghost" onClick={() => templateCsv(`${batch.title}-admissions-template.csv`, [
      UPLOAD_COLUMNS.map(([name]) => name),
      UPLOAD_COLUMNS.map(([name, , example]) => name === 'Batch' ? batch.title : example)])}>Download template</Button>
    <FileForm label="Admissions sheet (.xlsx or .csv, up to 2 MB)" accept={SPREADSHEET_ACCEPT} button="Upload and enroll" submit={async form => {
      setResult(null); setFailure(null);
      form.set('batch', batch.id);
      form.set('batch_only', '1');
      try {
        const { data } = await api.post('/finance/admissions/upload/', form);
        setResult(data);
        toast(`${data.rows} ${data.rows === 1 ? 'student' : 'students'} uploaded to ${batch.title}.`);
        onDone();
      } catch (error) {
        const errors = error.response?.data?.errors;
        if (Array.isArray(errors)) { setFailure(errors); return; }
        throw error;
      }
    }}/>
    {failure && <div className="sheet-errors" role="alert"><strong>Nothing was imported. Fix these rows and upload again:</strong>
      <ul>{failure.map(message => <li key={message}>{message}</li>)}</ul></div>}
    {result && <div className="info-banner" role="status"><div><strong>Upload complete</strong>
      <p>{result.rows} rows · {result.students_created} new students · {result.enrolled} newly added to the batch · {result.fees_updated} fees set · {result.payments} new payments</p>
      {result.warnings.length > 0 && <details open><summary>{result.warnings.length} warnings</summary><ul>{result.warnings.map(message => <li key={message}>{message}</li>)}</ul></details>}</div></div>}
  </div>;
}

export function CourseChecklist({ courses, selected, onChange }) {
  if (!courses.length) return <p className="muted">Create courses first.</p>;
  const all = courses.length > 0 && courses.every(course => selected.includes(course.id));
  return <div className="checklist">
    <label className="check-row checklist-all"><input type="checkbox" checked={all} onChange={e => onChange(e.target.checked ? courses.map(course => course.id) : [])}/><strong>All courses</strong></label>
    {courses.map(course => <label className="check-row" key={course.id}><input type="checkbox" checked={selected.includes(course.id)}
      onChange={e => onChange(e.target.checked ? [...selected, course.id] : selected.filter(id => id !== course.id))}/>{course.title}</label>)}
  </div>;
}

export function StaffPage(){
  const {user}=useAuth(), toast=useToast(); const admin=user.role==='admin';
  const [page,setPage]=useState(1), [form,setForm]=useState(null), [busy,setBusy]=useState(false), [assigning,setAssigning]=useState(null), [courses,setCourses]=useState([]), [branches,setBranches]=useState([]);
  const result=useApi(`/staff/?page=${page}`);
  useEffect(()=>{if(admin)Promise.all([allPages('/courses/'),api.get('/branches/')]).then(([c,b])=>{setCourses(c);setBranches(b.data.filter(x=>x.is_active));}).catch(e=>toast(errorText(e),'error'));},[admin]);
  async function save(e){e.preventDefault();setBusy(true);try{const {courses:selectedCourses,...body}=form;await api.post('/staff/',{...body,...(form.role==='sales'?{courses:selectedCourses}:{})});setForm(null);result.reload();toast('Staff access granted. No email was sent.');}catch(e){toast(errorText(e),'error');}finally{setBusy(false);}}
  async function saveCourses(){setBusy(true);try{await api.patch(`/staff/${assigning.id}/`,{courses:assigning.courses});setAssigning(null);result.reload();toast('Courses updated.');}catch(e){toast(errorText(e),'error');}finally{setBusy(false);}}
  return <><PageHeader title={admin?'Team access':'Trainers'} description={admin?'Manage staff access. Each Admission Team member handles the courses you assign to them.':'Manage personal email access and view staff details.'}><Button onClick={()=>setForm({name:'',email:'',password:'',role:'trainer',courses:[]})}><Plus size={17}/>Add team member</Button></PageHeader>
    <section className="panel">{result.loading?<Loading/>:result.error?<ErrorState message={result.error} retry={result.reload}/>:<>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Team members"><table><thead><tr><th scope="col">Name</th><th scope="col">Email</th><th scope="col">Role</th>{admin&&<th scope="col">Branch</th>}{admin&&<th scope="col">Courses handled</th>}<th scope="col">Status</th><th scope="col">Access</th></tr></thead>
        <tbody>{result.data.results.map(t=><tr key={t.id}><td>{t.name}</td><td>{t.email}</td><td><Badge>{t.role==='sales'?'Admission Team':t.role}</Badge></td>
          {admin&&<td>{t.role==='admin'?<span className="muted">All branches</span>:<select aria-label={`Branch for ${t.name}`} value={t.branch||''} onChange={async e=>{try{await api.patch(`/staff/${t.id}/`,{branch:e.target.value?Number(e.target.value):null});result.reload();toast('Branch updated.');}catch(err){toast(errorText(err),'error');}}}><option value="">No branch</option>{branches.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select>}</td>}
          {admin&&<td>{t.role==='sales'?<div className="staff-courses">{t.course_titles.length?t.course_titles.map(title=><span className="chip" key={title}>{title}</span>):<span className="muted">No courses yet</span>}
            <Button variant="ghost" onClick={()=>setAssigning({id:t.id,name:t.name,courses:t.courses})}>Assign courses</Button></div>:<span className="muted">—</span>}</td>}
          <td><Badge>{t.is_active?'Active':'Inactive'}</Badge></td><td>{t.role!=='admin'&&<ActionButton variant="secondary" action={()=>api.patch(`/staff/${t.id}/`,{is_active:!t.is_active})} onDone={result.reload}>{t.is_active?'Deactivate':'Reactivate'}</ActionButton>}</td></tr>)}</tbody></table></div>
      {!result.data.count&&<Empty title="Add your first trainer" description="Then assign their courses and batches."/>}<Pagination data={result.data} page={page} setPage={setPage}/></>}</section>
    {form&&<Modal title="Grant team access" onClose={()=>setForm(null)}><form onSubmit={save}><Field label="Full name"><input required maxLength={120} value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/></Field><Field label="Personal email"><input required type="email" value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></Field><Field label="Initial password"><input required type="password" minLength={10} maxLength={128} autoComplete="new-password" value={form.password} onChange={e=>setForm({...form,password:e.target.value})}/></Field><Field label="Role"><select value={form.role} onChange={e=>setForm({...form,role:e.target.value})}><option value="trainer">Trainer</option>{admin&&<><option value="sales">Admission Team</option><option value="mentor">Mentor</option></>}</select></Field>
      {form.role==='sales'&&<fieldset className="checklist-field"><legend>Courses this person handles</legend><p className="muted">They will only see these courses and their batches, students, payments and certificates.</p><CourseChecklist courses={courses} selected={form.courses} onChange={value=>setForm({...form,courses:value})}/></fieldset>}
      <Button type="submit" busy={busy}>Grant access</Button></form></Modal>}
    {assigning&&<Modal title={`Courses handled by ${assigning.name}`} onClose={()=>setAssigning(null)}><p className="muted">{assigning.name} will only see these courses and their batches, students, payments and certificates. A course can have several Admission Team members.</p>
      <CourseChecklist courses={courses} selected={assigning.courses} onChange={value=>setAssigning({...assigning,courses:value})}/>
      <div className="form-actions"><Button onClick={saveCourses} busy={busy}>Save courses</Button></div></Modal>}
  </>;
}

function Roster({ batch, manager }) {
  const toast = useToast();
  const [rows, setRows] = useState(batch.students);
  async function saveDate(studentId, value) {
    try {
      const { data } = await api.patch(`/batches/${batch.id}/members/${studentId}/`, { joined_on: value });
      setRows(current => current.map(row => row.student_id === data.student_id ? { ...row, joined_on: data.joined_on } : row));
      toast('Join date saved.');
    } catch (e) { toast(errorText(e), 'error'); }
  }
  if (!rows.length) return <p>No students enrolled yet.</p>;
  return <>
    <p className="muted">Certificates show the course duration from each student’s join date to the batch end date.</p>
    <div className="table-wrap" tabIndex={0} role="region" aria-label="Batch roster"><table><thead><tr><th scope="col">Student</th><th scope="col">Joined on</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.student_id}>
        <td><strong>{row.student__name}</strong><br/><small className="muted">{row.student__email}</small></td>
        <td>{manager ? <input type="date" aria-label={`Join date for ${row.student__name}`} defaultValue={row.joined_on}
          onBlur={e => e.target.value && e.target.value !== row.joined_on && saveDate(row.student_id, e.target.value)}/> : row.joined_on}</td>
      </tr>)}</tbody></table></div>
  </>;
}

export function BatchesPage(){
  const {user}=useAuth(),toast=useToast();const manager=['admin','sales'].includes(user.role);
  const [page,setPage]=useState(1),[form,setForm]=useState(null),[busy,setBusy]=useState(false),[courses,setCourses]=useState([]),[trainers,setTrainers]=useState([]),[enroll,setEnroll]=useState(null),[selected,setSelected]=useState([]),[members,setMembers]=useState(null),[joinedOn,setJoinedOn]=useState(''),[branches,setBranches]=useState([]),[enrollMode,setEnrollMode]=useState('pick');
  const result=useApi(`/batches/?page=${page}`);
  useEffect(()=>{Promise.all([allPages('/courses/'),manager?allPages('/staff/'):Promise.resolve([]),api.get('/branches/').then(r=>r.data)]).then(([c,t,b])=>{setCourses(c);setTrainers(t.filter(x=>x.role==='trainer'&&x.is_active));setBranches(b.filter(x=>x.is_active));}).catch(e=>toast(errorText(e),'error'));},[manager]);
  async function save(e){e.preventDefault();setBusy(true);try{await api.post('/batches/',{...form,course:Number(form.course),...(manager?{trainer:Number(form.trainer)}:{}),starts_at:form.starts_at||null,ends_at:form.ends_at||null,branch:form.branch?Number(form.branch):null});setForm(null);result.reload();toast('Batch created. Add its students next.');}catch(e){toast(errorText(e),'error');}finally{setBusy(false);}}
  async function viewMembers(batch){try{const {data}=await api.get(`/batches/${batch.id}/members/`);setMembers({id:batch.id,title:batch.title,students:data});}catch(e){toast(errorText(e),'error');}}
  return <><PageHeader title={manager?'Courses, people & batches':'Your teaching batches'} description="Each batch links one course, a trainer, and enrolled students.">{manager&&<Button onClick={()=>setForm({title:'',course:'',trainer:'',branch:'',starts_at:'',ends_at:''})}><Plus size={17}/>Create batch</Button>}</PageHeader>
    {result.loading?<Loading/>:result.error?<ErrorState message={result.error} retry={result.reload}/>:result.data.count?<><div className="course-grid">{result.data.results.map(b=><section className="panel course-card" key={b.id}><div className="course-top"><div className="course-icon"><Layers size={24}/></div><Badge>{b.is_active?'Active':'Archived'}</Badge></div><h2>{b.title}</h2><p>{b.course_title}</p><small className="muted">Trainer: {b.trainer_name}</small>{manager?<label className="branch-select"><span>Branch</span><select value={b.branch||''} onChange={async e=>{try{await api.patch(`/batches/${b.id}/`,{branch:e.target.value?Number(e.target.value):null});result.reload();toast('Branch updated.');}catch(err){toast(errorText(err),'error');}}}><option value="">No branch</option>{branches.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></label>:b.branch_name&&<small className="muted">Branch: {b.branch_name}</small>}<div className="course-meta"><span>{b.student_count} {b.student_count===1?'student':'students'}</span></div><div className="course-actions">{manager&&<Button variant="secondary" onClick={()=>{setEnroll(b);setSelected([]);setJoinedOn('');setEnrollMode('pick');}} disabled={!b.is_active}><Users size={16}/>Enroll students</Button>}<Button variant="ghost" onClick={()=>viewMembers(b)}>View roster</Button></div><div className="course-links"><Link to={`/performance?batch=${b.id}`}>Results <ArrowUpRight size={14}/></Link></div><ActionButton variant="ghost" action={()=>api.patch(`/batches/${b.id}/`,{is_active:!b.is_active})} onDone={result.reload}>{b.is_active?'Archive batch':'Reactivate batch'}</ActionButton></section>)}</div><Pagination data={result.data} page={page} setPage={setPage}/></>:<section className="panel"><Empty title="No batches yet" description="A batch links a course, a trainer, and students."/></section>}
    {form&&<Modal title="Create batch" onClose={()=>setForm(null)}><form onSubmit={save}><Field label="Batch name"><input required maxLength={180} value={form.title} onChange={e=>setForm({...form,title:e.target.value})}/></Field><Field label="Course"><select required value={form.course} onChange={e=>setForm({...form,course:e.target.value})}><option value="">Select course</option>{courses.filter(c=>c.is_active).map(c=><option key={c.id} value={c.id}>{c.title}</option>)}</select></Field>{manager&&<Field label="Trainer"><select required value={form.trainer} onChange={e=>setForm({...form,trainer:e.target.value})}><option value="">Select trainer</option>{trainers.map(t=><option key={t.id} value={t.id}>{t.name} ({t.email})</option>)}</select></Field>}<Field label="Branch"><select value={form.branch} onChange={e=>setForm({...form,branch:e.target.value})}><option value="">No branch</option>{branches.map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</select></Field><div className="form-grid"><Field label="Starts"><input type="date" value={form.starts_at} onChange={e=>setForm({...form,starts_at:e.target.value})}/></Field><Field label="Ends"><input type="date" value={form.ends_at} onChange={e=>setForm({...form,ends_at:e.target.value})}/></Field></div><Button type="submit" busy={busy}>Create batch</Button></form></Modal>}
    {enroll&&<Modal title={`Enroll in ${enroll.title}`} onClose={()=>setEnroll(null)}>
      <div className="form-actions" role="group" aria-label="Enroll method"><Button variant={enrollMode==='pick'?'primary':'secondary'} aria-pressed={enrollMode==='pick'} onClick={()=>setEnrollMode('pick')}>Select students</Button><Button variant={enrollMode==='upload'?'primary':'secondary'} aria-pressed={enrollMode==='upload'} onClick={()=>setEnrollMode('upload')}>Upload CSV / Excel</Button></div>
      {enrollMode==='upload'?<BatchUpload batch={enroll} onDone={result.reload}/>:<><StudentPicker selected={selected} setSelected={setSelected}/><Field label="Joined on (optional)" hint="The date these students joined. Certificates show the course duration from this date to the batch end date. Leave empty for today."><input type="date" value={joinedOn} onChange={e=>setJoinedOn(e.target.value)}/></Field><ActionButton disabled={!selected.length} action={()=>api.post(`/batches/${enroll.id}/members/`,{student_ids:selected,...(joinedOn?{joined_on:joinedOn}:{})})} onDone={()=>{setEnroll(null);result.reload();}} success="Students enrolled in batch and course.">Enroll selected</ActionButton></>}<p className="muted">New members can open the batch recordings in My classroom.</p></Modal>}
    {members&&<Modal title={`${members.title} — roster`} onClose={()=>setMembers(null)}><Roster batch={members} manager={manager}/></Modal>}
  </>;
}
