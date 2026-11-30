import { useState } from 'react';
import { api, download, errorText } from '../../api/client';
import { Button, ErrorState, Field, Loading, Modal, useToast } from '../../components/ui';
import { useApi } from '../../hooks/useApi';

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

function FileForm({ label, accept, button, submit }) {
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

export function StudentProfileEditor({ student, close, onChange }) {
  const path = `/admin/students/${student.id}/`;
  const [fields, setFields] = useState({ phone: student.phone, mode: student.mode, language: student.language });
  const [password, setPassword] = useState('');
  const [hasPassword, setHasPassword] = useState(student.has_password);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const documents = useApi(`${path}documents/`);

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
    <form onSubmit={event => save(event, () => api.patch(path, fields), 'Student profile updated.')}>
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
