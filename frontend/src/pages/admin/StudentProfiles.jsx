import { useState } from 'react';
import { api, download, errorText } from '../../api/client';
import { Button, ErrorState, Field, Loading, Modal, useToast } from '../../components/ui';
import { useApi } from '../../hooks/useApi';
import { useAuth } from '../../context/AuthContext';
import { SPREADSHEET_ACCEPT, templateCsv } from '../../utils/files';

export function StudentProfileFields({ values, onChange }) {
  return <>
    <Field label="Phone"><input type="tel" maxLength={24} value={values.phone ?? ''} onChange={event => onChange('phone', event.target.value)}/></Field>
    <Field label="Study mode"><select value={values.mode ?? ''} onChange={event => onChange('mode', event.target.value)}>
      <option value="">Select mode</option><option value="online">Online</option><option value="classroom">Classroom</option>
    </select></Field>
    <Field label="Preferred language"><select value={values.language ?? ''} onChange={event => onChange('language', event.target.value)}>
      <option value="">Select language</option><option value="en">English</option><option value="te">Telugu</option>
    </select></Field>
  </>;
}

export function FileForm({ label, accept, button, submit, extra }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function save(event) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setError('');
    try {
      await submit(new FormData(form));
      form.reset();
    } catch (error) {
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  return <form onSubmit={save}>
    {extra}
    <Field label={label}><input required name="file" type="file" accept={accept} disabled={busy}/></Field>
    {error && <p role="alert">{error}</p>}
    <Button type="submit" busy={busy}>{button}</Button>
  </form>;
}

export function StudentImport({ close, onDone }) {
  const toast = useToast();
  return <Modal title="Import students from CSV" onClose={close}>
    <p>Use UTF-8 with name and email headers. Optional columns are phone, mode (online or classroom), and language (en or te).</p>
    <p>After import, open each student's profile to set their initial password.</p>
    <FileForm label="CSV file" accept=".csv,text/csv" button="Import students" submit={async form => {
      const { data } = await api.post('/admin/students/import-csv/', form);
      toast(`Imported ${data.created} ${data.created === 1 ? 'student' : 'students'}.`);
      onDone();
    }}/>
  </Modal>;
}

export function CourseBulkUpload({ course, close, onDone, embedded = false }) {
  const toast = useToast();
  const batches = useApi(`/batches/?course=${course.id}&page_size=100`);
  const [result, setResult] = useState(null);
  const options = (batches.data?.results ?? batches.data ?? []).filter(batch => batch.is_active);
  const Wrapper = embedded ? Embedded : Modal;
  return <Wrapper title={`Bulk add students — ${course.title}`} onClose={close}>
    <p>Upload a CSV or Excel (.xlsx) file with <strong>name</strong> and <strong>email</strong> columns. Optional columns: phone, mode (online or classroom), language (en or te), password and joined_on (the date the student joined the batch).</p>
    <p className="muted">New emails get a student account. Existing students are enrolled without changes. Students without a password column set it later from their profile.</p>
    <Button variant="ghost" onClick={() => templateCsv('bulk-students-template.csv', [
      ['name', 'email', 'phone', 'mode', 'language', 'joined_on'], ['Asha Rao', 'asha@example.com', '+919876543210', 'online', 'en', '2026-08-15']])}>
      Download template
    </Button>
    <FileForm label="Student file (.csv or .xlsx, up to 2 MB)" accept={SPREADSHEET_ACCEPT} button="Upload and enroll" extra={
      <><Field label="Also add to batch (optional)"><select name="batch" defaultValue="">
        <option value="">Course only</option>{options.map(batch => <option key={batch.id} value={batch.id}>{batch.title}</option>)}
      </select></Field>
      <Field label="Joined batch on (optional)" hint="Used for rows without a joined_on value. Certificates show the course duration from this date. Leave empty for today.">
        <input type="date" name="joined_on"/></Field></>} submit={async form => {
      if (!form.get('batch')) form.delete('batch');
      if (!form.get('joined_on')) form.delete('joined_on');
      const { data } = await api.post(`/courses/${course.id}/bulk-enroll/`, form);
      setResult(data);
      toast(`Enrolled ${data.enrolled} ${data.enrolled === 1 ? 'student' : 'students'}.`);
      onDone();
    }}/>
    {result && <div className="info-banner" role="status"><div><strong>Upload complete</strong>
      <p>{result.enrolled} enrolled · {result.created} new accounts · {result.existing} existing students{result.batch ? ` · added to ${result.batch}` : ''}</p></div></div>}
  </Wrapper>;
}

const Embedded = ({ children }) => <div className="enroll-upload">{children}</div>;

export function StudentProfileEditor({ student, close, onChange }) {
  const path = `/admin/students/${student.id}/`;
  const [fields, setFields] = useState({ admission_number: student.admission_number ?? '', phone: student.phone, mode: student.mode, language: student.language });
  const [password, setPassword] = useState('');
  const [hasPassword, setHasPassword] = useState(student.has_password);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const documents = useApi(`${path}documents/`);
  const { user } = useAuth();
  const canSetBranch = user.role === 'admin' || user.head_of?.length > 0;
  const branches = useApi(canSetBranch ? '/branches/' : null);
  const [branch, setBranch] = useState(student.branch ?? '');

  async function save(event, action, success) {
    event.preventDefault();
    setBusy(true);
    try {
      await action();
      onChange();
      toast(success);
    } catch (error) {
      toast(errorText(error), 'error');
    } finally {
      setBusy(false);
    }
  }

  return <Modal title={`Student profile — ${student.name}`} onClose={close}>
    <form onSubmit={event => save(event, () => api.patch(path, { ...fields, ...(canSetBranch && String(branch) !== String(student.branch ?? '') ? { branch: branch === '' ? null : Number(branch) } : {}) }), 'Student profile updated.')}>
      <Field label="Admission number"><input maxLength={40} value={fields.admission_number} onChange={event => setFields(current => ({ ...current, admission_number: event.target.value }))}/></Field>
      {canSetBranch ? <Field label="Branch"><select value={branch} onChange={event => setBranch(event.target.value)}>
        {user.role === 'admin' && <option value="">No branch</option>}
        {(branches.data ?? []).filter(row => row.is_active || row.id === student.branch).map(row => <option key={row.id} value={row.id}>{row.name}</option>)}
      </select></Field> : student.branch_name && <p className="muted">Branch: {student.branch_name}</p>}
      <StudentProfileFields values={fields} onChange={(name, value) => setFields(current => ({ ...current, [name]: value }))}/>
      <Button busy={busy} type="submit">Save profile</Button>
    </form>
    {student.is_active && !hasPassword && <form onSubmit={event => save(event, async () => {
      await api.post(`${path}set-password/`, { password });
      setPassword('');
      setHasPassword(true);
    }, 'Initial password set.')}>
      <Field label="Initial password"><input required type="password" autoComplete="new-password" minLength={10} maxLength={128} value={password} onChange={event => setPassword(event.target.value)}/></Field>
      <Button busy={busy} type="submit">Set initial password</Button>
    </form>}
    <h3>Documents</h3>
    {documents.loading ? <Loading/> : documents.error ? <ErrorState message={documents.error} retry={documents.reload}/> : documents.data.length > 0 && <ul>
      {documents.data.map(document => <li key={document.id}><Button variant="ghost" onClick={() => {
        download(`${path}documents/${document.id}/`, document.name).catch(error => toast(errorText(error), 'error'));
      }}>{document.name}</Button></li>)}
    </ul>}
    <FileForm label="Document (up to 5 MB)" button="Upload document" submit={async form => {
      await api.post(`${path}documents/`, form);
      documents.reload();
      toast('Document uploaded.');
    }}/>
  </Modal>;
}
