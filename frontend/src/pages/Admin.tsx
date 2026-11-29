import { useState } from 'react'
import { Badge, Button, ErrorState, Field, Loading, Modal, PageHeader, Panel, Select, StatusBadge, Tabs } from '../components/ui'
import { api } from '../lib/api'
import { when } from '../lib/format'
import { useApi } from '../lib/hooks'
import { useApp } from '../lib/store'

export default function Admin() {
  const { can } = useApp()
  const tabs = [
    ...(can('admin') ? [{ id: 'users', label: 'Users & approvals' }, { id: 'orgs', label: 'Teams & organisations' }] : []),
    ...(can('admin', 'supervisor') ? [{ id: 'access', label: 'Access requests' }] : []),
    ...(can('admin', 'auditor') ? [{ id: 'audit', label: 'Audit log' }] : []),
  ]
  const [tab, setTab] = useState(new URLSearchParams(location.search).get('tab') || tabs[0]?.id)
  return (
    <>
      <PageHeader title="Admin console" purpose="Account approvals, roles, teams, need-to-know access decisions and the security audit log. Every action here is audited." />
      <Tabs value={tab} onChange={setTab} tabs={tabs} />
      {tab === 'users' && <Users />}
      {tab === 'orgs' && <Orgs />}
      {tab === 'access' && <AccessRequests />}
      {tab === 'audit' && <Audit />}
    </>
  )
}

function Users() {
  const { data, error, loading, reload } = useApi<any[]>('/admin/users')
  const { data: orgs } = useApi<any[]>('/orgs')
  const { toast, refreshMe } = useApp()
  const [secret, setSecret] = useState<any>(null)
  const [nu, setNu] = useState<any>(null)
  const [rejecting, setRejecting] = useState<{ id: string; email: string; name: string } | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const [filter, setFilter] = useState<'all' | 'pending' | 'active' | 'rejected' | 'suspended'>('all')
  const teams = (orgs || []).flatMap((o) => o.teams.map((t: any) => ({ value: t.id, label: `${t.name} · ${o.name}` })))
  const act = async (fn: () => Promise<any>, msg: string) => { try { const r = await fn(); toast(msg, 'ok'); reload(); refreshMe(); return r } catch (e: any) { toast(e.message, 'error') } }
  if (loading && !data) return <Loading rows={5} />
  if (error) return <ErrorState error={error} retry={reload} />
  const counts = {
    all: data!.length,
    pending: data!.filter((u) => u.status === 'pending').length,
    active: data!.filter((u) => u.status === 'active').length,
    rejected: data!.filter((u) => u.status === 'rejected').length,
    suspended: data!.filter((u) => u.status === 'suspended').length,
  }
  const rows = filter === 'all' ? data! : data!.filter((u) => u.status === filter)
  return (
    <Panel title="Users" subtitle="Pending officials appear first. Verify identity with their organisation before approving." actions={<div className="flex flex-wrap items-center gap-1.5">
      {(['all', 'pending', 'active', 'rejected', 'suspended'] as const).map((st) => (
        <Button key={st} size="sm" variant={filter === st ? 'primary' : 'ghost'} onClick={() => setFilter(st)}>
          {st} ({counts[st]})
        </Button>
      ))}
      <Button size="sm" variant="primary" onClick={() => setNu({ email: '', display_name: '', role: 'investigator', team_id: teams[0]?.value || '' })}>Create user</Button>
    </div>} bodyClass="p-0">
      <div className="overflow-x-auto"><table className="w-full text-[12.5px]"><thead><tr className="border-b border-line">{['User', 'Role', 'Team', 'Status', '2FA', 'Last sign-in', 'Actions'].map((h) => <th key={h} className="label text-left px-3 py-2">{h}</th>)}</tr></thead>
        <tbody>{rows.map((u) => {
          const isProtected = !!u.protected || u.role === 'admin'
          return (
          <tr key={u.id} className="border-b border-line/50 align-top">
            <td className="px-3 py-2"><div>{u.display_name} {u.is_demo && <Badge tone="amber">demo</Badge>} {isProtected && <Badge tone="cyan">highest</Badge>}</div><div className="mono text-faint text-[11px]">{u.email}</div>{u.requested_note && <div className="text-2xs text-muted mt-0.5">{u.requested_note}</div>}</td>
            <td className="px-3 py-2">{isProtected ? <Badge tone="cyan">admin</Badge> : <Select className="w-32" value={u.role} onChange={(v) => act(() => api.patch(`/admin/users/${u.id}`, { role: v }), 'Role updated')} options={['citizen', 'analyst', 'investigator', 'supervisor', 'auditor'].map((r) => ({ value: r, label: r }))} />}</td>
            <td className="px-3 py-2">{u.role !== 'citizen' && !isProtected && <Select className="w-44" value={u.team_id || ''} onChange={(v) => act(() => api.patch(`/admin/users/${u.id}`, v ? { team_id: v } : { clear_team: true }), 'Team updated')} options={[{ value: '', label: '— none —' }, ...teams]} />}</td>
            <td className="px-3 py-2"><StatusBadge status={u.status === 'active' ? 'resolved' : u.status === 'pending' ? 'open' : 'rejected'} /> <span className="text-2xs">{u.status}{u.locked ? ' · locked' : ''}</span></td>
            <td className="px-3 py-2">{u.role === 'citizen' ? '—' : u.mfa_enabled ? <Badge tone="green">on</Badge> : <Badge tone={u.is_demo ? 'gray' : 'amber'}>{u.is_demo ? 'demo-exempt' : 'not enrolled'}</Badge>}</td>
            <td className="px-3 py-2 mono text-faint">{when(u.last_login)}</td>
            <td className="px-3 py-2">{isProtected ? <span className="text-2xs text-faint">Protected</span> : <div className="flex flex-wrap gap-1">
              {u.status !== 'active' && <Button size="sm" variant="primary" onClick={() => act(() => api.patch(`/admin/users/${u.id}`, { status: 'active' }), 'Approved')}>Approve</Button>}
              {u.status === 'pending' && <Button size="sm" variant="danger" onClick={() => { setRejecting({ id: u.id, email: u.email, name: u.display_name }); setRejectReason('') }}>Reject</Button>}
              {u.status === 'active' && <Button size="sm" variant="danger" onClick={() => act(() => api.patch(`/admin/users/${u.id}`, { status: 'suspended' }), 'Suspended — sessions revoked')}>Suspend</Button>}
              {u.status === 'rejected' && <Button size="sm" variant="ghost" onClick={() => act(() => api.del(`/admin/users/${u.id}`), 'User removed')}>Delete</Button>}
              {u.role !== 'citizen' && u.status === 'active' && <Button size="sm" onClick={() => act(() => api.post(`/admin/users/${u.id}/reset-mfa`), '2FA reset — user re-enrols at next sign-in')}>Reset 2FA</Button>}
              {u.status === 'active' && <Button size="sm" variant="ghost" onClick={async () => { const r = await act(() => api.post(`/admin/users/${u.id}/reset-password`), 'Password reset'); if (r) setSecret({ who: u.email, pw: r.temporary_password }) }}>Reset password</Button>}
            </div>}</td>
          </tr>
        )})}</tbody></table></div>
      <Modal open={!!rejecting} onClose={() => setRejecting(null)} title="Reject investigator request">
        {rejecting && <div className="space-y-3">
          <p className="text-[13px] text-muted">Reject access request for <strong>{rejecting.name}</strong> ({rejecting.email})?</p>
          <Field label="Reason (optional)"><input className="input" placeholder="e.g. Could not verify organisation ID" value={rejectReason} onChange={(e) => setRejectReason(e.target.value)} /></Field>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setRejecting(null)}>Cancel</Button>
            <Button variant="danger" onClick={async () => { const target = rejecting; setRejecting(null); await act(() => api.patch(`/admin/users/${target.id}`, { status: 'rejected', ...(rejectReason.trim() ? { reason: rejectReason.trim() } : {}) }), 'Request rejected') }}>Reject request</Button>
          </div>
        </div>}
      </Modal>
      <Modal open={!!secret} onClose={() => setSecret(null)} title="Temporary password (shown once)">
        <p className="text-[13px] text-muted">For {secret?.who}. Share it through a secure channel; the user should change it after signing in.</p>
        <div className="mono text-[15px] bg-surface border border-cyan/40 rounded p-3 mt-3 select-all">{secret?.pw}</div>
      </Modal>
      <Modal open={!!nu} onClose={() => setNu(null)} title="Create user">
        {nu && <div className="space-y-3">
          <Field label="Name"><input className="input" value={nu.display_name} onChange={(e) => setNu({ ...nu, display_name: e.target.value })} /></Field>
          <Field label="Email"><input className="input" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3"><Field label="Role"><Select value={nu.role} onChange={(v) => setNu({ ...nu, role: v })} options={['analyst', 'investigator', 'supervisor', 'auditor'].map((r) => ({ value: r, label: r }))} /></Field>
            <Field label="Team"><Select value={nu.team_id} onChange={(v) => setNu({ ...nu, team_id: v })} options={[{ value: '', label: '— none —' }, ...teams]} /></Field></div>
          <Button variant="primary" onClick={async () => { const r = await act(() => api.post('/admin/users', { ...nu, team_id: nu.team_id || null }), 'User created'); if (r) { setNu(null); setSecret({ who: r.user.email, pw: r.temporary_password }) } }}>Create</Button>
        </div>}
      </Modal>
    </Panel>
  )
}

function Orgs() {
  const { data, reload } = useApi<any[]>('/orgs')
  const { toast } = useApp()
  const [org, setOrg] = useState('')
  const [team, setTeam] = useState({ name: '', org_id: '' })
  return (
    <div className="grid lg:grid-cols-2 gap-4">
      <Panel title="Organisations & teams">
        {(data || []).map((o) => <div key={o.id} className="panel-raised p-3 mb-2"><div className="font-medium">{o.name} <span className="mono text-faint text-[11px]">{o.id}</span></div><div className="flex flex-wrap gap-1 mt-1">{o.teams.map((t: any) => <Badge key={t.id}>{t.name}</Badge>)}</div></div>)}
      </Panel>
      <Panel title="Add">
        <Field label="New organisation"><div className="flex gap-2"><input className="input" value={org} onChange={(e) => setOrg(e.target.value)} /><Button onClick={async () => { try { await api.post('/admin/orgs', { name: org }); setOrg(''); reload(); toast('Organisation created', 'ok') } catch (e: any) { toast(e.message, 'error') } }}>Add</Button></div></Field>
        <div className="mt-4 space-y-2"><Field label="New team"><input className="input" value={team.name} onChange={(e) => setTeam({ ...team, name: e.target.value })} /></Field>
          <Select value={team.org_id} onChange={(v) => setTeam({ ...team, org_id: v })} options={[{ value: '', label: 'Choose organisation' }, ...(data || []).map((o) => ({ value: o.id, label: o.name }))]} />
          <Button onClick={async () => { try { await api.post('/admin/teams', team); setTeam({ name: '', org_id: '' }); reload(); toast('Team created', 'ok') } catch (e: any) { toast(e.message, 'error') } }}>Add team</Button></div>
      </Panel>
    </div>
  )
}

export function AccessRequests() {
  const { data, reload } = useApi<any>('/access-requests')
  const { toast, bump } = useApp()
  const decide = async (id: string, decision: string) => { try { await api.post(`/access-requests/${id}/decide`, { decision, note: decision === 'approve' ? 'Approved for 72 hours' : 'Not justified' }); toast(`Request ${decision}d`, 'ok'); reload(); bump() } catch (e: any) { toast(e.message, 'error') } }
  const row = (r: any, decidable: boolean) => (
    <div key={r.id} className="panel-raised p-3 mb-2">
      <div className="flex flex-wrap items-center gap-2"><span className="mono text-cyan">{r.id}</span><span className="text-[13px]">{r.requester}</span><span className="text-faint">→</span><span className="mono">{r.investigation_id}</span>{r.team && <Badge>{r.team}</Badge>}<StatusBadge status={r.status === 'approved' ? 'resolved' : r.status === 'pending' ? 'open' : 'rejected'} /><span className="text-2xs">{r.status}</span></div>
      <p className="text-[12.5px] mt-1">“{r.reason}”</p>
      <div className="text-2xs text-faint mt-1">{when(r.created_at)}{r.decided_by && ` · decided by ${r.decided_by}`}{r.expires_at && ` · access until ${when(r.expires_at)}`}</div>
      {decidable && r.status === 'pending' && <div className="flex gap-2 mt-2"><Button size="sm" variant="primary" onClick={() => decide(r.id, 'approve')}>Approve (72 h, read-only)</Button><Button size="sm" variant="danger" onClick={() => decide(r.id, 'deny')}>Deny</Button></div>}
    </div>
  )
  return (
    <div className="grid lg:grid-cols-2 gap-4">
      <Panel title="Requests to decide" subtitle="Cross-case access is need-to-know: grant only with a written justification.">{data?.to_decide?.length ? data.to_decide.map((r: any) => row(r, true)) : <p className="text-muted text-[12.5px]">Nothing to decide.</p>}</Panel>
      <Panel title="My requests">{data?.mine?.length ? data.mine.map((r: any) => row(r, false)) : <p className="text-muted text-[12.5px]">You have not requested access to other cases.</p>}</Panel>
    </div>
  )
}

function Audit() {
  const [f, setF] = useState({ action: '', actor: '' })
  const { data, loading } = useApi<any[]>(`/admin/audit?action=${encodeURIComponent(f.action)}&actor=${encodeURIComponent(f.actor)}`, [f.action, f.actor])
  return (
    <Panel title="Audit log" actions={<><input className="input py-1.5 w-44" placeholder="Action…" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })} /><input className="input py-1.5 w-40" placeholder="Actor…" value={f.actor} onChange={(e) => setF({ ...f, actor: e.target.value })} /></>} bodyClass="p-0">
      {loading && !data ? <div className="p-4"><Loading /></div> : <table className="w-full text-[12px]"><thead><tr className="border-b border-line">{['Time (UTC)', 'Actor', 'Action', 'Target', 'IP', 'Details'].map((h) => <th key={h} className="label text-left px-3 py-2">{h}</th>)}</tr></thead>
        <tbody>{(data || []).map((a) => <tr key={a.id} className="border-b border-line/50"><td className="px-3 py-1.5 mono">{when(a.at)}</td><td className="px-3 py-1.5">{a.actor}</td><td className="px-3 py-1.5"><Badge tone={a.action.includes('fail') || a.action.includes('lock') || a.action.includes('mismatch') ? 'red' : 'gray'}>{a.action}</Badge></td>
          <td className="px-3 py-1.5 mono">{a.target}</td><td className="px-3 py-1.5 mono text-faint">{a.ip}</td><td className="px-3 py-1.5 text-muted max-w-[380px] truncate">{JSON.stringify(a.details)}</td></tr>)}</tbody></table>}
    </Panel>
  )
}
