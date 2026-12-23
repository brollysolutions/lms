import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Award, Copy, Download, ExternalLink, Palette, Printer, RotateCcw, Search, ShieldCheck, ShieldX } from 'lucide-react';
import { api, allPages, errorText } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useApi } from '../hooks/useApi';
import { ActionButton, Badge, Button, Empty, ErrorState, Field, Loading, Modal, PageHeader, formatDate, useToast } from '../components/ui';
import { appPath } from '../utils/paths';
import './certificates.css';

const longDate = value => value ? new Date(value).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' }) : '—';
const shortDate = value => new Date(value).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
const imageUrl = number => `${api.defaults.baseURL}/public/certificates/${encodeURIComponent(number)}/image/`;
const pdfUrl = number => `${api.defaults.baseURL}/public/certificates/${encodeURIComponent(number)}/pdf/`;
// Show the link for this deployment, so it also works under a sub-path such as /skillforge/.
const publicLink = number => new URL(appPath(`certificates/${number}`), window.location.origin).href;

function CertificateLinks({ certificate }) {
  const toast = useToast();
  const link = publicLink(certificate.number);
  return <div className="certificate-links">
    <a className="btn btn-secondary" href={link} target="_blank" rel="noreferrer"><ExternalLink size={15}/>View</a>
    <a className="btn btn-secondary" href={pdfUrl(certificate.number)}><Download size={15}/>PDF</a>
    <Button variant="ghost" onClick={() => navigator.clipboard?.writeText(link)
      .then(() => toast('Certificate link copied.'), () => toast(link))}><Copy size={15}/>Copy link</Button>
  </div>;
}

export default function CertificatesPage() {
  const { user } = useAuth();
  return user.role === 'student' ? <StudentCertificates/> : <StaffCertificates/>;
}

function StudentCertificates() {
  const { data, loading, error, reload } = useApi('/certificates/eligibility/');
  const history = useApi('/certificates/');
  const toast = useToast();
  if (loading) return <Loading/>;
  if (error) return <ErrorState message={error} retry={reload}/>;
  const revoked = (history.data ?? []).filter(item => !item.is_valid);
  return <>
    <PageHeader title="My certificates" description="Pass your course exam to unlock your certificate. Each certificate has a public link you can share with employers."/>
    {!data.length && <section className="panel"><Empty title="No courses yet" description="Certificates appear here once you are enrolled in a course."/></section>}
    <div className="certificate-grid">{data.map(item => <section className="panel certificate-card" key={item.course}>
      <div className="certificate-card-top"><span className="certificate-icon"><Award size={22}/></span>
        <Badge tone={item.certificate ? 'positive' : item.eligible ? 'caution' : 'neutral'}>{item.certificate ? 'Issued' : item.eligible ? 'Ready to claim' : 'Exam pending'}</Badge></div>
      <h2>{item.course_title}</h2>
      {item.certificate ? <>
        <p>Certificate <strong>{item.certificate.number}</strong> issued on {longDate(item.certificate.issued_at)}.</p>
        <CertificateLinks certificate={item.certificate}/>
      </> : item.eligible ? <>
        <p>You passed <strong>{item.exam_title}</strong> with {item.score}%. Your certificate is ready.</p>
        <ActionButton action={() => api.post('/certificates/claim/', { course: item.course })} onDone={() => { reload(); history.reload(); }}
          success="Your certificate is ready."><Award size={16}/>Get my certificate</ActionButton>
      </> : <p className="muted">Pass the course exam to unlock this certificate. If you believe you should already have one, contact the Admission Team.</p>}
    </section>)}</div>
    {revoked.length > 0 && <section className="panel"><h2>Revoked certificates</h2>
      {revoked.map(item => <p key={item.id} className="muted">{item.number} · {item.course_title} · revoked {formatDate(item.revoked_at)}</p>)}</section>}
  </>;
}

function IssueCertificate({ close, onDone }) {
  const toast = useToast();
  const [courses, setCourses] = useState([]);
  const [batches, setBatches] = useState([]);
  const [course, setCourse] = useState('');
  const [batch, setBatch] = useState('');
  const [rows, setRows] = useState(null);
  const [selected, setSelected] = useState([]);
  const [filter, setFilter] = useState('ready');
  const [note, setNote] = useState('');
  const [dates, setDates] = useState({ course_start: '', course_end: '' });
  const [result, setResult] = useState(null);
  useEffect(() => {
    Promise.all([allPages('/courses/'), allPages('/batches/')]).then(([c, b]) => { setCourses(c); setBatches(b); })
      .catch(error => toast(errorText(error), 'error'));
  }, []);
  const load = () => {
    setRows(null); setSelected([]);
    if (!course) return;
    api.get('/certificates/candidates/', { params: { course, ...(batch ? { batch } : {}) } })
      .then(({ data }) => setRows(data)).catch(error => { setRows([]); toast(errorText(error), 'error'); });
  };
  useEffect(load, [course, batch]);
  const courseBatches = batches.filter(item => String(item.course) === course);
  const open = (rows ?? []).filter(row => !row.certificate);
  const shown = (rows ?? []).filter(row => filter === 'all' || (filter === 'ready' ? !row.certificate && row.passed : filter === 'pending' ? !row.certificate && !row.passed : row.certificate));
  const selectable = shown.filter(row => !row.certificate).map(row => row.student);
  const allSelected = selectable.length > 0 && selectable.every(id => selected.includes(id));
  const toggleAll = checked => setSelected(checked ? [...new Set([...selected, ...selectable])] : selected.filter(id => !selectable.includes(id)));
  const issuingWithoutExam = (rows ?? []).filter(row => selected.includes(row.student) && !row.passed).length;
  async function issue() {
    const { data } = await api.post('/certificates/bulk/', {
      course: Number(course), ...(batch ? { batch: Number(batch) } : {}), students: selected, note,
      ...(dates.course_start || dates.course_end ? dates : {}),
    });
    setResult(data);
    load();
    onDone();
    return data;
  }
  const counts = { ready: open.filter(row => row.passed).length, pending: open.filter(row => !row.passed).length, issued: (rows ?? []).length - open.length };
  return <Modal title="Issue certificates" onClose={close} wide>
    <div className="form-grid">
      <Field label="Course"><select value={course} onChange={event => { setCourse(event.target.value); setBatch(''); setResult(null); }}>
        <option value="">Select course</option>{courses.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
      </select></Field>
      <Field label="Batch"><select value={batch} disabled={!course} onChange={event => { setBatch(event.target.value); setResult(null); }}>
        <option value="">{course ? 'All students enrolled in the course' : 'Select a course first'}</option>
        {courseBatches.map(item => <option key={item.id} value={item.id}>{item.title}{item.is_active ? '' : ' (archived)'}</option>)}
      </select></Field>
    </div>
    {course && rows === null && <Loading/>}
    {rows && <>
      <div className="issue-filters" role="group" aria-label="Show students">
        {[['ready', `Passed exam (${counts.ready})`], ['pending', `Exam not passed (${counts.pending})`], ['issued', `Already issued (${counts.issued})`], ['all', `All (${rows.length})`]].map(([key, label]) =>
          <Button key={key} variant={filter === key ? 'primary' : 'ghost'} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</Button>)}
      </div>
      {shown.length ? <div className="issue-list">
        {selectable.length > 0 && <label className="check-row issue-all"><input type="checkbox" checked={allSelected} onChange={event => toggleAll(event.target.checked)}/>
          <span><strong>Select all {selectable.length} shown</strong></span></label>}
        {shown.map(row => <label className={`check-row issue-row ${row.certificate ? 'done' : ''}`} key={row.student}>
          <input type="checkbox" disabled={!!row.certificate} checked={!!row.certificate || selected.includes(row.student)}
            onChange={event => setSelected(event.target.checked ? [...selected, row.student] : selected.filter(id => id !== row.student))}/>
          <span className="issue-person"><strong>{row.name}</strong><small>{row.email}{!batch && row.batch_title ? ` · ${row.batch_title}` : ''}</small></span>
          <span className="issue-dates">{row.course_start ? `${shortDate(row.course_start)} – ${shortDate(row.course_end)}` : 'No batch dates'}</span>
          {row.certificate ? <Badge tone="positive">{row.certificate}</Badge>
            : row.passed ? <Badge tone="positive">{`Passed · ${row.score}%`}</Badge> : <Badge tone="caution">Exam not passed</Badge>}
        </label>)}
      </div> : <p className="muted">No students in this view.</p>}
      <details className="issue-options"><summary>Options: note and custom dates</summary>
        <div className="form-grid">
          <Field label="Course from (optional)"><input type="date" value={dates.course_start} onChange={e => setDates({ ...dates, course_start: e.target.value })}/></Field>
          <Field label="Course to (optional)"><input type="date" value={dates.course_end} onChange={e => setDates({ ...dates, course_end: e.target.value })}/></Field>
        </div>
        <p className="muted">Leave the dates empty to use each student’s batch join date and the batch end date.</p>
        <Field label="Reason or note (optional)" hint="For example: approved by admin without exam."><input maxLength={240} value={note} onChange={event => setNote(event.target.value)}/></Field>
      </details>
      {issuingWithoutExam > 0 && <p className="issue-warning">{issuingWithoutExam} selected {issuingWithoutExam === 1 ? 'student has' : 'students have'} not passed the exam. Their certificates will be recorded as issued by staff, under your name.</p>}
      {result && <div className="info-banner" role="status"><Award size={22}/><div><strong>{result.issued.length} certificates issued</strong>
        {result.skipped.length > 0 && <p>{result.skipped.length} skipped because they already have one.</p>}</div></div>}
      <div className="form-actions"><ActionButton disabled={!selected.length} action={issue}
        success={`${selected.length} ${selected.length === 1 ? 'certificate' : 'certificates'} issued.`}>
        <Award size={16}/>Issue {selected.length || ''} {selected.length === 1 ? 'certificate' : 'certificates'}</ActionButton></div>
    </>}
  </Modal>;
}

function StaffCertificates() {
  const { user } = useAuth();
  const [search, setSearch] = useState('');
  const [issuing, setIssuing] = useState(false);
  const [revoking, setRevoking] = useState(null);
  const [reason, setReason] = useState('');
  const [tab, setTab] = useState('issued');
  const { data, loading, error, reload } = useApi(tab === 'issued' ? `/certificates/?search=${encodeURIComponent(search)}` : null);
  return <>
    <PageHeader title="Certificates" description="Students claim certificates after passing the exam. Admin and the Admission Team can also issue one directly.">
      <Button onClick={() => setIssuing(true)}><Award size={16}/>Issue certificate</Button>
    </PageHeader>
    <div className="enroll-tabs" role="tablist" aria-label="Certificate sections">
      {[['issued', 'Issued certificates', Award], ['templates', 'Templates by course', Palette]].map(([key, label, Icon]) =>
        <Button key={key} role="tab" aria-selected={tab === key} variant={tab === key ? 'primary' : 'secondary'} onClick={() => setTab(key)}><Icon size={15}/>{label}</Button>)}
    </div>
    {tab === 'templates' ? <TemplateEditor canEdit={user.role === 'admin'}/> : <>
    <div className="toolbar"><div className="search-input"><Search size={17}/><input aria-label="Search certificates" placeholder="Search by number, student, email or course" value={search} onChange={event => setSearch(event.target.value)}/></div>
      <span className="muted">{data?.length ?? 0} certificates</span></div>
    <section className="panel">{loading ? <Loading/> : error ? <ErrorState message={error} retry={reload}/> : data.length ?
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Certificates"><table><thead><tr>
        <th scope="col">Certificate</th><th scope="col">Student</th><th scope="col">Course</th><th scope="col">Issued as</th><th scope="col">Issued</th><th scope="col">Status</th><th scope="col">Actions</th>
      </tr></thead><tbody>{data.map(item => <tr key={item.id}>
        <td><Link to={`/certificates/${item.number}`} target="_blank" className="certificate-number"><strong>{item.number}</strong></Link></td>
        <td>{item.student_name}<br/><small className="muted">{item.student_email}</small></td>
        <td>{item.course_title}{item.batch_title && <><br/><small className="muted">{item.batch_title}</small></>}{item.course_start && <><br/><small className="muted">{longDate(item.course_start)} – {longDate(item.course_end)}</small></>}</td>
        <td><Badge tone={item.issue_type === 'exam' ? 'positive' : 'info'}>{item.issue_type === 'exam' ? `Passed exam${item.score != null ? ` · ${item.score}%` : ''}` : 'Issued by staff'}</Badge>
          {item.issue_type === 'manual' && <><br/><small className="muted">{item.issued_by_name}{item.note ? ` · ${item.note}` : ''}</small></>}</td>
        <td>{longDate(item.issued_at)}</td>
        <td><Badge tone={item.is_valid ? 'positive' : 'negative'}>{item.is_valid ? 'Valid' : 'Revoked'}</Badge></td>
        <td><CertificateLinks certificate={item}/>{user.role === 'admin' && item.is_valid &&
          <Button variant="ghost" onClick={() => { setRevoking(item); setReason(''); }}>Revoke</Button>}</td>
      </tr>)}</tbody></table></div>
      : <Empty title="No certificates yet" description="Certificates appear here when students claim them or when you issue one."/>}</section>
    </>}
    {issuing && <IssueCertificate close={() => setIssuing(false)} onDone={() => tab === 'issued' && reload()}/>}
    {revoking && <Modal title={`Revoke ${revoking.number}`} onClose={() => setRevoking(null)}>
      <p>The public link will show this certificate as revoked. A new certificate can then be issued for the course.</p>
      <Field label="Reason"><input required maxLength={240} value={reason} onChange={event => setReason(event.target.value)}/></Field>
      <div className="form-actions"><ActionButton disabled={!reason.trim()} action={() => api.post(`/certificates/${revoking.id}/revoke/`, { reason })}
        onDone={() => { setRevoking(null); reload(); }} success="Certificate revoked.">Revoke certificate</ActionButton></div>
    </Modal>}
  </>;
}

const TEXT_FIELDS = [
  ['heading', 'Heading', 40], ['subheading', 'Sub-heading', 60], ['presented_text', 'Presented line', 80],
  ['line1', 'Completion line 1', 120], ['line2', 'Completion line 2', 120], ['signatory', 'Signatory title', 40],
];
const IMAGES = [
  ['logo', 'Logo (replaces the round Brolly mark)'], ['signature', 'Signature'], ['stamp', 'Company stamp / seal'],
  ['background', 'Full background design (optional)'],
];

function TemplateEditor({ canEdit }) {
  const toast = useToast();
  const [courses, setCourses] = useState([]);
  const [key, setKey] = useState('default');
  const [version, setVersion] = useState(0);
  const { data, loading, error, reload } = useApi(`/certificates/templates/${key}/?v=${version}`);
  const [preview, setPreview] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => { allPages('/courses/').then(setCourses).catch(e => toast(errorText(e), 'error')); }, []);
  useEffect(() => {
    let url = '';
    setPreview('');
    api.get(`/certificates/templates/${key}/preview/`, { responseType: 'blob', params: { v: version } })
      .then(({ data: blob }) => { url = URL.createObjectURL(blob); setPreview(url); })
      .catch(e => toast(errorText(e), 'error'));
    return () => url && URL.revokeObjectURL(url);
  }, [key, version]);
  async function save(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    for (const [name] of IMAGES) if (!form.get(name)?.size) form.delete(name);
    for (const name of ['show_seal', 'background_complete']) form.set(name, form.get(name) ? 'true' : 'false');
    setBusy(true);
    try { await api.put(`/certificates/templates/${key}/`, form); toast('Certificate template saved.'); setVersion(v => v + 1); }
    catch (e) { toast(errorText(e), 'error'); } finally { setBusy(false); }
  }
  async function reset() {
    try { await api.delete(`/certificates/templates/${key}/`); toast('This course now uses the default design.'); setVersion(v => v + 1); }
    catch (e) { toast(errorText(e), 'error'); }
  }
  const courseName = courses.find(course => String(course.id) === key)?.title;
  return <div className="template-layout">
    <section className="panel template-form">
      <Field label="Certificate for"><select value={key} onChange={event => setKey(event.target.value)}>
        <option value="default">Default design (all courses)</option>
        {courses.map(course => <option key={course.id} value={course.id}>{course.title}</option>)}
      </select></Field>
      {loading ? <Loading/> : error ? <ErrorState message={error} retry={reload}/> : data && <>
        {key !== 'default' && <p className={`template-note ${data.inherited ? '' : 'custom'}`}>{data.inherited
          ? `${courseName} uses the default design. Save to give it its own certificate.`
          : `${courseName} has its own certificate design.`}</p>}
        {!canEdit && <p className="muted">Only the admin can change certificate templates.</p>}
        <form key={`${key}-${version}-${data.updated_at ?? ''}`} onSubmit={save}>
          <fieldset disabled={!canEdit || busy} className="template-fields">
            {TEXT_FIELDS.map(([name, label, max]) => <Field key={name} label={label}
              hint={name.startsWith('line') ? 'Placeholders: {course}, {start}, {end}, {organization}. Dates come from the student’s batch.' : undefined}>
              <input name={name} maxLength={max} defaultValue={data[name]}/></Field>)}
            <div className="template-colors">
              <Field label="Accent colour"><input type="color" name="accent_color" defaultValue={data.accent_color.toLowerCase()}/></Field>
              <Field label="Text and shapes colour"><input type="color" name="dark_color" defaultValue={data.dark_color.toLowerCase()}/></Field>
            </div>
            <label className="check-row"><input type="checkbox" name="show_seal" defaultChecked={data.show_seal}/>Show the gold star seal</label>
            <h3>Images</h3>
            <p className="muted">PNG or JPEG up to 3 MB. Use transparent PNGs for the signature and stamp.</p>
            {IMAGES.map(([name, label]) => <div className="template-image" key={name}>
              <Field label={`${label}${data[`has_${name}`] ? ' — uploaded' : ''}`}><input type="file" name={name} accept="image/png,image/jpeg"/></Field>
              {data[`has_${name}`] && <label className="check-row"><input type="checkbox" name={`clear_${name}`} value="true"/>Remove</label>}
            </div>)}
            <label className="check-row"><input type="checkbox" name="background_complete" defaultChecked={data.background_complete}/>
              The background already contains the heading, logo, seal, signature and stamp. Only add the name, course lines, date, number and QR code.</label>
            <div className="form-actions">
              {key !== 'default' && !data.inherited && <Button variant="ghost" onClick={reset}><RotateCcw size={15}/>Use default design</Button>}
              <Button type="submit" busy={busy}>Save template</Button>
            </div>
          </fieldset>
        </form>
      </>}
    </section>
    <section className="panel template-preview">
      <h2>Preview</h2>
      <p className="muted">Sample student. Real certificates use the student’s name, batch dates and issue date.</p>
      {preview ? <img src={preview} alt="Certificate template preview"/> : <Loading/>}
    </section>
  </div>;
}

export function PublicCertificate() {
  const { number } = useParams();
  const [state, setState] = useState({ loading: true });
  useEffect(() => {
    document.title = `Certificate ${number} | Digital Brolly`;
    api.get(`/public/certificates/${encodeURIComponent(number)}/`)
      .then(({ data }) => setState({ data }))
      .catch(error => setState({ error: error.response?.status === 404 ? 'We could not find a certificate with this number.' : errorText(error) }));
  }, [number]);
  if (state.loading) return <div className="certificate-public"><Loading/></div>;
  if (state.error) return <div className="certificate-public"><section className="panel"><ShieldX size={32}/><h1>Certificate not found</h1><p>{state.error}</p><p className="muted">Check the certificate number: {number}</p></section></div>;
  const certificate = state.data;
  return <div className="certificate-public">
    <div className={`certificate-status ${certificate.is_valid ? 'valid' : 'revoked'}`} role="status">
      {certificate.is_valid ? <ShieldCheck size={20}/> : <ShieldX size={20}/>}
      {certificate.is_valid ? `Verified certificate issued by ${certificate.organization}` : `This certificate was revoked on ${longDate(certificate.revoked_at)} and is no longer valid.`}
    </div>
    <figure className="certificate-image">
      <img src={imageUrl(certificate.number)} alt={`Certificate ${certificate.number}: ${certificate.student_name} completed ${certificate.course_title}, issued ${longDate(certificate.issued_at)}.`}/>
      <figcaption>Certificate No. <strong>{certificate.number}</strong> · issued {longDate(certificate.issued_at)}</figcaption>
    </figure>
    <div className="certificate-actions">
      <a className="btn btn-primary" href={pdfUrl(certificate.number)}><Download size={16}/>Download PDF</a>
      <Button variant="secondary" onClick={() => window.print()}><Printer size={16}/>Print</Button>
    </div>
  </div>;
}
