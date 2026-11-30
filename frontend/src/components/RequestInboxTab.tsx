import React, { useEffect, useState } from 'react';
import { CheckCircle, Clock, ShieldAlert, XCircle } from 'lucide-react';
import { AuthState, Persona, apiFetch } from '../api';

interface Props {
  auth: AuthState;
  actor: Persona | null;
  personas: Persona[];
  onRefreshParent: () => void;
}

export const RequestInboxTab: React.FC<Props> = ({
  auth,
  actor,
  personas,
  onRefreshParent,
}) => {
  const [requests, setRequests] = useState<any[]>([]);
  const [products, setProducts] = useState<any[]>([]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [conditions, setConditions] = useState<Record<string, string>>({});
  const [selectedPeople, setSelectedPeople] = useState<Record<string, string[]>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function loadAll() {
    const [r, p] = await Promise.all([
      apiFetch('/api/requests', auth),
      apiFetch('/api/products', auth),
    ]);
    setRequests(r.requests || []);
    setProducts(p.product_requests || []);
    const initPeople: Record<string, string[]> = {};
    (r.requests || []).forEach((item: any) => {
      initPeople[item.id] =
        item.approved_team_user_ids?.length > 0
          ? item.approved_team_user_ids
          : item.requested_team_user_ids || [];
    });
    setSelectedPeople(initPeople);
  }

  useEffect(() => {
    loadAll().catch((e) => setMsg({ ok: false, text: e.message }));
  }, [auth]);

  const roles = new Set(actor?.roles || []);
  const isCoordinator = roles.has('program_coordinator') || roles.has('data_steward');
  const isDauc = roles.has('dauc_member');
  const isTribalDecisionMaker = roles.has('data_steward') || roles.has('tribal_decision_maker');

  async function handleGate1(reqId: string, decision: 'approved' | 'denied') {
    try {
      await apiFetch(`/api/requests/${reqId}/gate1-decision`, auth, {
        method: 'POST',
        body: JSON.stringify({
          decision,
          notes: notes[reqId] || `Gate 1 ${decision} after brief fit check.`,
        }),
      });
      setMsg({ ok: true, text: `Recorded Gate 1 ${decision} decision.` });
      await loadAll();
      onRefreshParent();
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
    }
  }

  async function handleGate2(reqId: string, bodyCode: string, decision: string) {
    try {
      await apiFetch(`/api/requests/${reqId}/gate2-review`, auth, {
        method: 'POST',
        body: JSON.stringify({
          governance_body_code: bodyCode,
          decision,
          notes: notes[reqId] || `Gate 2 ${decision} recorded by ${bodyCode}.`,
          approved_team_user_ids: selectedPeople[reqId],
          standing_conditions: conditions[reqId] || undefined,
        }),
      });
      setMsg({ ok: true, text: `Recorded Gate 2 review (${bodyCode}: ${decision}).` });
      await loadAll();
      onRefreshParent();
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
    }
  }

  async function handleGate3(prodId: string, bodyCode: string, decision: string) {
    try {
      const res = await apiFetch(`/api/products/${prodId}/gate3-review`, auth, {
        method: 'POST',
        body: JSON.stringify({
          governance_body_code: bodyCode,
          decision,
          notes: notes[prodId] || `Gate 3 ${decision} recorded by ${bodyCode}.`,
        }),
      });
      const extra = res.release
        ? ` Exported DwC-A SHA-256: ${res.release.payload_sha256.slice(0, 16)}...`
        : '';
      setMsg({ ok: true, text: `Recorded Gate 3 decision (${decision}).${extra}` });
      await loadAll();
      onRefreshParent();
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
    }
  }

  async function handleRevokeRequest(reqId: string) {
    try {
      await apiFetch(`/api/requests/${reqId}/revoke`, auth, {
        method: 'POST',
        body: JSON.stringify({
          reason: notes[reqId] || 'Workspace access revoked by governing community.',
        }),
      });
      setMsg({ ok: true, text: 'Revoked research request, agreement, and virtual workspace.' });
      await loadAll();
      onRefreshParent();
    } catch (e: any) {
      setMsg({ ok: false, text: e.message });
    }
  }

  const userLabel = (uid: string) =>
    personas.find((p) => p.id === uid)?.display_name || uid;

  return (
    <div className="space-y-6">
      {msg && (
        <div
          className={`px-4 py-3 rounded-md border text-sm flex justify-between ${
            msg.ok
              ? 'bg-emerald-50 border-emerald-300 text-emerald-950'
              : 'bg-red-50 border-red-300 text-red-950'
          }`}
        >
          <span>{msg.text}</span>
          <button onClick={() => setMsg(null)} className="text-xs underline">
            Dismiss
          </button>
        </div>
      )}

      {/* Three-Gate Explainer Bar */}
      <div className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm">
        <h2 className="text-2xl font-serif font-medium text-stone-900">
          Three-Gate Governance Review Inbox (D4I Fig. 3)
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 mt-3 text-xs text-stone-700">
          <div className="bg-stonebg p-3 rounded border border-stone-200">
            <strong>Gate 1 · Initial Request:</strong> One short paragraph reviewed by Program
            Coordinators to verify repository fit.
          </div>
          <div className="bg-stonebg p-3 rounded border border-stone-200">
            <strong>Gate 2 · Detailed Request:</strong> Reviewed by the Data Access & Use Committee,
            then decided by the <strong>Governing Tribal Nation</strong> (grants per-person workspace access).
          </div>
          <div className="bg-stonebg p-3 rounded border border-stone-200">
            <strong>Gate 3 · Research Product Release:</strong> Every chart, table, or community-initiated
            OBIS/GBIF export is reviewed before leaving the workspace.
          </div>
        </div>
      </div>

      {/* Gate 3 Product Releases Queue */}
      <div className="space-y-4">
        <h3 className="text-xl font-serif font-medium text-stone-900">
          Gate 3 — Research Products & OBIS/GBIF Releases ({products.length})
        </h3>
        {products.map((p) => (
          <div
            key={p.id}
            className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="font-mono text-xs px-2 py-0.5 rounded bg-cedar-50 text-cedar-900 border border-cedar-100">
                  {p.product_type}
                </span>
                <h4 className="text-lg font-serif font-medium text-stone-900 mt-1">{p.title}</h4>
                <p className="text-xs text-stone-600">
                  Initiated by: <strong>{p.requested_by_name}</strong> (
                  {p.initiated_by_community ? 'Governing Community' : 'Workspace Researcher'})
                </p>
              </div>
              <span className="font-mono text-xs px-2.5 py-1 rounded border bg-stonebg">
                Status: {p.status}
              </span>
            </div>

            <p className="text-sm text-stone-700">{p.product_overview}</p>

            {p.product_payload_preview?.exported_record_count !== undefined && (
              <div className="bg-stonebg border border-stone-200 rounded p-3 text-xs font-mono text-stone-700">
                Candidate records: {p.product_payload_preview.exported_record_count} · Sensitive
                excluded: {p.product_payload_preview.excluded_sensitive_count} · Precision:{' '}
                {p.product_payload_preview.applied_precision}
              </div>
            )}

            {/* Review History */}
            {p.reviews?.length > 0 && (
              <div className="space-y-1 pt-1">
                {p.reviews.map((rv: any, idx: number) => (
                  <div key={idx} className="text-xs text-stone-600">
                    • <strong>{rv.governance_body_code}</strong> ({rv.reviewer_name}):{' '}
                    <span className="font-medium text-stone-900">{rv.decision}</span> — {rv.notes}
                  </div>
                ))}
              </div>
            )}

            {(p.status === 'pending_dauc' || p.status === 'pending_tribal_decision') && (
              <div className="pt-3 border-t border-stone-200 flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  placeholder="Reviewer decision note for institutional memory..."
                  value={notes[p.id] || ''}
                  onChange={(e) => setNotes({ ...notes, [p.id]: e.target.value })}
                  className="flex-1 border border-stone-300 rounded px-3 py-1.5 text-xs"
                />
                {p.status === 'pending_dauc' && isDauc && (
                  <>
                    <button
                      onClick={() =>
                        handleGate3(p.id, 'data_access_and_use_committee', 'recommended_approval')
                      }
                      className="bg-cedar-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                    >
                      DAUC Recommend Approval
                    </button>
                    <button
                      onClick={() => handleGate3(p.id, 'data_access_and_use_committee', 'denied')}
                      className="bg-red-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                    >
                      DAUC Deny
                    </button>
                  </>
                )}
                {p.status === 'pending_dauc' && !isDauc && (
                  <span className="text-xs text-amber-900 bg-amber-50 px-2.5 py-1.5 rounded border border-amber-200">
                    Switch persona to <strong>Dr. Leilani Kealoha (DAUC Chair)</strong> to complete DAUC vote first
                  </span>
                )}
                {p.status === 'pending_tribal_decision' && isTribalDecisionMaker && (
                  <>
                    <button
                      onClick={() => handleGate3(p.id, 'governing_tribal_nation', 'approved')}
                      className="bg-emerald-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                    >
                      Final Tribal Approval & Release
                    </button>
                    <button
                      onClick={() => handleGate3(p.id, 'governing_tribal_nation', 'denied')}
                      className="bg-red-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                    >
                      Tribal Deny
                    </button>
                  </>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Gate 1 & Gate 2 Research Requests */}
      <div className="space-y-4">
        <h3 className="text-xl font-serif font-medium text-stone-900">
          Gate 1 & Gate 2 — Research Access Applications & Active Projects ({requests.length})
        </h3>
        {requests.map((req) => (
          <div
            key={req.id}
            className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs px-2 py-0.5 rounded bg-stone-100 border border-stone-200">
                    {req.current_gate}
                  </span>
                  <span className="text-xs text-stone-600">
                    {req.requester_name} · {req.requester_organization} ({req.research_group_name})
                  </span>
                </div>
                <h4 className="text-xl font-serif font-medium text-stone-900 mt-1">
                  {req.project_title}
                </h4>
              </div>
              <span
                className={`text-xs font-medium px-2.5 py-1 rounded border inline-flex items-center gap-1 ${
                  req.status === 'workspace_active'
                    ? 'bg-emerald-50 text-emerald-900 border-emerald-300'
                    : req.status.includes('denied') || req.status === 'revoked'
                    ? 'bg-red-50 text-red-900 border-red-300'
                    : 'bg-amber-50 text-amber-900 border-amber-300'
                }`}
              >
                {req.status === 'workspace_active' ? (
                  <CheckCircle className="w-3.5 h-3.5" />
                ) : req.status === 'revoked' ? (
                  <XCircle className="w-3.5 h-3.5" />
                ) : (
                  <Clock className="w-3.5 h-3.5" />
                )}
                {req.status}
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="bg-stonebg p-3 rounded border border-stone-200 space-y-1">
                <div className="font-semibold text-stone-800">Gate 1 Initial Summary</div>
                <p className="text-stone-700">{req.initial_summary_paragraph}</p>
              </div>
              {req.detailed_objectives_and_methods && (
                <div className="bg-stonebg p-3 rounded border border-stone-200 space-y-1">
                  <div className="font-semibold text-stone-800">
                    Gate 2 Methods & Benefit-Sharing
                  </div>
                  <p className="text-stone-700">{req.detailed_objectives_and_methods}</p>
                  <p className="text-cedar-900 pt-1">
                    <strong>Benefit-sharing:</strong> {req.benefit_sharing_statement}
                  </p>
                </div>
              )}
            </div>

            {req.standing_conditions && (
              <div className="text-xs bg-amber-50/70 border border-amber-200 px-3 py-2 rounded text-amber-950">
                <strong>Standing Conditions:</strong> {req.standing_conditions}
              </div>
            )}

            {/* Institutional Memory: Review Trail */}
            {req.reviews?.length > 0 && (
              <div className="space-y-1 text-xs text-stone-600 border-t border-stone-100 pt-2">
                <div className="font-semibold text-stone-700">
                  Institutional Memory (Stored Review Decisions):
                </div>
                {req.reviews.map((rv: any) => (
                  <div key={rv.id}>
                    • [{rv.gate}] <strong>{rv.governance_body_code}</strong> ({rv.reviewer_name}) →{' '}
                    <span className="font-medium text-stone-900">{rv.decision}</span>: {rv.notes}
                  </div>
                ))}
              </div>
            )}

            {/* Results Reported Back by Researchers */}
            {req.results_reports?.length > 0 && (
              <div className="bg-emerald-50/60 border border-emerald-200 rounded p-3 text-xs space-y-1">
                <div className="font-semibold text-emerald-950">
                  Researcher Results Reported Back to Community ({req.results_reports.length}):
                </div>
                {req.results_reports.map((rep: any, i: number) => (
                  <div key={i} className="text-stone-800">
                    <strong>{rep.summary_title}</strong> ({rep.submitted_by}):{' '}
                    {rep.findings_plain_language} — <em>Benefit: {rep.community_benefit_outcomes}</em>
                  </div>
                ))}
              </div>
            )}

            {/* Gate 1 Action Controls */}
            {req.status === 'gate1_pending' && isCoordinator && (
              <div className="pt-3 border-t border-stone-200 flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  placeholder="Gate 1 brief coordinator review note..."
                  value={notes[req.id] || ''}
                  onChange={(e) => setNotes({ ...notes, [req.id]: e.target.value })}
                  className="flex-1 border border-stone-300 rounded px-3 py-1.5 text-xs"
                />
                <button
                  onClick={() => handleGate1(req.id, 'approved')}
                  className="bg-cedar-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                >
                  Approve Gate 1 (Invite Detailed Request)
                </button>
                <button
                  onClick={() => handleGate1(req.id, 'denied')}
                  className="bg-red-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                >
                  Deny Gate 1
                </button>
              </div>
            )}

            {/* Gate 2 Action Controls (DAUC + Final Tribal Decision with Per-Person Selection!) */}
            {(req.status === 'gate2_dauc_review' || req.status === 'gate2_tribal_review') && (
              <div className="pt-3 border-t border-stone-200 space-y-3">
                {isTribalDecisionMaker && req.status === 'gate2_tribal_review' && (
                  <div className="bg-stonebg p-3 rounded border border-stone-200 space-y-2 text-xs">
                    <div className="font-medium text-stone-800">
                      Per-Person Workspace Authorization (D4I Fig. 2 — Approve all or a subset of the
                      research group):
                    </div>
                    <div className="flex flex-wrap gap-3">
                      {(req.requested_team_user_ids || []).map((uid: string) => {
                        const checked = (selectedPeople[req.id] || []).includes(uid);
                        return (
                          <label key={uid} className="inline-flex items-center gap-1.5">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) => {
                                const cur = selectedPeople[req.id] || [];
                                const next = e.target.checked
                                  ? [...cur, uid]
                                  : cur.filter((x) => x !== uid);
                                setSelectedPeople({ ...selectedPeople, [req.id]: next });
                              }}
                            />
                            <span>{userLabel(uid)}</span>
                          </label>
                        );
                      })}
                    </div>
                    <input
                      type="text"
                      placeholder="Optional standing conditions written into the Data Use Agreement..."
                      value={conditions[req.id] || ''}
                      onChange={(e) => setConditions({ ...conditions, [req.id]: e.target.value })}
                      className="w-full border border-stone-300 rounded px-2.5 py-1 bg-white"
                    />
                  </div>
                )}

                <div className="flex flex-col sm:flex-row gap-2">
                  <input
                    type="text"
                    placeholder="Decision rationale or requested changes..."
                    value={notes[req.id] || ''}
                    onChange={(e) => setNotes({ ...notes, [req.id]: e.target.value })}
                    className="flex-1 border border-stone-300 rounded px-3 py-1.5 text-xs"
                  />
                  {req.status === 'gate2_dauc_review' && isDauc && (
                    <>
                      <button
                        onClick={() =>
                          handleGate2(req.id, 'data_access_and_use_committee', 'recommended_approval')
                        }
                        className="bg-cedar-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        DAUC Recommend Approval
                      </button>
                      <button
                        onClick={() =>
                          handleGate2(req.id, 'data_access_and_use_committee', 'changes_requested')
                        }
                        className="bg-amber-700 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        Request Changes
                      </button>
                      <button
                        onClick={() => handleGate2(req.id, 'data_access_and_use_committee', 'denied')}
                        className="bg-red-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        Deny
                      </button>
                    </>
                  )}
                  {req.status === 'gate2_tribal_review' && isTribalDecisionMaker && (
                    <>
                      <button
                        onClick={() => handleGate2(req.id, 'governing_tribal_nation', 'approved')}
                        className="bg-emerald-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        Approve & Provision Workspace
                      </button>
                      <button
                        onClick={() =>
                          handleGate2(req.id, 'governing_tribal_nation', 'changes_requested')
                        }
                        className="bg-amber-700 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        Request Changes
                      </button>
                      <button
                        onClick={() => handleGate2(req.id, 'governing_tribal_nation', 'denied')}
                        className="bg-red-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        Deny
                      </button>
                    </>
                  )}
                </div>
              </div>
            )}

            {/* Revoke Active Workspace */}
            {req.status === 'workspace_active' && isTribalDecisionMaker && (
              <div className="pt-3 border-t border-stone-200 flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  placeholder="Reason to revoke this active workspace & agreement..."
                  value={notes[req.id] || ''}
                  onChange={(e) => setNotes({ ...notes, [req.id]: e.target.value })}
                  className="flex-1 border border-red-200 rounded px-3 py-1 text-xs"
                />
                <button
                  onClick={() => handleRevokeRequest(req.id)}
                  className="inline-flex items-center gap-1 bg-red-800 hover:bg-red-900 text-white text-xs font-medium px-3 py-1.5 rounded"
                >
                  <ShieldAlert className="w-3.5 h-3.5" /> Revoke Workspace Access
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};
