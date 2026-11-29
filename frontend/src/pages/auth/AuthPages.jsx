import { useState } from 'react';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { errorText } from '../../api/client';
import { Button, Field } from '../../components/ui';
import { appPath } from '../../utils/paths';

export default function AuthPage() {
  const { user, login } = useAuth(); const navigate = useNavigate();
  const [params] = useSearchParams();
  const admin = params.get('admin') === '1';
  const [password, setPassword] = useState('');
  const [email, setEmail] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/dashboard" replace/>;
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('');
    const credentials = {email: email.trim().toLowerCase(), password};
    try { await login(credentials); navigate('/dashboard'); }
    catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  return <div className="auth-page">
    <div className="auth-story">
      <a className="brand" href={appPath()}><img src={appPath('brand/brolly-icon.svg')} width="36" height="36" alt=""/>Digital Brolly LMS</a>
      <div><p className="auth-tagline">Learn. Track. Grow.</p><h1>Class recordings and learning progress in one place.</h1><p>Trainers share class recordings with their batches. Students can watch videos and track their progress.</p>
        {!admin && <ol className="auth-steps"><li>Your trainer or sales team registers your personal email.</li><li>Sign in with your email and password.</li><li>Open your classroom or manage your workspace.</li></ol>}</div>
      <small>Trouble signing in? Ask your trainer to check the email they registered.</small>
    </div>
    <div className="auth-form-wrap"><div className="auth-form"><h2>{admin?'Admin sign-in':'Welcome back.'}</h2><p>{admin?'Use your administrator email and password.':'Sign in with your registered email and password.'}</p>
      <form onSubmit={submit}>
        <Field label="Email address"><input required type="email" autoComplete="email" placeholder="you@example.com" value={email} onChange={e=>setEmail(e.target.value)}/></Field>
        <Field label="Password"><input required type="password" autoComplete="current-password" maxLength={128} value={password} onChange={e=>setPassword(e.target.value)}/></Field>
        {error&&<div className="inline-error" role="alert">{error}</div>}
        <Button busy={busy} type="submit" className="full-width">Open my workspace<ArrowRight size={17}/></Button>
      </form>
      <p className="auth-note">{admin?<Link className="text-link" to="/login">Student and staff sign-in</Link>:<>Keep your registered email private. <Link className="text-link" to="/admin">Admin sign-in</Link></>}</p></div></div>
  </div>;
}
