import { KeyRound, Mail, Shield, UserRound } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Logo } from '../components/Shell'
import { Badge, Button, ErrorState, Field, Select } from '../components/ui'
import { api } from '../lib/api'
import { useApp } from '../lib/store'

function Frame({ title, subtitle, children, side }: { title: string; subtitle: string; children: ReactNode; side?: ReactNode }) {
  return (
    <div className="min-h-full flex flex-col items-center justify-center p-6 grid-bg">
      <Link to="/" className="flex items-center gap-2.5 mb-6"><Logo size={34} /><div className="font-semibold tracking-[0.18em]">OMNIS <span className="text-cyan">X</span></div></Link>
      <div className="grid lg:grid-cols-[420px_340px] gap-4 w-full max-w-[780px] justify-center">
        <div className="panel p-6"><h1 className="text-[20px] font-semibold">{title}</h1><p className="text-muted text-[13px] mt-1 mb-5">{subtitle}</p>{children}</div>
        {side}
      </div>
    </div>
  )
}

function DemoAccounts({ portal, onPick }: { portal: 'official' | 'citizen'; onPick: (email: string, pw: string) => void }) {
  const [d, setD] = useState<any>(null)
  useEffect(() => { api.get('/auth/demo-accounts').then(setD).catch(() => {}) }, [])
  if (!d?.enabled) return null
  const rows = d.accounts.filter((a: any) => a.portal === portal)
  return (
    <div className="panel p-4 border-amber/30 h-fit">
      <div className="flex items-center gap-2 mb-1"><Badge tone="amber">DEMO ACCOUNTS</Badge></div>
      <p className="text-2xs text-faint mb-2">Local evaluation only. Password <span className="mono text-amber">{d.password}</span>, two-factor skipped for demo accounts. Disable with OMNIS_DEMO_ACCOUNTS=0.</p>
      {rows.map((a: any) => (
        <button key={a.email} onClick={() => onPick(a.email, d.password)} className="w-full text-left rounded px-2 py-1.5 hover:bg-raised">
          <div className="text-[12.5px]">{a.name}</div><div className="mono text-faint text-[11px]">{a.email} · {a.role}</div>
        </button>
      ))}
    </div>
  )
}

export function Landing() {
  return (
    <div className="min-h-full flex flex-col items-center justify-center p-6 grid-bg text-center">
      <Logo size={70} />
      <h1 className="text-[30px] font-semibold tracking-tight mt-5">OMNIS <span className="text-cyan">X</span></h1>
      <p className="text-muted">Beyond Detection. Beyond Investigation. Into Intelligence.</p>
      <div className="grid md:grid-cols-2 gap-4 mt-10 w-full max-w-3xl text-left">
        <div className="panel p-6">
          <UserRound className="text-cyan" />
          <div className="text-[17px] font-semibold mt-2">Report something suspicious</div>
          <p className="text-muted text-[13px] mt-1">Submit a message, link, screenshot or document. You can stay anonymous, or sign in to track your report and answer an investigator's questions.</p>
          <div className="flex flex-wrap gap-2 mt-4"><Link to="/report"><Button variant="primary">Report anonymously</Button></Link><Link to="/login"><Button>Sign in / create account</Button></Link></div>
        </div>
        <div className="panel p-6">
          <Shield className="text-violet" />
          <div className="text-[17px] font-semibold mt-2">Investigator portal</div>
          <p className="text-muted text-[13px] mt-1">For approved officials. Two-factor authentication required. Access is limited to cases assigned to you or your team.</p>
          <div className="flex flex-wrap gap-2 mt-4"><Link to="/login/official"><Button variant="ai">Official sign-in</Button></Link><Link to="/register/official"><Button variant="ghost">Request an account</Button></Link></div>
        </div>
      </div>
      <Link to="/academy" className="link text-[12.5px] mt-6">What is OMNIS X? Take the 10-minute Academy</Link>
    </div>
  )
}

function ForgotPassword({ email: initialEmail, onBack }: { email: string; onBack: () => void }) {
  const [email, setEmail] = useState(initialEmail)
  const [sent, setSent] = useState(false)
  const [code, setCode] = useState('')
  const [pw, setPw] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const requestCode = async () => {
    setBusy(true); setErr(null); setMsg(null)
    try {
      const r = await api.post('/auth/password-reset/request', { email })
      setSent(true)
      setMsg(r.message || `Reset code sent to ${email}.`)
    } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }

  const confirmReset = async () => {
    setBusy(true); setErr(null); setMsg(null)
    try {
      const r = await api.post('/auth/password-reset/confirm', { email, code, new_password: pw })
      setMsg(r.message || 'Password updated. You can now sign in.')
      setTimeout(onBack, 1200)
    } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }

  return (
    <div className="space-y-3">
      {err && <ErrorState error={err} />}
      {msg && <div className="rounded border border-ok/30 bg-ok/10 px-3 py-2 text-[12.5px] text-ok">{msg}</div>}
      <Field label="Account email"><input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      {!sent ? (
        <Button variant="primary" busy={busy} icon={<Mail size={14} />} className="w-full justify-center" onClick={requestCode}>Send reset code to email</Button>
      ) : (
        <>
          <Field label="6-digit code from email"><input className="input mono tracking-[0.3em]" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} /></Field>
          <Field label="New password" hint="At least 10 characters with upper- and lower-case letters and a digit."><input className="input" type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
          <Button variant="primary" busy={busy} disabled={code.length !== 6 || !pw} className="w-full justify-center" onClick={confirmReset}>Update password</Button>
        </>
      )}
      <button type="button" className="link text-[12px]" onClick={onBack}>Back to sign-in</button>
    </div>
  )
}

export function OfficialLogin() {
  const { refreshMe } = useApp()
  const nav = useNavigate()
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [step, setStep] = useState<any>(null)
  const [forgot, setForgot] = useState(false)
  const [code, setCode] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const done = async () => { await refreshMe(); nav('/') }
  const submit = async (e?: string, p?: string) => {
    setBusy(true); setErr(null)
    try {
      const r = await api.post('/auth/login', { email: e ?? email, password: p ?? pw, portal: 'official' })
      if (r.mfa_required || r.mfa_enroll_required) setStep(r); else await done()
    } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  const verify = async () => {
    setBusy(true); setErr(null)
    try { await api.post('/auth/mfa', { challenge: step.challenge, code }); await done() } catch (x: any) { setErr(x.message) } finally { setBusy(false) }
  }
  return (
    <Frame title="Investigator portal" subtitle="Approved officials only. Two-factor authentication is mandatory." side={<DemoAccounts portal="official" onPick={(e, p) => { setEmail(e); setPw(p); submit(e, p) }} />}>
      {err && <div className="mb-3"><ErrorState error={err} /></div>}
      {forgot ? (
        <ForgotPassword email={email} onBack={() => setForgot(false)} />
      ) : !step ? (
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); submit() }}>
          <Field label="Official email"><input className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Field label="Password"><input className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
          <Button type="submit" variant="primary" busy={busy} icon={<KeyRound size={14} />} className="w-full justify-center">Continue</Button>
          <div className="flex items-center justify-between text-[12px]">
            <button type="button" className="link" onClick={() => setForgot(true)}>Forgot password?</button>
            <Link className="link" to="/register/official">Request access</Link>
          </div>
          <p className="text-2xs text-faint">5 failed attempts lock the account for 15 minutes. Sessions expire after 8 hours.</p>
        </form>
      ) : (
        <div className="space-y-3">
          {step.mfa_enroll_required && <>
            <p className="text-[13px]">Set up two-factor authentication. Scan this code with an authenticator app (Google Authenticator, Microsoft Authenticator, Authy…), then enter the 6-digit code.</p>
            <img src={`/api/auth/mfa/qr?challenge=${encodeURIComponent(step.challenge)}`} alt="Authenticator QR code" className="w-44 h-44 rounded bg-white p-2 mx-auto" onError={(e) => ((e.target as HTMLImageElement).style.display = 'none')} />
            <div className="text-2xs text-faint">Or enter this key manually:</div><div className="mono text-[12px] break-all bg-surface border border-line rounded p-2 select-all">{step.secret}</div>
          </>}
          {step.mfa_required && <p className="text-[13px]">Enter the 6-digit code from your authenticator app.</p>}
          <Field label="Authentication code"><input className="input mono text-[18px] tracking-[0.3em]" inputMode="numeric" maxLength={6} autoFocus value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} /></Field>
          <Button variant="primary" busy={busy} disabled={code.length !== 6} onClick={verify} className="w-full justify-center">Verify & sign in</Button>
          <button className="link text-[12px]" onClick={() => { setStep(null); setCode('') }}>Start over</button>
        </div>
      )}
    </Frame>
  )
}

export function CitizenLogin() {
  const { refreshMe } = useApp()
  const nav = useNavigate()
  const [mode, setMode] = useState<'password' | 'code' | 'forgot'>('password')
  const [email, setEmail] = useState('')
  const [pw, setPw] = useState('')
  const [sent, setSent] = useState<any>(null)
  const [code, setCode] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const run = async (fn: () => Promise<any>) => { setBusy(true); setErr(null); try { await fn() } catch (x: any) { setErr(x.message) } finally { setBusy(false) } }
  const done = async () => { await refreshMe(); nav('/my') }
  return (
    <Frame title="Sign in to report and track" subtitle="Track the status of your reports and reply when an investigator asks for more information." side={<DemoAccounts portal="citizen" onPick={(e, p) => { setEmail(e); setPw(p); setMode('password') }} />}>
      {err && <div className="mb-3"><ErrorState error={err} /></div>}
      {mode === 'forgot' ? (
        <ForgotPassword email={email} onBack={() => setMode('password')} />
      ) : (
        <>
          <div className="flex gap-1 mb-4">{(['password', 'code'] as const).map((m) => <button key={m} onClick={() => setMode(m)} className={`flex-1 rounded border px-2 py-1.5 text-[12.5px] ${mode === m ? 'border-cyan/50 bg-cyan/10' : 'border-line text-muted'}`}>{m === 'password' ? 'Password' : 'Email me a code'}</button>)}</div>
          <Field label="Email"><input className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          {mode === 'password' ? (
            <form className="space-y-3 mt-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await api.post('/auth/login', { email, password: pw, portal: 'citizen' }); await done() }) }}>
              <Field label="Password"><input className="input" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
              <Button type="submit" variant="primary" busy={busy} className="w-full justify-center">Sign in</Button>
              <div><button type="button" className="link text-[12px]" onClick={() => setMode('forgot')}>Forgot password?</button></div>
            </form>
          ) : !sent ? (
            <Button className="mt-3 w-full justify-center" variant="primary" busy={busy} icon={<Mail size={14} />} onClick={() => run(async () => setSent(await api.post('/auth/otp/request', { email })))}>Send me a one-time code</Button>
          ) : (
            <div className="space-y-3 mt-3">
              <p className="text-[12.5px] text-muted">{sent.note}</p>
              <Field label="6-digit code"><input className="input mono tracking-[0.3em]" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))} /></Field>
              <Button variant="primary" busy={busy} disabled={code.length !== 6} className="w-full justify-center" onClick={() => run(async () => { await api.post('/auth/otp/verify', { email, code }); await done() })}>Sign in</Button>
            </div>
          )}
        </>
      )}
      <p className="text-[12.5px] mt-4">New here? <Link className="link" to="/register">Create an account</Link> · or <Link className="link" to="/report">report anonymously</Link> without one.</p>
      <p className="text-[12.5px] mt-1 text-faint">Officials: use the <Link className="link" to="/login/official">investigator portal</Link>.</p>
    </Frame>
  )
}

export function CitizenRegister() {
  const { refreshMe } = useApp()
  const nav = useNavigate()
  const [f, setF] = useState({ display_name: '', email: '', password: '' })
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  return (
    <Frame title="Create a reporter account" subtitle="Optional — you can always report anonymously. An account lets you track reports and answer follow-up questions.">
      {err && <div className="mb-3"><ErrorState error={err} /></div>}
      <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); setBusy(true); setErr(null); try { await api.post('/auth/register', f); await refreshMe(); nav('/my') } catch (x: any) { setErr(x.message) } finally { setBusy(false) } }}>
        <Field label="Name to show investigators (if you allow it)"><input className="input" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></Field>
        <Field label="Email"><input className="input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Password" hint="At least 10 characters with upper- and lower-case letters and a digit."><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
        <Button type="submit" variant="primary" busy={busy} className="w-full justify-center">Create account</Button>
        <p className="text-[12.5px]">Already registered? <Link className="link" to="/login">Sign in</Link></p>
      </form>
    </Frame>
  )
}

export function OfficialRegister() {
  const [f, setF] = useState<any>({ display_name: '', email: '', password: '', requested_role: 'investigator', organisation: '', badge_or_employee_id: '', note: '' })
  const [err, setErr] = useState<string | null>(null)
  const [done, setDone] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  if (done) return <Frame title="Request received" subtitle={done}><Link to="/login/official"><Button variant="primary">Back to sign-in</Button></Link></Frame>
  return (
    <Frame title="Request investigator access" subtitle="Officials cannot sign up themselves: an administrator verifies your identity with your organisation and approves the account.">
      {err && <div className="mb-3"><ErrorState error={err} /></div>}
      <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); setBusy(true); setErr(null); try { setDone((await api.post('/auth/register-official', f)).message) } catch (x: any) { setErr(x.message) } finally { setBusy(false) } }}>
        <Field label="Full name"><input className="input" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></Field>
        <Field label="Official email"><input className="input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Requested role"><Select value={f.requested_role} onChange={(v) => setF({ ...f, requested_role: v })} options={['analyst', 'investigator', 'supervisor', 'auditor'].map((r) => ({ value: r, label: r }))} /></Field>
          <Field label="Badge / employee ID"><input className="input" value={f.badge_or_employee_id} onChange={(e) => setF({ ...f, badge_or_employee_id: e.target.value })} /></Field>
        </div>
        <Field label="Organisation / unit"><input className="input" value={f.organisation} onChange={(e) => setF({ ...f, organisation: e.target.value })} /></Field>
        <Field label="Password" hint="At least 10 characters with upper- and lower-case letters and a digit."><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
        <Button type="submit" variant="ai" busy={busy} className="w-full justify-center">Submit for approval</Button>
      </form>
    </Frame>
  )
}
