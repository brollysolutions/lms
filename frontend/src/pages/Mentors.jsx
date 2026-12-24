import { useState } from 'react';
import { allPages, api, errorText } from '../api/client';
import { Button, Empty, ErrorState, Field, Loading, PageHeader, useToast } from '../components/ui';
import { useApi } from '../hooks/useApi';

export function MentorDashboard() {
  const { data, loading, error, reload } = useApi('/mentor/dashboard/');
  if (loading) return <Loading/>;
  if (error) return <ErrorState message={error} retry={reload}/>;

  return <>
    <PageHeader title="Mentor dashboard"/>
    <section className="panel form-panel">
      <h2>Directly assigned students</h2>
      {data.students.length ? <ul>{data.students.map(student => <li key={student.id}>{student.name}</li>)}</ul> : <Empty title="No directly assigned students"/>}
    </section>
    <section className="panel form-panel">
      <h2>Assigned batches</h2>
      {data.batches.length ? data.batches.map(batch => <details key={batch.id}>
        <summary>{batch.title} &mdash; {batch.course}</summary>
        {batch.students.length ? <ul>{batch.students.map(student => <li key={student.id}>{student.name}</li>)}</ul> : <p>No active students in this batch.</p>}
      </details>) : <Empty title="No assigned batches"/>}
    </section>
  </>;
}

function AssignmentForm({ records, mentors, isBatch, update }) {
  const [selected, setSelected] = useState('');
  const [assigned, setAssigned] = useState([]);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const label = isBatch ? 'Batch' : 'Student';

  function selectRecord(event) {
    const record = records.find(item => String(item.id) === event.target.value);
    setSelected(event.target.value);
    setAssigned(isBatch ? record?.mentors.map(String) ?? [] : record?.mentor ? [String(record.mentor)] : []);
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    try {
      await update(selected, isBatch ? { mentors: assigned.map(Number) } : { mentor: assigned[0] ? Number(assigned[0]) : null });
      toast('Mentor assignment saved.');
    } catch (error) {
      toast(errorText(error), 'error');
    } finally {
      setBusy(false);
    }
  }

  return <form className="panel form-panel" onSubmit={save}>
    <h2>{isBatch ? 'Batch mentors' : 'Individual student mentor'}</h2>
    <Field label={label}><select value={selected} onChange={selectRecord} required disabled={busy}>
      <option value="">Select {label.toLowerCase()}</option>
      {records.map(record => <option key={record.id} value={record.id}>{isBatch ? `${record.title} — ${record.course_title}` : `${record.name} (${record.email})`}</option>)}
    </select></Field>
    {selected && (isBatch ? <fieldset className="question-type-fieldset">
      <legend>Mentors</legend>
      {mentors.map(mentor => <div key={mentor.id}><label>
        <input type="checkbox" checked={assigned.includes(String(mentor.id))} disabled={busy} onChange={event => {
          const id = String(mentor.id);
          setAssigned(current => event.target.checked ? [...current, id] : current.filter(value => value !== id));
        }}/> {mentor.name}
      </label></div>)}
    </fieldset> : <Field label="Mentor"><select value={assigned[0] ?? ''} disabled={busy} onChange={event => setAssigned([event.target.value])}>
      <option value="">No mentor</option>
      {mentors.map(mentor => <option key={mentor.id} value={mentor.id}>{mentor.name}</option>)}
    </select></Field>)}
    <Button type="submit" busy={busy} disabled={!selected}>Save assignment</Button>
  </form>;
}

export function MentorAssignments() {
  const directory = useApi('/mentors/');
  const batches = useApi('/batches/', allPages);
  const students = useApi('/admin/students/', allPages);
  const sources = [directory, batches, students];
  if (sources.some(source => source.loading)) return <Loading/>;
  const failure = sources.find(source => source.error);
  if (failure) return <ErrorState message={failure.error} retry={failure.reload}/>;

  async function update(path, id, payload, setData) {
    const { data } = await api.patch(`${path}${id}/`, payload);
    setData(records => records.map(record => record.id === data.id ? data : record));
  }

  return <>
    <PageHeader title="Mentor assignments"/>
    {!directory.data.length && <p>No active mentors. An admin can create a mentor account under Team access.</p>}
    <div className="form-grid">
      <AssignmentForm records={batches.data} mentors={directory.data} isBatch update={(id, payload) => update('/batches/', id, payload, batches.setData)}/>
      <AssignmentForm records={students.data} mentors={directory.data} update={(id, payload) => update('/admin/students/', id, payload, students.setData)}/>
    </div>
  </>;
}
