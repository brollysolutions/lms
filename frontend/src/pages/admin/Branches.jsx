import { useEffect, useState } from 'react';
import { Building2, Download, FileSpreadsheet, GraduationCap, KeyRound, MapPin, Pencil, Plus, UserRound, Users } from 'lucide-react';
import { allPages, api, download, errorText } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import { useApi } from '../../hooks/useApi';
import { ActionButton, Badge, Button, Empty, ErrorState, Field, Loading, Modal, PageHeader, useToast } from '../../components/ui';
import { SPREADSHEET_ACCEPT, formatINR, formatPercent, templateCsv } from '../../utils/files';
import { AdmissionsUpload } from '../Finance';
import { FileForm } from './StudentProfiles';

const STUDENT_HEADERS = ['Name', 'Email', 'Phone', 'Admission Number', 'Course', 'Batch', 'Joined On', 'Mode', 'Language'];

const blank = { name: '', city: '', address: '', phone: '', head: '', headMode: 'existing', headName: '', headEmail: '', headPassword: '' };

export default function BranchesPage() {
  const { user } = useAuth();
  const admin = user.role === 'admin';
  const toast = useToast();
  const branches = useApi('/branches/');
  const summary = useApi('/finance/dashboard/');
  const [salesTeam, setSalesTeam] = useState([]);
  const [form, setForm] = useState(null);
  const [studentsOf, setStudentsOf] = useState(null);
  const [busy, setBusy] = useState(false);
  const figures = Object.fromEntries((summary.data?.branches ?? []).map(row => [row.id ?? 'none', row]));

  useEffect(() => {
    if (admin) allPages('/staff/').then(rows => setSalesTeam(rows.filter(row => row.role === 'sales' && row.is_active)))
      .catch(error => toast(errorText(error), 'error'));
  }, [admin]); // eslint-disable-line react-hooks/exhaustive-deps

  function edit(branch) {
    setForm({ ...blank, ...branch, head: branch.head ?? '', city: branch.city ?? '', address: branch.address ?? '', phone: branch.phone ?? '' });
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    try {
      const body = { name: form.name, city: form.city, address: form.address, phone: form.phone };
      const saved = form.id ? (await api.patch(`/branches/${form.id}/`, body)).data : (await api.post('/branches/', body)).data;
      let head = form.head === '' ? null : Number(form.head);
      if (form.headMode === 'new') {
        // Create the branch head's sign-in: an Admission Team account at this branch.
        const created = await api.post('/staff/', {
          name: form.headName, email: form.headEmail, password: form.headPassword, role: 'sales', branch: saved.id });
        head = created.data.id;
        setSalesTeam(team => [...team, created.data]);
      }
      if (head !== (saved.head ?? null)) await api.patch(`/branches/${saved.id}/`, { head });
      setForm(null); branches.reload(); summary.reload();
      toast(form.headMode === 'new' ? `Branch saved. ${form.headName} can now sign in with ${form.headEmail}.` : 'Branch saved.');
    } catch (error) { toast(errorText(error), 'error'); } finally { setBusy(false); }
  }

  return <>
    <PageHeader title="Branches" description={admin
      ? 'Your centres. Give each branch a head: they sign in with their own email and password and see only their branch.'
      : 'Your branch: its batches, students, admissions and collections.'}>
      {admin && <Button onClick={() => setForm(blank)}><Plus size={17}/>Add branch</Button>}
    </PageHeader>
    {branches.loading ? <Loading/> : branches.error ? <ErrorState message={branches.error} retry={branches.reload}/> : branches.data.length ?
      <div className="course-grid">{branches.data.map(branch => {
        const row = figures[branch.id] ?? {};
        return <section className="panel course-card branch-card" key={branch.id}>
          <div className="course-top"><div className="course-icon"><Building2 size={23}/></div><Badge>{branch.is_active ? 'Active' : 'Inactive'}</Badge></div>
          <h2>{branch.name}</h2>
          {(branch.city || branch.address) && <p><MapPin size={13}/> {[branch.address, branch.city].filter(Boolean).join(', ')}</p>}
          <p className="branch-head"><UserRound size={13}/> {branch.head_name
            ? <><strong>Branch head:</strong> {branch.head_name} <span className="muted">({branch.head_email})</span></>
            : <span className="muted">No branch head yet</span>}</p>
          <dl className="branch-stats">
            <div><dt>Admission Team</dt><dd>{branch.sales_count}</dd></div>
            <div><dt>Staff</dt><dd>{branch.staff_count}</dd></div>
            <div><dt>Active batches</dt><dd>{branch.batch_count}</dd></div>
            <div><dt>Students</dt><dd>{row.students ?? 0}</dd></div>
            <div><dt>New this month</dt><dd>{row.admissions_this_month ?? 0}</dd></div>
            <div><dt>Received</dt><dd>{formatINR(row.received ?? 0)}</dd></div>
            <div><dt>Pending</dt><dd className="negative">{formatINR(row.pending ?? 0)}</dd></div>
            <div><dt>Collection</dt><dd>{formatPercent(row.collection_rate)}</dd></div>
          </dl>
          {(admin || user.head_of?.some(row => row.id === branch.id)) && <div className="course-actions">
            <Button onClick={() => setStudentsOf(branch)}><GraduationCap size={14}/>Students</Button>
            {admin && <Button variant="secondary" onClick={() => edit(branch)}><Pencil size={14}/>Edit</Button>}
            {admin && <ActionButton variant="ghost" action={() => api.patch(`/branches/${branch.id}/`, { is_active: !branch.is_active })}
              onDone={branches.reload}>{branch.is_active ? 'Deactivate' : 'Reactivate'}</ActionButton>}
          </div>}
        </section>;
      })}</div>
      : <section className="panel"><Empty title={admin ? 'Add your first branch' : 'No branch assigned'}
        description={admin ? 'Then set the branch on each batch, and give the branch a head who signs in to see it.' : 'Ask the admin to make you the head of a branch.'}/></section>}
    {admin && figures.none && <p className="muted"><Users size={14}/> {figures.none.batches} batches have no branch yet. Set it on the Batches page.</p>}
    {studentsOf && <BranchStudents branch={studentsOf} close={() => setStudentsOf(null)} onChange={() => { branches.reload(); summary.reload(); }}/>}
    {form && <Modal title={form.id ? `Edit ${form.name}` : 'Add branch'} onClose={() => setForm(null)}>
      <form onSubmit={save}>
        <Field label="Branch name"><input required maxLength={120} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder="e.g. Ameerpet"/></Field>
        <Field label="City"><input maxLength={80} value={form.city} onChange={e => setForm({ ...form, city: e.target.value })}/></Field>
        <Field label="Address"><input maxLength={240} value={form.address} onChange={e => setForm({ ...form, address: e.target.value })}/></Field>
        <Field label="Phone"><input maxLength={24} value={form.phone} onChange={e => setForm({ ...form, phone: e.target.value })}/></Field>
        <fieldset className="branch-head-fields">
          <legend><KeyRound size={14}/> Branch head login</legend>
          <div className="segmented" role="radiogroup" aria-label="Branch head">
            <label><input type="radio" checked={form.headMode === 'existing'} onChange={() => setForm({ ...form, headMode: 'existing' })}/> Existing team member</label>
            <label><input type="radio" checked={form.headMode === 'new'} onChange={() => setForm({ ...form, headMode: 'new' })}/> Create a new login</label>
          </div>
          {form.headMode === 'existing'
            ? <Field label="Branch head"><select value={form.head} onChange={e => setForm({ ...form, head: e.target.value })}>
                <option value="">No branch head</option>
                {salesTeam.map(member => <option key={member.id} value={member.id}>{member.name} — {member.email}{member.branch_name ? ` (${member.branch_name})` : ''}</option>)}
              </select></Field>
            : <>
                <Field label="Full name"><input required maxLength={120} value={form.headName} onChange={e => setForm({ ...form, headName: e.target.value })}/></Field>
                <Field label="Sign-in email"><input required type="email" value={form.headEmail} onChange={e => setForm({ ...form, headEmail: e.target.value })}/></Field>
                <Field label="Initial password"><input required type="password" minLength={10} maxLength={128} autoComplete="new-password"
                  value={form.headPassword} onChange={e => setForm({ ...form, headPassword: e.target.value })}/></Field>
                <p className="muted">No email is sent. Share the email and password with the branch head yourself; they can change the password after signing in.</p>
              </>}
        </fieldset>
        <div className="form-actions"><Button type="submit" busy={busy}>Save branch</Button></div>
      </form>
    </Modal>}
  </>;
}

function BranchStudents({ branch, close, onChange }) {
  const [tab, setTab] = useState('list');
  const [result, setResult] = useState(null);
  const [failure, setFailure] = useState(null);
  const list = useApi(`/branches/${branch.id}/students/`);
  const batches = useApi('/batches/', allPages);
  const branchBatches = (batches.data ?? []).filter(batch => batch.branch === branch.id && batch.is_active);
  const slug = branch.name.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  const tabs = [['list', 'Students'], ['upload', 'Bulk add students'], ['admissions', 'Admissions sheet']];

  return <Modal title={`${branch.name} — students`} onClose={close}>
    <nav className="finance-tabs" aria-label="Branch students">
      {tabs.map(([key, label]) => <Button key={key} variant={tab === key ? 'primary' : 'secondary'} aria-pressed={tab === key} onClick={() => setTab(key)}>{label}</Button>)}
    </nav>
    {tab === 'list' && <>
      <div className="form-actions">
        <Button variant="secondary" onClick={() => download(`/branches/${branch.id}/students/?format=xlsx`, `${slug}-students.xlsx`)}><Download size={15}/>Excel</Button>
        <Button variant="secondary" onClick={() => download(`/branches/${branch.id}/students/?format=csv`, `${slug}-students.csv`)}><Download size={15}/>CSV</Button>
      </div>
      {list.loading ? <Loading/> : list.error ? <ErrorState message={list.error} retry={list.reload}/> : list.data.rows.length ?
        <div className="table-wrap" tabIndex={0} role="region" aria-label={`${branch.name} students`}><table>
          <thead><tr>{list.data.headers.map(header => <th scope="col" key={header}>{header}</th>)}</tr></thead>
          <tbody>{list.data.rows.map((row, index) => <tr key={`${row[2]}-${row[5]}-${index}`}>{row.map((cell, column) =>
            <td key={column} className={column >= 7 && column <= 9 ? 'num' : undefined}>{cell === null || cell === '' ? '—' : column >= 7 && column <= 9 ? formatINR(cell) : cell}</td>)}</tr>)}</tbody>
        </table></div>
        : <Empty title="No students in this branch yet" description="Use Bulk add students or the Admissions sheet to add them."/>}
    </>}
    {tab === 'upload' && <>
      <p>Upload an <strong>Excel (.xlsx) or CSV</strong> file with these columns. Only <code>Name</code> and <code>Email</code> are required.</p>
      <p className="sheet-columns">{STUDENT_HEADERS.map(header => <code key={header}>{header}</code>)}</p>
      <ul className="sheet-rules">
        <li>Every student in the file is added to <strong>{branch.name}</strong>; existing students move to this branch.</li>
        <li><strong>Batch</strong> must be one of this branch&apos;s batches{branchBatches.length ? `: ${branchBatches.map(batch => batch.title).join(', ')}` : ''}. <strong>Course</strong> alone enrols the student without a batch.</li>
        <li><strong>Joined On</strong> (like 15-01-2027) is the batch join date used on certificates. Mode is online/offline; Language is english/telugu.</li>
        <li>New students sign in with their email once you set a password (add a <code>Password</code> column, or set it in their profile).</li>
        <li>If any row has an error, nothing is imported and every problem row is listed.</li>
      </ul>
      <Button variant="ghost" onClick={() => templateCsv(`${slug}-students-template.csv`, [STUDENT_HEADERS,
        ['Asha Rao', 'asha@example.com', '+919876543210', 'DB-0001', branchBatches[0]?.course_title ?? 'Course name', branchBatches[0]?.title ?? '', '15-01-2027', 'offline', 'english']])}>
        <Download size={15}/>Download template</Button>
      <FileForm label="Students file (.xlsx or .csv, up to 2 MB)" accept={SPREADSHEET_ACCEPT} button={`Add to ${branch.name}`} submit={async form => {
        setResult(null); setFailure(null);
        try {
          const { data } = await api.post(`/branches/${branch.id}/students/upload/`, form);
          setResult(data); list.reload(); onChange();
        } catch (error) {
          const errors = error.response?.data?.errors;
          if (Array.isArray(errors)) { setFailure(errors); return; }
          throw error;
        }
      }}/>
      {failure && <div className="sheet-errors" role="alert"><strong>Nothing was imported. Fix these rows and upload again:</strong>
        <ul>{failure.map(message => <li key={message}>{message}</li>)}</ul></div>}
      {result && <div className="info-banner" role="status"><FileSpreadsheet size={22}/><div>
        <strong>{result.rows} students added to {result.branch}</strong>
        <p>{result.created} new accounts · {result.updated} existing students updated · {result.enrolled} added to batches.</p>
      </div></div>}
    </>}
    {tab === 'admissions' && <AdmissionsUpload batches={branchBatches} branch={branch}/>}
  </Modal>;
}
