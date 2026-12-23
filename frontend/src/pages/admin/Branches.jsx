import { useState } from 'react';
import { Building2, MapPin, Pencil, Plus, Users } from 'lucide-react';
import { api, errorText } from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import { useApi } from '../../hooks/useApi';
import { ActionButton, Badge, Button, Empty, ErrorState, Field, Loading, Modal, PageHeader, useToast } from '../../components/ui';
import { formatINR, formatPercent } from '../../utils/files';

const blank = { name: '', city: '', address: '', phone: '' };

export default function BranchesPage() {
  const { user } = useAuth();
  const admin = user.role === 'admin';
  const toast = useToast();
  const branches = useApi('/branches/');
  const summary = useApi('/finance/dashboard/');
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);
  const figures = Object.fromEntries((summary.data?.branches ?? []).map(row => [row.id ?? 'none', row]));

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    try {
      const body = { name: form.name, city: form.city, address: form.address, phone: form.phone };
      if (form.id) await api.patch(`/branches/${form.id}/`, body); else await api.post('/branches/', body);
      setForm(null); branches.reload(); summary.reload();
      toast('Branch saved.');
    } catch (error) { toast(errorText(error), 'error'); } finally { setBusy(false); }
  }

  return <>
    <PageHeader title="Branches" description="Your centres. Assign batches and staff to a branch to see branch-wise admissions, collections and results.">
      {admin && <Button onClick={() => setForm(blank)}><Plus size={17}/>Add branch</Button>}
    </PageHeader>
    {branches.loading ? <Loading/> : branches.error ? <ErrorState message={branches.error} retry={branches.reload}/> : branches.data.length ?
      <div className="course-grid">{branches.data.map(branch => {
        const row = figures[branch.id] ?? {};
        return <section className="panel course-card branch-card" key={branch.id}>
          <div className="course-top"><div className="course-icon"><Building2 size={23}/></div><Badge>{branch.is_active ? 'Active' : 'Inactive'}</Badge></div>
          <h2>{branch.name}</h2>
          {(branch.city || branch.address) && <p><MapPin size={13}/> {[branch.address, branch.city].filter(Boolean).join(', ')}</p>}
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
          {admin && <div className="course-actions">
            <Button variant="secondary" onClick={() => setForm(branch)}><Pencil size={14}/>Edit</Button>
            <ActionButton variant="ghost" action={() => api.patch(`/branches/${branch.id}/`, { is_active: !branch.is_active })}
              onDone={branches.reload}>{branch.is_active ? 'Deactivate' : 'Reactivate'}</ActionButton>
          </div>}
        </section>;
      })}</div>
      : <section className="panel"><Empty title="Add your first branch" description="Then set the branch on each batch and on your Admission Team and trainers in Team access."/></section>}
    {figures.none && <p className="muted"><Users size={14}/> {figures.none.batches} batches have no branch yet. Set it on the Batches page.</p>}
    {form && <Modal title={form.id ? `Edit ${form.name}` : 'Add branch'} onClose={() => setForm(null)}>
      <form onSubmit={save}>
        <Field label="Branch name"><input required maxLength={120} value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder="e.g. Ameerpet"/></Field>
        <Field label="City"><input maxLength={80} value={form.city} onChange={e => setForm({ ...form, city: e.target.value })}/></Field>
        <Field label="Address"><input maxLength={240} value={form.address} onChange={e => setForm({ ...form, address: e.target.value })}/></Field>
        <Field label="Phone"><input maxLength={24} value={form.phone} onChange={e => setForm({ ...form, phone: e.target.value })}/></Field>
        <div className="form-actions"><Button type="submit" busy={busy}>Save branch</Button></div>
      </form>
    </Modal>}
  </>;
}
