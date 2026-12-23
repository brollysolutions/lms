import { useEffect, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { Link } from 'react-router-dom';
import { Plus, Search, BookOpen, ArrowUpRight, Pencil, Trash2, Mail, Users, CheckCircle2, XCircle, Upload } from 'lucide-react';
import { useApi } from '../../hooks/useApi';
import { api, errorText, allPages } from '../../api/client';
import { PageHeader, Loading, ErrorState, Empty, Modal, Field, Button, ActionButton, Badge, Pagination, useToast, formatDate } from '../../components/ui';

import { CourseBulkUpload, StudentImport, StudentProfileEditor, StudentProfileFields } from './StudentProfiles';

export function StudentPicker({ selected, setSelected, enrolled = [] }) {
  const [students, setStudents] = useState([]); const [search, setSearch] = useState(''); const [error, setError] = useState('');
  useEffect(() => { allPages('/admin/students/').then(setStudents).catch(e => setError(errorText(e))); }, []);
  const already = new Set(enrolled);
  const shown = students.filter(s => s.is_active && `${s.name} ${s.email}`.toLowerCase().includes(search.toLowerCase()));
  const selectable = shown.filter(s => !already.has(s.id)).map(s => s.id);
  const allShownSelected = selectable.length > 0 && selectable.every(id => selected.includes(id));
  const toggleAll = checked => setSelected(checked ? [...new Set([...selected, ...selectable])] : selected.filter(id => !selectable.includes(id)));
  return <div><div className="search-input"><Search size={17}/><input aria-label="Search student emails" placeholder="Search by name or email…" value={search} onChange={e=>setSearch(e.target.value)}/></div>{error && <p className="error-text">{error}</p>}
    {selectable.length > 0 && <div className="picker-bulk"><label className="check-row"><input type="checkbox" checked={allShownSelected} onChange={e => toggleAll(e.target.checked)}/><span><strong>{search ? `Select all ${selectable.length} matching` : `Select all ${selectable.length} students`}</strong></span></label>{selected.length > 0 && <Button variant="ghost" onClick={() => setSelected([])}>Clear selection</Button>}</div>}
    <div className="student-picker">{shown.map(s => { const done = already.has(s.id); return <label key={s.id} className="check-row"><input type="checkbox" disabled={done} checked={done || selected.includes(s.id)} onChange={e => setSelected(e.target.checked ? [...selected,s.id] : selected.filter(id=>id!==s.id))}/><span><strong>{s.name}</strong><small>{s.email}{done ? ' · already enrolled' : ''}</small></span></label>; })}{!students.length && !error && <p className="muted">Add students first. Their accounts are available immediately.</p>}</div><small className="muted">{selected.length} {selected.length===1?'student':'students'} selected</small></div>;
}

function CourseEnrollModal({ course, manager, close, onDone }) {
  const [tab, setTab] = useState('select');
  const [selected, setSelected] = useState([]);
  const enrolled = useApi(`/courses/${course.id}/enrollments/`);
  const enrolledIds = (enrolled.data ?? []).map(row => row.student_id);
  async function enrollSelected() {
    // The API accepts up to 500 students per request.
    for (let index = 0; index < selected.length; index += 500)
      await api.post(`/courses/${course.id}/enrollments/`, { student_ids: selected.slice(index, index + 500) });
  }
  return <Modal title={`Enroll students in ${course.title}`} onClose={close} wide>
    {manager && <div className="enroll-tabs" role="tablist" aria-label="Enrollment method">
      {[['select', 'Select students', Users], ['upload', 'Upload file (CSV / Excel)', Upload]].map(([key, label, Icon]) =>
        <Button key={key} role="tab" aria-selected={tab === key} variant={tab === key ? 'primary' : 'secondary'} onClick={() => setTab(key)}><Icon size={15}/>{label}</Button>)}
    </div>}
    {tab === 'select' ? <>
      <p className="muted">{enrolledIds.length} already enrolled. Use “Select all” to enroll everyone at once, or search to narrow the list first.</p>
      <StudentPicker selected={selected} setSelected={setSelected} enrolled={enrolledIds}/>
      <div className="form-actions"><ActionButton disabled={!selected.length} action={enrollSelected} onDone={() => { onDone(); close(); }}
        success={`${selected.length} ${selected.length === 1 ? 'student' : 'students'} enrolled.`}>Enroll {selected.length || ''} selected {selected.length === 1 ? 'student' : 'students'}</ActionButton></div>
    </> : <CourseBulkUpload course={course} embedded close={close} onDone={() => { enrolled.reload(); onDone(); }}/>}
  </Modal>;
}

export function StudentsPage() {
  const {user}=useAuth();
  const [page,setPage]=useState(1),[search,setSearch]=useState(''),[modal,setModal]=useState(false),[busy,setBusy]=useState(false);
  const [form,setForm]=useState({name:'',email:'',password:''});
  const [importing,setImporting]=useState(false),[editing,setEditing]=useState(null);
  const {data,loading,error,reload}=useApi(`/admin/students/?page=${page}&search=${encodeURIComponent(search)}`);
  const toast=useToast();
  async function grantAccess(event){event.preventDefault();setBusy(true);try{await api.post('/admin/students/',form);setModal(false);setForm({name:'',email:'',password:''});reload();toast('Access granted. The student can now sign in with their email and password.');}catch(e){toast(errorText(e),'error');}finally{setBusy(false);}}
  return <><PageHeader title="Students" description="Approve personal email addresses, then enroll students in a course and batch.">{user.role!=='trainer'&&<><Button variant="secondary" onClick={()=>setImporting(true)}>Import CSV</Button><Button onClick={()=>setModal(true)}><Plus size={17}/>Add student</Button></>}</PageHeader>
    <div className="info-banner"><Users size={22}/><div><strong>Access starts with an email.</strong><p>Students sign in with their registered email and password.</p></div></div>
    <div className="toolbar"><div className="search-input"><Search size={17}/><input aria-label="Search students" placeholder="Search by name or email" value={search} onChange={e=>{setSearch(e.target.value);setPage(1);}}/></div><span className="muted">{data?.count||0} {data?.count===1?'student':'students'}</span></div>
    <section className="panel">{loading?<Loading/>:error?<ErrorState message={error} retry={reload}/>:data.results.length?<><div className="table-wrap" tabIndex={0} role="region" aria-label="Scrollable data table"><table><thead><tr><th scope="col">Student</th><th scope="col">Admission No.</th><th scope="col">Branch</th><th scope="col">Personal email</th><th scope="col">Status</th><th scope="col">Added</th><th scope="col">Access</th></tr></thead><tbody>{data.results.map(s=><tr key={s.id}><td><Link className="person-cell" to={`/students/${s.id}`}><span className="avatar">{s.name[0]}</span>{s.name}</Link></td><td>{s.admission_number||'—'}</td><td>{s.branch_name||'—'}</td><td>{s.email}</td><td><Badge>{s.is_active?'Active':'Inactive'}</Badge></td><td>{formatDate(s.created_at)}</td><td>{user.role!=='trainer'&&<Button variant="ghost" onClick={()=>setEditing(s)}>Edit profile</Button>}<ActionButton variant="secondary" action={()=>api.patch(`/admin/students/${s.id}/`,{is_active:!s.is_active})} onDone={reload}>{s.is_active?'Deactivate':'Reactivate'}</ActionButton></td></tr>)}</tbody></table></div><Pagination data={data} page={page} setPage={setPage}/></>:<Empty title="Add your first student" description="Once added, a student signs in with their email and password."/>}</section>
    {importing&&<StudentImport close={()=>setImporting(false)} onDone={()=>{setImporting(false);setPage(1);reload();}}/>}
    {editing&&<StudentProfileEditor key={editing.id} student={editing} close={()=>setEditing(null)} onChange={reload}/>}
    {modal&&<Modal title="Grant student access" onClose={()=>setModal(false)}><form onSubmit={grantAccess}><Field label="Student name"><input required maxLength={120} value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/></Field><Field label="Personal email"><input required type="email" value={form.email} onChange={e=>setForm({...form,email:e.target.value})}/></Field><Field label="Initial password"><input required type="password" minLength={10} maxLength={128} autoComplete="new-password" value={form.password} onChange={e=>setForm({...form,password:e.target.value})}/></Field><StudentProfileFields values={form} onChange={(name,value)=>setForm({...form,[name]:value})}/><p className="muted">No email will be sent. Enroll this student from Courses or Batches after adding them.</p><Button type="submit" busy={busy}>Grant access</Button></form></Modal>}</>;
}

export function CoursesPage({ topics = false }) {
  const {user}=useAuth(); const manager=['admin','sales'].includes(user.role); const admin=user.role==='admin'; const [trainers,setTrainers]=useState([]), [salesTeam,setSalesTeam]=useState([]);
  useEffect(()=>{if(manager)allPages('/staff/').then(x=>{setTrainers(x.filter(s=>s.role==='trainer'&&s.is_active));setSalesTeam(x.filter(s=>s.role==='sales'&&s.is_active));}).catch(e=>toast(errorText(e),'error'));},[manager]);
  const endpoint = topics?'/topics/':'/courses/'; const [page,setPage]=useState(1); const result=useApi(`${endpoint}?page=${page}`);
  const [modal,setModal]=useState(false), [editing,setEditing]=useState(null), [form,setForm]=useState({}), [busy,setBusy]=useState(false), [courses,setCourses]=useState([]);
  const [enroll,setEnroll]=useState(null), [selected,setSelected]=useState([]); const toast=useToast();
  useEffect(()=>{if(topics) allPages('/courses/').then(setCourses).catch(e=>toast(errorText(e),'error'));},[topics]);
  function open(record=null){setEditing(record);setForm(record?{...record,admission_team:record.admission_team??[]}:{title:'',description:'',course:'',learning_objectives:'',difficulty:'medium',is_active:true,admission_team:[]});setModal(true);}
  async function save(e){e.preventDefault();setBusy(true);try{const body=topics?{title:form.title,description:form.description,course:Number(form.course),learning_objectives:form.learning_objectives,difficulty:form.difficulty}:{title:form.title,description:form.description,is_active:form.is_active,...(manager&&!editing?{trainer:Number(form.trainer)}:{}),...(admin?{admission_team:form.admission_team}:{})};if(editing)await api.patch(`${endpoint}${editing.id}/`,body);else await api.post(endpoint,body);setModal(false);result.reload();toast(`${topics?'Topic':'Course'} saved.`);}catch(e){toast(errorText(e),'error');}finally{setBusy(false);}}
  return <><PageHeader title={topics?'Topics & objectives':'Your courses'} description={topics?'Topics group questions inside a course.':'Courses hold topics, materials, and assignments.'}><Button onClick={()=>open()}><Plus size={17}/> New {topics?'topic':'course'}</Button></PageHeader>
    {result.loading?<Loading/>:result.error?<ErrorState message={result.error} retry={result.reload}/>:result.data.results.length?<><div className="course-grid">{result.data.results.map(c=><section className="panel course-card" key={c.id}><div className="course-top"><div className="course-icon"><BookOpen size={23}/></div><Badge>{topics?c.difficulty:c.is_active?'Active':'Inactive'}</Badge></div><h2>{c.title}</h2><p>{c.description||'No description added.'}</p>{topics?<small className="muted">{c.course_title}</small>:<><div className="course-meta"><span>{c.topic_count} topics</span><span>{c.student_count} enrollments</span></div>{manager&&<small className="muted course-team">Admission Team: {c.admission_team_names?.length?c.admission_team_names.join(', '):'not assigned'}</small>}</>}<div className="course-actions"><Button variant="secondary" onClick={()=>open(c)}><Pencil size={14}/>Edit</Button>{!topics&&<Button variant="ghost" onClick={()=>setEnroll(c)}><Users size={15}/>Enroll students</Button>}{(topics||manager)&&<ActionButton variant="ghost" action={()=>api.delete(`${endpoint}${c.id}/`)} onDone={result.reload} confirm="Delete this record? Records with dependent assessments or materials cannot be deleted." success="Deleted."><Trash2 size={15}/><span className="sr-only">Delete {c.title}</span></ActionButton>}</div>{!topics&&!manager&&<div className="course-links"><Link to={`/materials?course=${c.id}`}>Materials <ArrowUpRight size={13}/></Link></div>}</section>)}</div><Pagination data={result.data} page={page} setPage={setPage}/></>:<section className="panel"><Empty title={`Create your first ${topics?'topic':'course'}`} description="Organise learning materials by course and topic."/></section>}
    {modal&&<Modal title={`${editing?'Edit':'New'} ${topics?'topic':'course'}`} onClose={()=>setModal(false)}><form onSubmit={save}><Field label="Title"><input required maxLength={180} value={form.title} onChange={e=>setForm({...form,title:e.target.value})}/></Field><Field label="Description"><textarea rows={3} value={form.description} onChange={e=>setForm({...form,description:e.target.value})}/></Field>{manager&&!topics&&!editing&&<Field label="Course trainer"><select required value={form.trainer||''} onChange={e=>setForm({...form,trainer:e.target.value})}><option value="">Select trainer</option>{trainers.map(t=><option key={t.id} value={t.id}>{t.name} ({t.email})</option>)}</select></Field>}{topics?<><Field label="Course"><select required value={form.course} onChange={e=>setForm({...form,course:e.target.value})}><option value="">Select a course</option>{courses.map(c=><option key={c.id} value={c.id}>{c.title}</option>)}</select></Field><Field label="Learning objectives"><textarea value={form.learning_objectives} onChange={e=>setForm({...form,learning_objectives:e.target.value})}/></Field><Field label="Difficulty"><select value={form.difficulty} onChange={e=>setForm({...form,difficulty:e.target.value})}>{['easy','medium','hard'].map(x=><option key={x}>{x}</option>)}</select></Field></>:<><label className="check-row"><input type="checkbox" checked={form.is_active} onChange={e=>setForm({...form,is_active:e.target.checked})}/>Active course</label>{admin&&<fieldset className="checklist-field"><legend>Admission Team handling this course</legend>{salesTeam.length?<div className="checklist">{salesTeam.map(m=><label className="check-row" key={m.id}><input type="checkbox" checked={form.admission_team.includes(m.id)} onChange={e=>setForm({...form,admission_team:e.target.checked?[...form.admission_team,m.id]:form.admission_team.filter(id=>id!==m.id)})}/>{m.name}<small className="muted"> · {m.email}</small></label>)}</div>:<p className="muted">Add Admission Team members in Team access first.</p>}</fieldset>}</>}<div className="form-actions"><Button type="submit" busy={busy}>Save {topics?'topic':'course'}</Button></div></form></Modal>}
    {enroll&&<CourseEnrollModal course={enroll} manager={manager} close={()=>setEnroll(null)} onDone={result.reload}/>}
  </>;
}
