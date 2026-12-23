import { useEffect, useMemo, useState } from 'react';
import { Download, FileSpreadsheet, FileText, Plus, Receipt, Upload } from 'lucide-react';
import { api, allPages, download, errorText } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useApi } from '../hooks/useApi';
import { ActionButton, Badge, Button, Empty, ErrorState, Field, Loading, Modal, PageHeader, useToast } from '../components/ui';
import { FileForm } from './admin/StudentProfiles';
import FinanceDemo from './FinanceDemo';
import { SPREADSHEET_ACCEPT, downloadText, formatINR, formatPercent, templateCsv } from '../utils/files';
import './finance.css';

const METHODS = [['upi', 'UPI'], ['bank', 'Bank transfer'], ['card', 'Card'], ['cash', 'Cash'], ['cheque', 'Cheque'], ['razorpay', 'Razorpay'], ['emi', 'EMI / Loan'], ['other', 'Other']];
const STATUS = { paid: ['Paid', 'positive'], partial: ['Partly paid', 'caution'], unpaid: ['Unpaid', 'negative'], no_fee: ['No fee set', 'neutral'] };
const today = () => new Date().toISOString().slice(0, 10);

export default function Finance() {
  const { user } = useAuth();
  const [section, setSection] = useState('Fee ledger');
  const [batches, setBatches] = useState(null);
  const toast = useToast();
  useEffect(() => { if (user.role !== 'student') allPages('/batches/').then(setBatches).catch(error => toast(errorText(error), 'error')); }, [user.role]);
  if (user.role === 'student') return <FinanceDemo/>;
  const tabs = [['Fee ledger', Receipt], ['Upload sheet', Upload], ['Reports', FileText]];
  return <div className="finance-page">
    <PageHeader title="Finance" description="Batch fees, payments and dues. Uploads and new payments update the admin dashboard and reports immediately."/>
    <nav className="finance-tabs" aria-label="Finance sections">
      {tabs.map(([tab, Icon]) => <Button key={tab} variant={section === tab ? 'primary' : 'secondary'} aria-pressed={section === tab}
        onClick={() => setSection(tab)}><Icon size={16}/>{tab}</Button>)}
    </nav>
    {!batches ? <Loading/> : !batches.length ? <section className="panel"><Empty title="Create a batch first" description="Fees and payments are tracked per batch."/></section>
      : section === 'Fee ledger' ? <FeeLedger batches={batches}/>
      : section === 'Upload sheet' ? <UploadSection batches={batches} openLedger={() => setSection('Fee ledger')}/>
      : <Reports batches={batches}/>}
  </div>;
}

function receipt(payment, batch) {
  downloadText(`${payment.receipt}.txt`, [
    'Digital Brolly — PAYMENT RECEIPT', '', `Receipt: ${payment.receipt}`, `Date: ${payment.paid_on}`,
    `Student: ${payment.student_name}`, `Batch: ${batch.title}`, `Course: ${batch.course_title}`,
    `Amount: ${formatINR(payment.amount)}`, `Method: ${payment.method_label}`, payment.reference ? `Reference: ${payment.reference}` : '',
  ].filter(line => line !== null).join('\r\n'), 'text/plain;charset=utf-8');
}

function FeeLedger({ batches }) {
  const { user } = useAuth();
  const [batchId, setBatchId] = useState(String(batches[0].id));
  const { data, loading, error, reload } = useApi(`/finance/batches/${batchId}/`);
  const [paying, setPaying] = useState(null);
  const [custom, setCustom] = useState(null);
  const [filter, setFilter] = useState('all');
  const toast = useToast();
  async function saveFee(event) {
    event.preventDefault();
    try { await api.patch(`/finance/batches/${batchId}/`, { fee: new FormData(event.currentTarget).get('fee') }); reload(); toast('Batch fee saved.'); }
    catch (e) { toast(errorText(e), 'error'); }
  }
  const students = (data?.students ?? []).filter(row => filter === 'all' || row.status === filter);
  return <>
    <section className="panel finance-panel">
      <div className="finance-toolbar">
        <Field label="Batch"><select value={batchId} onChange={event => setBatchId(event.target.value)}>
          {batches.map(batch => <option key={batch.id} value={batch.id}>{batch.title} — {batch.course_title}{batch.is_active ? '' : ' (archived)'}</option>)}
        </select></Field>
        {data && <form className="finance-inline" onSubmit={saveFee} key={`${batchId}-${data.batch.fee}`}>
          <Field label="Fee per student (INR)"><input name="fee" type="number" min="0" step="0.01" required defaultValue={data.batch.fee || ''}/></Field>
          <Button type="submit" variant="secondary">Save fee</Button>
        </form>}
      </div>
      {loading ? <Loading/> : error ? <ErrorState message={error} retry={reload}/> : <dl className="finance-metrics">
        <div><dt>Students</dt><dd>{data.batch.students}</dd></div>
        <div><dt>Total billed</dt><dd>{formatINR(data.batch.billed)}</dd></div>
        <div><dt>Received</dt><dd className="positive">{formatINR(data.batch.received)}</dd></div>
        <div><dt>Pending</dt><dd className="negative">{formatINR(data.batch.pending)}</dd></div>
        <div><dt>Collection</dt><dd>{formatPercent(data.batch.collection_rate)}</dd></div>
      </dl>}
    </section>
    {data && !loading && <>
      <section className="panel finance-panel">
        <div className="finance-toolbar"><h2>Student balances</h2>
          <div className="finance-tabs">{[['all', 'All'], ['unpaid', 'Unpaid'], ['partial', 'Partly paid'], ['paid', 'Paid']].map(([key, label]) =>
            <Button key={key} variant={filter === key ? 'primary' : 'ghost'} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</Button>)}</div></div>
        {students.length ? <div className="table-wrap" tabIndex={0} role="region" aria-label="Student balances"><table><thead><tr>
          <th scope="col">Student</th><th scope="col">Fee</th><th scope="col">Paid</th><th scope="col">Pending</th><th scope="col">Status</th><th scope="col">Last payment</th><th scope="col">Actions</th>
        </tr></thead><tbody>{students.map(row => <tr key={row.student}>
          <td><strong>{row.name}</strong><br/><small className="muted">{row.admission_number ? `${row.admission_number} · ` : ''}{row.email}</small></td>
          <td>{formatINR(row.fee)}{row.registration_fee > 0 ? <><br/><small className="muted">incl. {formatINR(row.registration_fee)} reg fee</small></> : row.custom_fee && <><br/><small className="muted">Custom fee</small></>}</td>
          <td>{formatINR(row.paid)}</td><td><strong>{formatINR(row.pending)}</strong></td>
          <td><Badge tone={STATUS[row.status][1]}>{STATUS[row.status][0]}</Badge></td>
          <td>{row.last_payment || '—'}</td>
          <td className="finance-actions"><Button variant="secondary" onClick={() => setPaying(row)}><Plus size={14}/>Payment</Button>
            <Button variant="ghost" onClick={() => setCustom(row)}>Custom fee</Button></td>
        </tr>)}</tbody></table></div> : <Empty title="No students here" description="Enroll students in this batch, or change the filter."/>}
      </section>
      <section className="panel finance-panel">
        <h2>Payments</h2>
        {data.payments.length ? <div className="table-wrap" tabIndex={0} role="region" aria-label="Payments"><table><thead><tr>
          <th scope="col">Date</th><th scope="col">Receipt</th><th scope="col">Student</th><th scope="col">Amount</th><th scope="col">Method</th><th scope="col">Reference</th><th scope="col">Paid to</th><th scope="col">Source</th><th scope="col">Actions</th>
        </tr></thead><tbody>{data.payments.map(payment => <tr key={payment.id}>
          <td>{payment.paid_on}</td><td>{payment.receipt}</td><td>{payment.student_name}</td><td><strong>{formatINR(payment.amount)}</strong></td>
          <td>{payment.method_label}</td><td>{payment.reference || '—'}</td><td>{payment.paid_to || '—'}</td><td><Badge tone={payment.source === 'upload' ? 'info' : 'neutral'}>{payment.source === 'upload' ? 'File upload' : 'Manual'}</Badge></td>
          <td className="finance-actions">{payment.screenshot_url && <a className="btn btn-ghost" href={payment.screenshot_url} target="_blank" rel="noreferrer noopener">Screenshot</a>}<Button variant="ghost" onClick={() => receipt(payment, data.batch)}>Receipt</Button>
            {user.role === 'admin' && <ActionButton variant="ghost" confirm="Delete this payment? Balances and reports will change." success="Payment deleted."
              action={() => api.delete(`/finance/payments/${payment.id}/`)} onDone={reload}>Delete</ActionButton>}</td>
        </tr>)}</tbody></table></div> : <p className="muted">No payments recorded for this batch yet.</p>}
      </section>
    </>}
    {paying && <PaymentModal batchId={batchId} student={paying} close={() => setPaying(null)} onDone={() => { setPaying(null); reload(); }}/>}
    {custom && <Modal title={`Custom fee — ${custom.name}`} onClose={() => setCustom(null)}>
      <form onSubmit={async event => {
        event.preventDefault();
        try { await api.post(`/finance/batches/${batchId}/student-fee/`, { student: custom.student, fee: new FormData(event.currentTarget).get('fee') }); setCustom(null); reload(); toast('Fee updated.'); }
        catch (e) { toast(errorText(e), 'error'); }
      }}>
        <p className="muted">Use for discounts or scholarships. Leave empty to use the batch fee.</p>
        <Field label="Fee for this student (INR)"><input name="fee" type="number" min="0" step="0.01" defaultValue={custom.custom_fee ? custom.fee : ''}/></Field>
        <div className="form-actions"><Button type="submit">Save</Button></div>
      </form>
    </Modal>}
  </>;
}

function PaymentModal({ batchId, student, close, onDone }) {
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  async function submit(event) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    try { await api.post('/finance/payments/', { ...fields, batch: Number(batchId), student: student.student }); toast('Payment recorded.'); onDone(); }
    catch (e) { toast(errorText(e), 'error'); } finally { setBusy(false); }
  }
  return <Modal title={`Record payment — ${student.name}`} onClose={close}><form onSubmit={submit}>
    <p className="muted">Pending balance {formatINR(student.pending)}</p>
    <div className="form-grid">
      <Field label="Amount (INR)"><input name="amount" type="number" min="0.01" step="0.01" required defaultValue={student.pending || ''}/></Field>
      <Field label="Payment date"><input name="paid_on" type="date" required defaultValue={today()}/></Field>
      <Field label="Method"><select name="method" defaultValue="upi">{METHODS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
      <Field label="Reference / UTR"><input name="reference" maxLength={80}/></Field>
    </div>
    <Field label="Note"><input name="note" maxLength={200}/></Field>
    <div className="form-actions"><Button type="submit" busy={busy}>Record payment</Button></div>
  </form></Modal>;
}

const ADMISSION_HEADERS = ['Name', 'Email', 'Phone', 'Month', 'Branch', 'Batch', 'Reg Fee', 'Total Amount', 'Paid', 'Pending',
  'Payment Date', 'Payment Mode', 'Paid to', 'Payment Screenshots', 'Admission Number'];

function UploadSection({ batches, openLedger }) {
  const [format, setFormat] = useState('admissions');
  return <>
    <nav className="finance-tabs" aria-label="File format">
      <Button variant={format === 'admissions' ? 'primary' : 'secondary'} aria-pressed={format === 'admissions'} onClick={() => setFormat('admissions')}>Admissions sheet</Button>
      <Button variant={format === 'payments' ? 'primary' : 'secondary'} aria-pressed={format === 'payments'} onClick={() => setFormat('payments')}>Bank / payment statement</Button>
    </nav>
    {format === 'admissions' ? <AdmissionsUpload batches={batches} openLedger={openLedger}/> : <PaymentUpload batches={batches} openLedger={openLedger}/>}
  </>;
}

export function AdmissionsUpload({ batches, openLedger, branch }) {
  const [result, setResult] = useState(null);
  const [failure, setFailure] = useState(null);
  return <section className="panel finance-panel">
    <h2>Upload admissions sheet</h2>
    <p>Upload your admissions sheet as <strong>Excel (.xlsx) or CSV</strong> with these columns:</p>
    <p className="sheet-columns">{ADMISSION_HEADERS.map(header => <code key={header}>{header}</code>)}</p>
    <ul className="sheet-rules">
      <li><strong>New students</strong> get an account and are added to the <strong>Batch</strong> and its course. The Admission Number and phone are saved on the student.</li>
      <li><strong>Branch</strong> is optional{branch ? <> — this upload only uses batches of <strong>{branch.name}</strong></> : <>. Fill it when the same batch name runs at more than one branch</>}.</li>
      <li><strong>Fee</strong> for the batch = Total Amount + Reg Fee.</li>
      <li><strong>Paid</strong> is the total paid so far. Each upload records only the new amount since the last upload, dated by Payment Date (or the 1st of the Month). Re-upload the same sheet every month safely.</li>
      <li><strong>Pending</strong> is checked against Total + Reg Fee − Paid; differences are listed as warnings.</li>
      <li>If any row has an error, nothing is imported and every problem row is listed.</li>
    </ul>
    <Button variant="ghost" onClick={() => templateCsv('admissions-sheet-template.csv', [ADMISSION_HEADERS,
      ['Asha Rao', 'asha@example.com', '+919876543210', 'Jan 2027', branch?.name ?? batches[0]?.branch_name ?? '', batches[0]?.title ?? 'Batch name', '5000', '35000', '15000', '25000',
       today(), 'GPay', 'HDFC account', 'https://drive.google.com/…', 'DB-0001']])}><Download size={15}/>Download template</Button>
    <FileForm label="Admissions sheet (.xlsx or .csv, up to 2 MB)" accept={SPREADSHEET_ACCEPT} button="Upload sheet" submit={async form => {
      setResult(null); setFailure(null);
      if (branch) form.set('branch', branch.id);
      try { const { data } = await api.post('/finance/admissions/upload/', form); setResult(data); }
      catch (error) {
        const errors = error.response?.data?.errors;
        if (Array.isArray(errors)) { setFailure(errors); return; }
        throw error;
      }
    }}/>
    {failure && <div className="sheet-errors" role="alert"><strong>Nothing was imported. Fix these rows and upload again:</strong>
      <ul>{failure.map(message => <li key={message}>{message}</li>)}</ul></div>}
    {result && <div className="info-banner" role="status"><FileSpreadsheet size={22}/><div>
      <strong>{result.rows} rows processed · {result.payments} new payments · {formatINR(result.amount)}</strong>
      <p>{result.students_created} new students · {result.enrolled} added to batches · {result.fees_updated} fees set · {result.unchanged} unchanged. {openLedger && <Button variant="ghost" onClick={openLedger}>Open fee ledger</Button>}</p>
      {result.warnings.length > 0 && <details open><summary>{result.warnings.length} warnings</summary><ul>{result.warnings.map(message => <li key={message}>{message}</li>)}</ul></details>}
    </div></div>}
  </section>;
}

function PaymentUpload({ batches, openLedger }) {
  const [result, setResult] = useState(null);
  return <section className="panel finance-panel">
    <h2>Upload payments</h2>
    <p>Upload a bank statement export, Razorpay settlement or your own sheet as <strong>CSV or Excel (.xlsx)</strong>. Balances, reports and the admin dashboard update as soon as the upload finishes.</p>
    <div className="finance-columns">
      <div><strong>Required columns</strong><p><code>email</code> — student’s login email<br/><code>amount</code> — amount paid in INR</p></div>
      <div><strong>Optional columns</strong><p><code>paid_on</code> or <code>date</code> · <code>method</code> or <code>mode</code> (UPI, NEFT, card, cash…) · <code>reference</code>, <code>transaction_id</code> or <code>utr</code> · <code>batch</code> (title or ID) · <code>fee</code> (custom fee) · <code>note</code></p></div>
    </div>
    <p className="muted">Rows whose reference is already recorded for the batch are skipped, so you can safely re-upload the same statement. If any row has an error, nothing is imported.</p>
    <Button variant="ghost" onClick={() => templateCsv('payments-template.csv', [
      ['email', 'amount', 'paid_on', 'method', 'reference', 'note'],
      ['asha@example.com', '10000', today(), 'UPI', 'UTR123456789', 'First installment']])}><Download size={15}/>Download template</Button>
    <FileForm label="Payments file (.csv or .xlsx, up to 2 MB)" accept={SPREADSHEET_ACCEPT} button="Upload payments" extra={
      <Field label="Batch" hint="Used for rows without a batch column. Students in only one batch are matched automatically.">
        <select name="batch" defaultValue=""><option value="">Match from file</option>
          {batches.map(batch => <option key={batch.id} value={batch.id}>{batch.title} — {batch.course_title}</option>)}</select></Field>}
      submit={async form => {
        if (!form.get('batch')) form.delete('batch');
        setResult(null);
        const { data } = await api.post('/finance/payments/upload/', form);
        setResult(data);
      }}/>
    {result && <div className="info-banner" role="status"><FileSpreadsheet size={22}/><div><strong>{result.created} payments imported · {formatINR(result.amount)}</strong>
      <p>{result.skipped} duplicates skipped{result.fees_updated ? ` · ${result.fees_updated} custom fees updated` : ''}. <Button variant="ghost" onClick={openLedger}>Open fee ledger</Button></p></div></div>}
  </section>;
}

function Reports({ batches }) {
  const catalog = useApi('/finance/reports/catalog/');
  const [kind, setKind] = useState('batch-summary');
  const [filters, setFilters] = useState({ branch: '', course: '', batch: '', date_from: '', date_to: '' });
  const branchList = useApi('/branches/');
  const query = useMemo(() => new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString(), [filters]);
  const preview = useApi(`/finance/reports/${kind}/?${query}`);
  const toast = useToast();
  const courses = [...new Map(batches.map(batch => [batch.course, batch.course_title])).entries()];
  const set = (key, value) => setFilters(current => ({ ...current, [key]: value, ...(['course', 'branch'].includes(key) ? { batch: '' } : {}) }));
  const save = format => download(`/finance/reports/${kind}/?${query}${query ? '&' : ''}format=${format}`, `${kind}.${format}`)
    .catch(error => toast(errorText(error), 'error'));
  return <>
    <section className="panel finance-panel">
      <h2>Report formats</h2>
      <div className="report-picker">{(catalog.data ?? []).map(report => <button type="button" key={report.id}
        className={`report-option ${kind === report.id ? 'active' : ''}`} aria-pressed={kind === report.id} onClick={() => setKind(report.id)}>
        <FileText size={18}/><span>{report.title}</span></button>)}</div>
      <div className="form-grid four">
        {(branchList.data ?? []).length > 0 && <Field label="Branch"><select value={filters.branch} onChange={event => set('branch', event.target.value)}>
          <option value="">All branches</option>{branchList.data.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}<option value="-1">No branch</option></select></Field>}
        <Field label="Course"><select value={filters.course} onChange={event => set('course', event.target.value)}>
          <option value="">All courses</option>{courses.map(([id, title]) => <option key={id} value={id}>{title}</option>)}</select></Field>
        <Field label="Batch"><select value={filters.batch} onChange={event => set('batch', event.target.value)}>
          <option value="">All batches</option>{batches.filter(batch => !filters.course || String(batch.course) === filters.course)
            .filter(batch => !filters.branch || String(batch.branch ?? -1) === filters.branch)
            .map(batch => <option key={batch.id} value={batch.id}>{batch.title}</option>)}</select></Field>
        <Field label="Paid from"><input type="date" value={filters.date_from} onChange={event => set('date_from', event.target.value)}/></Field>
        <Field label="Paid to"><input type="date" value={filters.date_to} onChange={event => set('date_to', event.target.value)}/></Field>
      </div>
      <div className="finance-tabs">
        <Button onClick={() => save('xlsx')}><FileSpreadsheet size={16}/>Excel (.xlsx)</Button>
        <Button variant="secondary" onClick={() => save('csv')}><Download size={16}/>CSV</Button>
        <Button variant="secondary" onClick={() => save('pdf')}><FileText size={16}/>PDF</Button>
      </div>
      {kind === 'gst-summary' && <p className="muted">Assumes every collection includes 18% GST (9% CGST + 9% SGST). Confirm with your accountant before filing.</p>}
    </section>
    <section className="panel finance-panel">
      <h2>{preview.data?.title ?? 'Preview'}</h2>
      {preview.loading ? <Loading/> : preview.error ? <ErrorState message={preview.error} retry={preview.reload}/> : preview.data.rows.length ?
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Report preview"><table><thead><tr>{preview.data.headers.map(header => <th scope="col" key={header}>{header}</th>)}</tr></thead>
          <tbody>{preview.data.rows.slice(0, 200).map((row, index) => <tr key={index} className={row[0] === 'TOTAL' ? 'finance-total' : undefined}>
            {row.map((value, column) => <td key={column}>{typeof value === 'number' && /fee|billed|received|pending|paid|amount|gross|taxable|gst/i.test(preview.data.headers[column]) ? formatINR(value) : String(value ?? '')}</td>)}</tr>)}</tbody></table></div>
        : <Empty title="No data for these filters" description="Record or upload payments, or widen the filters."/>}
      {preview.data?.rows.length > 200 && <p className="muted">Showing the first 200 rows. Download the report for all {preview.data.rows.length} rows.</p>}
    </section>
  </>;
}
