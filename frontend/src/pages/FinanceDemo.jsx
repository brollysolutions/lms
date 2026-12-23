import { useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { Button, Field, PageHeader, useToast } from '../components/ui';
import './finance.css';

const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const formatMoney = paise => money.format(paise / 100);
const amountInPaise = value => Math.round(Number(value) * 100);
const demoCourses = [
  { id: 'marketing', name: 'Digital Marketing', fee: 1200000 },
  { id: 'analytics', name: 'Marketing Analytics', fee: 600000 },
  { id: 'bundle', name: 'Digital Marketing + Analytics bundle', fee: 1500000 },
];
const demoStudents = ['Asha Rao', 'Ravi Kumar'];
const initialLedger = [
  { id: 'demo-1', person: 'Asha Rao', kind: 'charge', amount: 1200000, detail: 'Digital Marketing', date: 'Demo opening balance' },
  { id: 'demo-2', person: 'Asha Rao', kind: 'payment', amount: 400000, detail: 'Bank transfer', date: 'Demo opening balance' },
  { id: 'demo-3', person: 'Ravi Kumar', kind: 'charge', amount: 600000, detail: 'Marketing Analytics', date: 'Demo opening balance' },
];
const signs = { charge: 1, payment: -1, credit: -1, refund: 1 };
const discountRates = { DEMO10: 0.1, REFER5: 0.05 };
const balanceFor = (rows, person) => rows.filter(row => row.person === person)
  .reduce((balance, row) => balance + signs[row.kind] * row.amount, 0);
const totalFor = (rows, kind) => rows.filter(row => row.kind === kind)
  .reduce((sum, row) => sum + row.amount, 0);
const newEntry = (person, kind, amount, detail, extra = {}) => ({
  id: crypto.randomUUID(), person, kind, amount, detail, date: new Date().toLocaleString(), ...extra,
});

function download(name, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportRows(name, headers, rows) {
  const csv = [headers, ...rows].map(row => row.map(value => {
    const cell = String(value);
    return '"' + (/^[\s]*[=+@-]/.test(cell) && typeof value === 'string' ? "'" : '') + cell.replaceAll('"', '""') + '"';
  }).join(',')).join('\r\n');
  download(name + '.csv', csv, 'text/csv;charset=utf-8');
}

export default function FinanceDemo() {
  const { user } = useAuth();
  const toast = useToast();
  const staff = user.role !== 'student';
  const key = 'sf-finance-demo-v1:' + user.id;
  const [data, setData] = useState(() => {
    const sample = { courses: demoCourses, ledger: staff ? initialLedger : [], orders: [], audit: [] };
    try {
      return JSON.parse(localStorage.getItem(key)) ?? sample;
    } catch {
      return sample;
    }
  });
  const [section, setSection] = useState(staff ? 'Ledger' : 'Course store');
  const [person, setPerson] = useState(demoStudents[0]);
  const [courseId, setCourseId] = useState(demoCourses[0].id);
  const [code, setCode] = useState('');
  const [installment, setInstallment] = useState(false);
  const [kind, setKind] = useState('payment');
  const { courses, ledger, orders, audit } = data;
  const buyer = staff ? person : 'My demo account';
  const course = courses.find(item => item.id === courseId);
  const normalizedCode = code.trim().toUpperCase();
  const validCode = !normalizedCode || Object.hasOwn(discountRates, normalizedCode);
  const discount = Math.round(course.fee * (validCode ? discountRates[normalizedCode] ?? 0 : 0));
  const orderTotal = course.fee - discount;
  const dueNow = installment ? Math.ceil(orderTotal / 2) : orderTotal;
  const learnerBalance = balanceFor(ledger, buyer);
  const buyerRows = ledger.filter(row => row.person === buyer);
  const tabs = staff ? ['Ledger', 'Course fees', 'Course store', 'My orders', 'Reports'] : ['Course store', 'My orders'];

  function save(patch, message) {
    const updated = { ...data, ...patch, audit: [...audit, { date: new Date().toLocaleString(), message }] };
    try {
      localStorage.setItem(key, JSON.stringify(updated));
      setData(updated);
      toast(message);
    } catch {
      toast('Browser storage is unavailable. The change was not saved.', 'error');
    }
  }

  function postEntry(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const amount = amountInPaise(fields.get('amount'));
    const detail = fields.get('detail').trim();
    if (!Number.isSafeInteger(amount) || amount <= 0 || !detail) {
      toast('Enter a positive amount and a reference or reason.', 'error');
      return;
    }
    const refundable = totalFor(buyerRows, 'payment') - totalFor(buyerRows, 'refund');
    const limit = kind === 'refund' ? refundable : Math.max(learnerBalance, 0);
    if (kind !== 'charge' && amount > limit) {
      toast('The amount exceeds the available balance for this entry.', 'error');
      return;
    }
    save({ ledger: [...ledger, newEntry(buyer, kind, amount, detail)] }, 'Recorded demo ' + kind + '.');
  }

  function updateFee(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const fee = amountInPaise(fields.get('fee'));
    const item = courses.find(entry => entry.id === fields.get('course'));
    if (!Number.isSafeInteger(fee) || fee <= 0 || !item) return;
    save({ courses: courses.map(entry => entry.id === item.id ? { ...entry, fee } : entry) },
      item.name + ' fee changed from ' + formatMoney(item.fee) + ' to ' + formatMoney(fee));
  }

  function checkout(event) {
    event.preventDefault();
    if (!validCode || orders.some(order => order.person === buyer && order.courseId === course.id)) return;
    const order = {
      id: crypto.randomUUID(), person: buyer, courseId: course.id, course: course.name,
      total: orderTotal, paid: dueNow, date: new Date().toLocaleString(),
    };
    const charge = newEntry(buyer, 'charge', order.total, order.course, { orderId: order.id });
    const payment = newEntry(buyer, 'payment', dueNow, 'Simulated Razorpay payment', { orderId: order.id });
    save({ orders: [...orders, order], ledger: [...ledger, charge, payment] }, 'Demo order placed.');
  }

  function payInstallment(order) {
    const remaining = order.total - order.paid;
    if (remaining <= 0) return;
    const payment = newEntry(order.person, 'payment', remaining, 'Simulated final installment', { orderId: order.id });
    save({
      orders: orders.map(entry => entry.id === order.id ? { ...entry, paid: entry.total } : entry),
      ledger: [...ledger, payment],
    }, 'Demo installment paid.');
  }

  function receipt(row) {
    download('demo-receipt-' + row.id + '.txt',
      ['Digital Brolly LMS | DEMO RECEIPT', row.id, row.date, row.person, row.detail, formatMoney(row.amount)].join('\n'),
      'text/plain;charset=utf-8');
  }

  const collected = totalFor(ledger, 'payment');
  const refunded = totalFor(ledger, 'refund');
  const outstanding = demoStudents.reduce((sum, student) => sum + Math.max(0, balanceFor(ledger, student)), 0);
  const sampleGst = total => Math.round(total * 18 / 118);
  const duplicate = orders.some(order => order.person === buyer && order.courseId === course.id);

  return <div className="finance-page">
    <PageHeader title={staff ? 'Finance demo' : 'Course store demo'}
      description="Sample data saved in this browser. Checkout simulates payments and course access." />
    <nav className="finance-tabs" aria-label="Finance sections">
      {tabs.map(tab => <Button key={tab} variant={section === tab ? 'primary' : 'secondary'}
        aria-pressed={section === tab} onClick={() => setSection(tab)}>{tab}</Button>)}
    </nav>

    {staff && ['Ledger', 'Course store', 'My orders'].includes(section) && <Field label="Demo student">
      <select value={person} onChange={event => setPerson(event.target.value)}>
        {demoStudents.map(student => <option key={student}>{student}</option>)}
      </select>
    </Field>}

    {section === 'Ledger' && <>
      <section className="panel finance-panel">
        <h2>Student ledger</h2>
        <p>Outstanding balance <strong>{formatMoney(learnerBalance)}</strong></p>
        <form className="finance-form" onSubmit={postEntry}>
          <Field label="Entry type"><select value={kind} onChange={event => setKind(event.target.value)}>
            <option value="payment">Offline payment or installment</option><option value="charge">Course charge</option>
            <option value="credit">Referral credit or adjustment</option><option value="refund">Refund</option>
          </select></Field>
          <Field label="Amount (INR)"><input name="amount" type="number" min="0.01" step="0.01" required /></Field>
          <Field label="Reference or reason"><input name="detail" maxLength={100} required /></Field>
          <Button type="submit">Record entry</Button>
        </form>
      </section>
      <section className="panel finance-panel">
        <h2>Transactions</h2>
        {buyerRows.length === 0 && <p>No transactions yet.</p>}
        {[...buyerRows].reverse().map(row => <div className="finance-row" key={row.id}>
          <div><strong>{row.kind} · {formatMoney(row.amount)}</strong><div>{row.detail} · {row.date}</div></div>
          {row.kind === 'payment' && <Button variant="secondary" onClick={() => receipt(row)}>Download receipt</Button>}
        </div>)}
      </section>
    </>}

    {section === 'Course fees' && <section className="panel finance-panel">
      <h2>Course fees</h2>
      {courses.map(item => <form className="finance-row" key={item.id + item.fee} onSubmit={updateFee}>
        <input type="hidden" name="course" value={item.id} />
        <Field label={item.name + ' fee (INR)'}>
          <input name="fee" type="number" min="0.01" step="0.01" defaultValue={item.fee / 100} required />
        </Field>
        <Button type="submit" variant="secondary">Save fee</Button>
      </form>)}
    </section>}

    {section === 'Course store' && <section className="panel finance-panel">
      <h2>Course catalogue</h2>
      <div className="finance-catalogue">
        {courses.map(item => <Button key={item.id} variant={courseId === item.id ? 'primary' : 'secondary'}
          aria-pressed={courseId === item.id} onClick={() => setCourseId(item.id)}>
          {item.name} · {formatMoney(item.fee)}
        </Button>)}
      </div>
      <form className="finance-form" onSubmit={checkout}>
        <Field label="Coupon or referral code" hint="Try DEMO10 or REFER5." error={!validCode ? 'Unknown demo code.' : undefined}>
          <input value={code} onChange={event => setCode(event.target.value)} />
        </Field>
        <label className="finance-checkbox"><input type="checkbox" checked={installment}
          onChange={event => setInstallment(event.target.checked)} /> Pay in two installments</label>
        <p>Order total <strong>{formatMoney(orderTotal)}</strong><br />Due now <strong>{formatMoney(dueNow)}</strong></p>
        <Button type="submit" disabled={!validCode || duplicate}>
          {duplicate ? 'Already ordered' : 'Simulate Razorpay payment'}
        </Button>
      </form>
    </section>}

    {section === 'My orders' && <section className="panel finance-panel">
      <h2>Orders for {buyer}</h2>
      {!orders.some(order => order.person === buyer) && <p>Place a demo order in the Course store to see it here.</p>}
      {orders.filter(order => order.person === buyer).map(order => <article className="finance-order" key={order.id}>
        <h3>{order.course}</h3>
        <p>{order.date} · {formatMoney(order.paid)} paid of {formatMoney(order.total)}</p>
        <p>{order.total === order.paid ? 'Demo access granted' : 'Final installment due'}</p>
        <div className="finance-tabs">
          {order.total > order.paid && <Button onClick={() => payInstallment(order)}>Simulate final installment</Button>}
          {ledger.filter(row => row.orderId === order.id && row.kind === 'payment').map((row, index) =>
            <Button key={row.id} variant="secondary" onClick={() => receipt(row)}>Download receipt {index + 1}</Button>)}
        </div>
      </article>)}
    </section>}

    {section === 'Reports' && <>
      <section className="panel finance-panel">
        <h2>Collections and balances</h2>
        <dl className="finance-metrics">
          <div><dt>Net collections</dt><dd>{formatMoney(collected - refunded)}</dd></div>
          <div><dt>Outstanding</dt><dd>{formatMoney(outstanding)}</dd></div>
          <div><dt>Refunds</dt><dd>{formatMoney(refunded)}</dd></div>
        </dl>
        <div className="finance-tabs">
          <Button variant="secondary" onClick={() => exportRows('demo-transactions', ['Date', 'Student', 'Type', 'INR', 'Reference'],
            ledger.map(row => [row.date, row.person, row.kind, row.amount / 100, row.detail]))}>Export transactions</Button>
          <Button variant="secondary" onClick={() => exportRows('demo-balances', ['Student', 'Outstanding INR'],
            demoStudents.map(student => [student, balanceFor(ledger, student) / 100]))}>Export balances</Button>
          <Button variant="secondary" onClick={() => exportRows('demo-store-gst', ['Date', 'Course', 'Total INR', 'Illustrative GST INR'],
            orders.map(order => [order.date, order.course, order.total / 100, sampleGst(order.total) / 100]))}>Export sample GST</Button>
        </div>
        <p>The sample GST export assumes 18% is included in each order total.</p>
      </section>
      <section className="panel finance-panel">
        <h2>Finance activity</h2>
        {!audit.length && <p>No changes recorded yet.</p>}
        {[...audit].reverse().map((entry, index) => <p key={index}>{entry.date} · {entry.message}</p>)}
      </section>
    </>}
  </div>;
}
