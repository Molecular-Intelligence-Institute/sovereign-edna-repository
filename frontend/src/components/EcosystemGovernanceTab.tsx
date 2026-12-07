import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Award,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Database,
  Dna,
  Eye,
  EyeOff,
  Globe2,
  Lock,
  Plus,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  UserCheck,
  UserX,
  XCircle,
} from 'lucide-react';
import { AuthState, Persona, TIER_LABELS, apiFetch } from '../api';

interface Props {
  auth: AuthState;
  actor: Persona | null;
  canEditGovernance: boolean;
  onRefreshOverview: () => void;
}

const BOX1_COMPETENCIES = [
  { key: 'indigenous_data_sovereignty', label: 'Indigenous Data Sovereignty (CARE/OCAP)' },
  { key: 'free_prior_informed_consent', label: 'FPIC & Ongoing Community Authority' },
  { key: 'cultural_protocols_taonga', label: 'Cultural Protocols & Taonga Stewardship' },
  { key: 'benefit_sharing_reciprocity', label: 'Benefit Sharing & Reciprocity' },
  { key: 'sovereign_data_lifecycle', label: 'Sovereign Data Lifecycle & Revocation' },
  { key: 'edna_privacy_safeguards', label: 'eDNA Privacy & Non-Target DNA Safeguards' },
];

const SUBJECT_TYPE_META: Record<string, { label: string; cls: string }> = {
  researcher: { label: 'Researcher', cls: 'bg-sky-50 text-sky-900 border-sky-200' },
  data_generator: { label: 'Data Generator', cls: 'bg-indigo-50 text-indigo-900 border-indigo-200' },
  institution: { label: 'Institution', cls: 'bg-purple-50 text-purple-900 border-purple-200' },
  project: { label: 'Project', cls: 'bg-teal-50 text-teal-900 border-teal-200' },
};

const TRIGGER_LABELS: Record<string, string> = {
  new_research_question: 'New Research Question',
  steward_turnover: 'Steward Turnover',
  researcher_turnover: 'Researcher Turnover',
  agreement_renewal: 'Agreement Renewal',
};

function formatShortDate(iso?: string | null): string {
  if (!iso) return '—';
  return iso.length >= 10 ? iso.slice(0, 10) : iso;
}

function statusPillClass(status?: string): string {
  const s = (status || '').toLowerCase();
  if (s === 'active' || s === 'approved' || s === 'walled_garden') {
    return 'bg-emerald-50 text-emerald-900 border-emerald-300';
  }
  if (s === 'pending' || s === 'pending_reconsent' || s === 'suspended') {
    return 'bg-amber-50 text-amber-900 border-amber-300';
  }
  if (s === 'decertified' || s === 'denied' || s === 'revoked') {
    return 'bg-rose-50 text-rose-900 border-rose-300';
  }
  return 'bg-slate-100 text-slate-800 border-slate-300';
}

function getCompetencyCount(cert: any): number {
  if (typeof cert.verified_competency_count === 'number') return cert.verified_competency_count;
  if (typeof cert.verified_competencies_count === 'number') return cert.verified_competencies_count;
  if (Array.isArray(cert.verified_competencies)) return cert.verified_competencies.length;
  if (Array.isArray(cert.competencies)) return cert.competencies.length;
  if (cert.competencies && typeof cert.competencies === 'object') {
    return Object.values(cert.competencies).filter(Boolean).length;
  }
  return 6;
}

export const EcosystemGovernanceTab: React.FC<Props> = ({
  auth,
  actor,
  canEditGovernance,
  onRefreshOverview,
}) => {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  // Section A: Certification forms
  const [showNewCert, setShowNewCert] = useState(false);
  const [certForm, setCertForm] = useState({
    subject_type: 'researcher',
    subject_name: '',
    subject_user_id: '',
    organization: '',
    issuing_body: 'Pacific Northwest Indigenous Data Sovereignty Board',
    expires_in_days: 365,
    competencies: BOX1_COMPETENCIES.map((c) => c.key),
    notes: '',
  });
  const [decertifyReasons, setDecertifyReasons] = useState<Record<string, string>>({});
  const [decertifyOpenId, setDecertifyOpenId] = useState<string | null>(null);

  // Section B: Re-consent forms
  const [showNewReconsent, setShowNewReconsent] = useState(false);
  const [reconsentForm, setReconsentForm] = useState({
    workspace_id: '',
    trigger_type: 'new_research_question',
    summary: '',
  });
  const [reconsentNotes, setReconsentNotes] = useState<Record<string, string>>({});

  // Section C: Federated governance & co-consent
  const [interimReason, setInterimReason] = useState('');
  const [showNewCoConsent, setShowNewCoConsent] = useState(false);
  const [coConsentForm, setCoConsentForm] = useState({
    territory_name: '',
    governing_authority: '',
    dataset_id: '',
    interim_delegated: false,
    notes: '',
  });
  const [coConsentNotes, setCoConsentNotes] = useState<Record<string, string>>({});

  // Section D: Governed Reference DB
  const [expandedLibId, setExpandedLibId] = useState<string | null>(null);
  const [libSequences, setLibSequences] = useState<Record<string, any[]>>({});
  const [loadingLibId, setLoadingLibId] = useState<string | null>(null);
  const [revokeLibOpenId, setRevokeLibOpenId] = useState<string | null>(null);
  const [revokeLibReasons, setRevokeLibReasons] = useState<Record<string, string>>({});

  const loadEcosystem = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const res = await apiFetch('/api/ecosystem/overview', auth);
      setData(res);
    } catch (err: any) {
      setLoadError(err?.message || 'Unable to load ecosystem governance overview.');
    } finally {
      setLoading(false);
    }
  }, [auth]);

  useEffect(() => {
    loadEcosystem();
  }, [loadEcosystem]);

  async function runAction(key: string, fn: () => Promise<string>) {
    setBusyKey(key);
    setBanner(null);
    try {
      const msg = await fn();
      setBanner({ type: 'ok', text: msg });
      await loadEcosystem();
      onRefreshOverview();
    } catch (err: any) {
      setBanner({ type: 'err', text: err?.message || 'Action failed.' });
    } finally {
      setBusyKey(null);
    }
  }

  // --- Section A handlers ---
  function toggleCompetency(key: string) {
    setCertForm((prev) => {
      const exists = prev.competencies.includes(key);
      return {
        ...prev,
        competencies: exists
          ? prev.competencies.filter((k) => k !== key)
          : [...prev.competencies, key],
      };
    });
  }

  async function handleIssueCertification(e: React.FormEvent) {
    e.preventDefault();
    if (!certForm.subject_name.trim() || !certForm.organization.trim()) {
      setBanner({ type: 'err', text: 'Subject name and organization are required.' });
      return;
    }
    await runAction('issue-cert', async () => {
      await apiFetch('/api/ecosystem/certifications', auth, {
        method: 'POST',
        body: JSON.stringify({
          subject_type: certForm.subject_type,
          subject_name: certForm.subject_name.trim(),
          subject_user_id: certForm.subject_user_id.trim() || undefined,
          organization: certForm.organization.trim(),
          issuing_body: certForm.issuing_body.trim(),
          verified_competencies: certForm.competencies,
          expires_in_days: Number(certForm.expires_in_days) || 365,
          notes: certForm.notes.trim() || undefined,
        }),
      });
      setShowNewCert(false);
      setCertForm((p) => ({ ...p, subject_name: '', subject_user_id: '', organization: '', notes: '' }));
      return `Issued cultural competency certification for ${certForm.subject_name.trim()}.`;
    });
  }

  async function handleDecertify(certId: string, label: string) {
    const reason = (decertifyReasons[certId] || '').trim();
    if (reason.length < 3) {
      setBanner({ type: 'err', text: 'Please provide a plain-language reason for decertification.' });
      return;
    }
    await runAction(`decert-${certId}`, async () => {
      await apiFetch(`/api/ecosystem/certifications/${certId}/decertify`, auth, {
        method: 'POST',
        body: JSON.stringify({ reason }),
      });
      setDecertifyOpenId(null);
      setDecertifyReasons((prev) => ({ ...prev, [certId]: '' }));
      return `Decertified ${label} and revoked associated active workspace access.`;
    });
  }

  // --- Section B handlers ---
  async function handleTriggerReconsent(e: React.FormEvent) {
    e.preventDefault();
    if (!reconsentForm.workspace_id.trim() || !reconsentForm.summary.trim()) {
      setBanner({ type: 'err', text: 'Workspace ID and summary are required to trigger re-consent.' });
      return;
    }
    await runAction('trigger-reconsent', async () => {
      await apiFetch('/api/ecosystem/reconsent', auth, {
        method: 'POST',
        body: JSON.stringify({
          workspace_id: reconsentForm.workspace_id.trim(),
          trigger_type: reconsentForm.trigger_type,
          summary: reconsentForm.summary.trim(),
        }),
      });
      setShowNewReconsent(false);
      setReconsentForm({ workspace_id: '', trigger_type: 'new_research_question', summary: '' });
      return 'Triggered re-consent gate and paused workspace until community decision.';
    });
  }

  async function handleReconsentDecision(eventId: string, decision: 'approved' | 'denied') {
    const notes =
      (reconsentNotes[eventId] || '').trim() ||
      (decision === 'approved'
        ? 'Community steward approved continuation under updated terms.'
        : 'Community steward denied re-consent and revoked workspace access.');
    await runAction(`reconsent-${eventId}-${decision}`, async () => {
      await apiFetch(`/api/ecosystem/reconsent/${eventId}/decide`, auth, {
        method: 'POST',
        body: JSON.stringify({ decision, notes }),
      });
      return decision === 'approved'
        ? 'Approved re-consent check; workspace continuation authorized.'
        : 'Denied re-consent check and revoked workspace access.';
    });
  }

  // --- Section C handlers ---
  async function handleToggleInterimGovernance(communityId: string, nextActive: boolean) {
    await runAction('toggle-interim', async () => {
      await apiFetch(`/api/ecosystem/communities/${communityId}/interim-governance`, auth, {
        method: 'POST',
        body: JSON.stringify({
          interim_governance_active: nextActive,
          reason:
            interimReason.trim() ||
            (nextActive
              ? 'Activated interim federated governance delegation.'
              : 'Returned to direct local community governance.'),
        }),
      });
      setInterimReason('');
      return nextActive
        ? 'Interim federated governance delegation enabled.'
        : 'Interim governance delegation disabled; direct local authority restored.';
    });
  }

  async function handleCoConsentDecision(ccId: string, decision: 'approved' | 'denied') {
    const notes =
      (coConsentNotes[ccId] || '').trim() ||
      `Territory co-consent ${decision} by governing steward.`;
    await runAction(`coconsent-${ccId}-${decision}`, async () => {
      await apiFetch(`/api/ecosystem/territories/coconsent/${ccId}/decide`, auth, {
        method: 'POST',
        body: JSON.stringify({ decision, notes }),
      });
      return `Recorded territory co-consent decision (${decision}).`;
    });
  }

  async function handleAddCoConsent(e: React.FormEvent) {
    e.preventDefault();
    if (!coConsentForm.territory_name.trim() || !coConsentForm.governing_authority.trim()) {
      setBanner({ type: 'err', text: 'Territory name and governing authority are required.' });
      return;
    }
    await runAction('add-coconsent', async () => {
      await apiFetch('/api/ecosystem/territories/coconsent', auth, {
        method: 'POST',
        body: JSON.stringify({
          territory_name: coConsentForm.territory_name.trim(),
          governing_authority: coConsentForm.governing_authority.trim(),
          dataset_id: coConsentForm.dataset_id.trim() || undefined,
          interim_delegated: coConsentForm.interim_delegated,
          notes: coConsentForm.notes.trim() || undefined,
        }),
      });
      setShowNewCoConsent(false);
      setCoConsentForm({
        territory_name: '',
        governing_authority: '',
        dataset_id: '',
        interim_delegated: false,
        notes: '',
      });
      return `Added co-consent requirement for ${coConsentForm.territory_name.trim()}.`;
    });
  }

  // --- Section D handlers ---
  async function handleToggleSequences(libId: string) {
    if (expandedLibId === libId) {
      setExpandedLibId(null);
      return;
    }
    setExpandedLibId(libId);
    if (libSequences[libId]) return;
    setLoadingLibId(libId);
    try {
      const res = await apiFetch(`/api/ecosystem/reference-libraries/${libId}/sequences`, auth);
      const seqs = Array.isArray(res) ? res : res.sequences || [];
      setLibSequences((prev) => ({ ...prev, [libId]: seqs }));
    } catch (err: any) {
      setBanner({ type: 'err', text: err?.message || 'Unable to load reference sequences.' });
    } finally {
      setLoadingLibId(null);
    }
  }

  async function handleRevokeLibrary(libId: string, name: string) {
    const reason = (revokeLibReasons[libId] || '').trim();
    if (reason.length < 3) {
      setBanner({ type: 'err', text: 'Please enter a reason to revoke external reference library access.' });
      return;
    }
    await runAction(`revoke-lib-${libId}`, async () => {
      await apiFetch(`/api/ecosystem/reference-libraries/${libId}/revoke`, auth, {
        method: 'POST',
        body: JSON.stringify({ reason }),
      });
      setRevokeLibOpenId(null);
      setRevokeLibReasons((prev) => ({ ...prev, [libId]: '' }));
      return `Revoked external access to governed reference library "${name}".`;
    });
  }

  if (loading && !data) {
    return (
      <div className="bg-white border border-stone-200 rounded-lg p-8 shadow-sm text-center text-sm text-stone-600">
        <RefreshCw className="w-5 h-5 animate-spin mx-auto mb-2 text-cedar-800" />
        Loading sovereign eDNA ecosystem governance status…
      </div>
    );
  }

  if (loadError && !data) {
    return (
      <div className="bg-rose-50 border border-rose-300 rounded-lg p-5 text-sm text-rose-950 space-y-3">
        <div className="flex items-center gap-2 font-medium">
          <ShieldAlert className="w-4 h-4" /> Unable to load Ecosystem &amp; Sovereignty view
        </div>
        <p className="text-xs">{loadError}</p>
        <button
          onClick={loadEcosystem}
          className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded bg-white border border-rose-300 text-rose-900 hover:bg-rose-100"
        >
          <RefreshCw className="w-3.5 h-3.5" /> Retry
        </button>
      </div>
    );
  }

  const certifications: any[] = data?.certifications || [];
  const reconsentEvents: any[] = data?.reconsent_events || [];
  const community: any = data?.community || {};
  const coConsents: any[] = data?.territory_coconsents || [];
  const refLibraries: any[] = data?.reference_libraries || [];
  const privacy: any = data?.privacy_guard_summary || {};
  const availableWorkspaces: any[] = data?.workspaces || data?.active_workspaces || [];

  const activeCertCount = certifications.filter((c) => c.status === 'active').length;
  const pendingReconsentCount = reconsentEvents.filter((e) => e.status === 'pending_reconsent').length;
  const approvedCoConsentCount = coConsents.filter((t) => t.status === 'approved').length;

  const blockHumanDna = Boolean(
    privacy.block_human_dna_export ?? privacy.policy_flags?.block_human_dna_export ?? true
  );
  const redactHaplotypes = Boolean(
    privacy.redact_population_level_haplotypes ??
      privacy.policy_flags?.redact_population_level_haplotypes ??
      true
  );
  const quarantinedHumanCount =
    privacy.quarantined_human_dna_count ??
    privacy.human_dna_quarantined_count ??
    privacy.quarantined_human_detections ??
    0;
  const redactedHaplotypeCount =
    privacy.population_haplotype_redacted_count ??
    privacy.population_sensitive_detections_count ??
    privacy.population_sensitive_detections ??
    privacy.redacted_haplotype_count ??
    0;

  return (
    <div className="space-y-6">
      {/* Feedback Banners */}
      {banner && (
        <div
          className={`px-4 py-3 rounded-md text-sm flex items-center justify-between border ${
            banner.type === 'ok'
              ? 'bg-emerald-50 border-emerald-300 text-emerald-950'
              : 'bg-rose-50 border-rose-300 text-rose-950'
          }`}
        >
          <span>{banner.text}</span>
          <button onClick={() => setBanner(null)} className="text-xs underline ml-4">
            Dismiss
          </button>
        </div>
      )}

      {/* Header & Top Metrics */}
      <div className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm">
        <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 text-xs font-medium uppercase tracking-wider text-cedar-800 bg-cedar-50 border border-cedar-100 px-2.5 py-1 rounded">
              <Award className="w-3.5 h-3.5" /> Adams, Roberts &amp; Wilcox (2026) Ecosystem Controls
            </span>
            <h2 className="text-2xl md:text-3xl font-serif font-medium text-stone-900 mt-2">
              Sovereign eDNA Ecosystem &amp; Governance
            </h2>
            <p className="text-sm text-stone-600 mt-1 max-w-3xl">
              End-to-end Indigenous eDNA sovereignty controls: Box 1 cultural competency certification
              and decertification, dynamic re-consent on scope or personnel turnover, two-tier
              federated co-consent, walled-garden reference databases, and eDNA privacy guards.
            </p>
          </div>
          <div className="flex items-center gap-2 self-start">
            {!canEditGovernance && (
              <span className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded border border-slate-200 bg-slate-50 text-slate-700">
                <Lock className="w-3.5 h-3.5" /> Read-Only ({actor?.display_name || 'Public'})
              </span>
            )}
            <button
              onClick={loadEcosystem}
              disabled={loading}
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded border border-stone-300 bg-stonebg text-stone-800 hover:bg-stone-100 disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-5 pt-5 border-t border-stone-100">
          <div className="bg-stonebg rounded-md p-3.5 border border-stone-200/80">
            <div className="flex items-center gap-1.5 text-xs text-stone-600 font-medium">
              <Award className="w-4 h-4 text-cedar-800" /> Competency Certs
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900 mt-1">
              {activeCertCount} / {certifications.length} active
            </div>
            <div className="text-xs text-stone-500 mt-0.5">Box 1 (6 competencies)</div>
          </div>

          <div className="bg-stonebg rounded-md p-3.5 border border-stone-200/80">
            <div className="flex items-center gap-1.5 text-xs text-stone-600 font-medium">
              <Clock className="w-4 h-4 text-amber-700" /> Re-Consent Queue
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900 mt-1">
              {pendingReconsentCount} pending
            </div>
            <div className="text-xs text-stone-500 mt-0.5">
              {reconsentEvents.length} total turnover / scope events
            </div>
          </div>

          <div className="bg-stonebg rounded-md p-3.5 border border-stone-200/80">
            <div className="flex items-center gap-1.5 text-xs text-stone-600 font-medium">
              <Globe2 className="w-4 h-4 text-cedar-800" /> Territory Co-Consent
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900 mt-1">
              {approvedCoConsentCount} / {coConsents.length} approved
            </div>
            <div className="text-xs text-stone-500 mt-0.5">
              Tier: <span className="font-mono">{community.governance_tier || 'local_sovereign'}</span>
            </div>
          </div>

          <div className="bg-stonebg rounded-md p-3.5 border border-stone-200/80">
            <div className="flex items-center gap-1.5 text-xs text-stone-600 font-medium">
              <ShieldCheck className="w-4 h-4 text-emerald-700" /> Ref DBs &amp; Privacy
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900 mt-1">
              {refLibraries.length} walled · {quarantinedHumanCount + redactedHaplotypeCount} guarded
            </div>
            <div className="text-xs text-stone-500 mt-0.5">
              {quarantinedHumanCount} human · {redactedHaplotypeCount} haplotype
            </div>
          </div>
        </div>
      </div>

      {/* SECTION A: Cultural Competency Certification & Decertification */}
      <section className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
              <Award className="w-5 h-5 text-cedar-800" /> Cultural Competency Certification &amp;
              Decertification (Box 1 — 6 Competencies)
            </h3>
            <p className="text-xs text-stone-600 mt-0.5">
              Tracks verified Indigenous eDNA cultural competencies across researchers, data
              generators, institutions, and projects. Decertification immediately revokes active
              workspace access.
            </p>
          </div>
          {canEditGovernance && (
            <button
              onClick={() => setShowNewCert((v) => !v)}
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded bg-cedar-800 text-white hover:bg-cedar-900 self-start"
            >
              <Plus className="w-3.5 h-3.5" />
              {showNewCert ? 'Cancel' : 'Issue Certification'}
            </button>
          )}
        </div>

        {showNewCert && canEditGovernance && (
          <form
            onSubmit={handleIssueCertification}
            className="bg-stonebg border border-stone-200 rounded-md p-4 space-y-3"
          >
            <div className="text-xs font-semibold text-cedar-900 uppercase tracking-wider">
              Issue New Cultural Competency Certification
            </div>
            <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">Subject Type</label>
                <select
                  value={certForm.subject_type}
                  onChange={(e) => setCertForm({ ...certForm, subject_type: e.target.value })}
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                >
                  <option value="researcher">Researcher</option>
                  <option value="data_generator">Data Generator</option>
                  <option value="institution">Institution</option>
                  <option value="project">Project</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">Subject Name</label>
                <input
                  type="text"
                  required
                  placeholder="e.g., Dr. Elena Morales"
                  value={certForm.subject_name}
                  onChange={(e) => setCertForm({ ...certForm, subject_name: e.target.value })}
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">Organization</label>
                <input
                  type="text"
                  required
                  placeholder="e.g., Salish Sea Marine Lab"
                  value={certForm.organization}
                  onChange={(e) => setCertForm({ ...certForm, organization: e.target.value })}
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">
                  Issuing Body
                </label>
                <input
                  type="text"
                  required
                  value={certForm.issuing_body}
                  onChange={(e) => setCertForm({ ...certForm, issuing_body: e.target.value })}
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                />
              </div>
            </div>

            <div>
              <div className="text-xs font-medium text-stone-700 mb-1.5">
                Verified Box 1 Competencies ({certForm.competencies.length}/6)
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2">
                {BOX1_COMPETENCIES.map((c) => (
                  <label
                    key={c.key}
                    className="flex items-center gap-2 text-xs text-stone-800 bg-white border border-stone-200 rounded px-2.5 py-1.5 cursor-pointer"
                  >
                    <input
                      type="checkbox"
                      checked={certForm.competencies.includes(c.key)}
                      onChange={() => toggleCompetency(c.key)}
                      className="rounded border-stone-300 text-cedar-800"
                    />
                    <span>{c.label}</span>
                  </label>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">
                  Subject User ID (optional)
                </label>
                <input
                  type="text"
                  placeholder="e.g., researcher_elena"
                  value={certForm.subject_user_id}
                  onChange={(e) => setCertForm({ ...certForm, subject_user_id: e.target.value })}
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white font-mono"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">
                  Validity (days)
                </label>
                <input
                  type="number"
                  min={30}
                  max={1825}
                  value={certForm.expires_in_days}
                  onChange={(e) =>
                    setCertForm({ ...certForm, expires_in_days: Number(e.target.value) })
                  }
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white font-mono"
                />
              </div>
              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={busyKey === 'issue-cert'}
                  className="inline-flex items-center gap-1.5 text-xs font-medium px-4 py-2 rounded bg-cedar-800 text-white hover:bg-cedar-900 disabled:opacity-50"
                >
                  <UserCheck className="w-3.5 h-3.5" /> Record Certification
                </button>
              </div>
            </div>
          </form>
        )}

        {certifications.length === 0 ? (
          <div className="text-xs text-stone-500 bg-stonebg border border-stone-200 rounded p-4">
            No cultural competency certifications recorded yet.
          </div>
        ) : (
          <div className="space-y-2.5">
            {certifications.map((cert: any) => {
              const subjMeta = SUBJECT_TYPE_META[cert.subject_type] || {
                label: cert.subject_type || 'Subject',
                cls: 'bg-slate-100 text-slate-800 border-slate-200',
              };
              const compCount = getCompetencyCount(cert);
              const isRevocable = cert.status !== 'decertified';
              const displayName =
                cert.subject_name || cert.holder_name || cert.subject_user_id || cert.id;

              return (
                <div
                  key={cert.id}
                  className="border border-stone-200 rounded-md p-3.5 bg-stonebg space-y-2"
                >
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium text-stone-900">{displayName}</span>
                      <span
                        className={`text-[11px] px-2 py-0.5 rounded border font-medium ${subjMeta.cls}`}
                      >
                        {subjMeta.label}
                      </span>
                      <span
                        className={`text-[11px] px-2 py-0.5 rounded border font-medium uppercase tracking-wide ${statusPillClass(
                          cert.status
                        )}`}
                      >
                        {cert.status}
                      </span>
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-white border border-stone-200 text-cedar-900">
                        {compCount}/6 verified
                      </span>
                    </div>

                    <div className="flex items-center gap-3 text-xs text-stone-600">
                      <span className="font-mono">
                        Expires: {formatShortDate(cert.expires_at)}
                      </span>
                      {canEditGovernance && isRevocable && (
                        <button
                          onClick={() =>
                            setDecertifyOpenId(decertifyOpenId === cert.id ? null : cert.id)
                          }
                          className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded border border-rose-300 bg-rose-50 text-rose-900 hover:bg-rose-100"
                        >
                          <UserX className="w-3.5 h-3.5" /> Decertify &amp; Revoke Access
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="text-xs text-stone-600 flex flex-wrap gap-x-4 gap-y-1">
                    <span>
                      <strong>Organization:</strong> {cert.organization || '—'}
                    </span>
                    <span>
                      <strong>Issuing Body:</strong> {cert.issuing_body || '—'}
                    </span>
                    {cert.certificate_code && (
                      <span className="font-mono text-stone-500">Code: {cert.certificate_code}</span>
                    )}
                  </div>

                  {cert.decertification_reason && (
                    <div className="text-xs text-rose-900 bg-rose-50 border border-rose-200 rounded px-2.5 py-1.5">
                      <strong>Decertification Reason:</strong> {cert.decertification_reason}
                    </div>
                  )}

                  {decertifyOpenId === cert.id && canEditGovernance && (
                    <div className="bg-white border border-rose-200 rounded p-3 flex flex-col sm:flex-row gap-2 items-stretch sm:items-center">
                      <input
                        type="text"
                        placeholder="Reason for decertification (recorded on signed ledger)…"
                        value={decertifyReasons[cert.id] || ''}
                        onChange={(e) =>
                          setDecertifyReasons((prev) => ({ ...prev, [cert.id]: e.target.value }))
                        }
                        className="flex-1 border border-stone-300 rounded px-2.5 py-1.5 text-xs"
                      />
                      <button
                        onClick={() => handleDecertify(cert.id, displayName)}
                        disabled={busyKey === `decert-${cert.id}`}
                        className="inline-flex items-center justify-center gap-1 text-xs font-medium px-3 py-1.5 rounded bg-rose-700 text-white hover:bg-rose-800 disabled:opacity-50"
                      >
                        <ShieldOff className="w-3.5 h-3.5" /> Confirm Decertification
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* SECTION B: Re-Consent & Personnel Turnover Gate */}
      <section className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
              <Clock className="w-5 h-5 text-amber-700" /> Re-Consent &amp; Personnel Turnover Gate
            </h3>
            <p className="text-xs text-stone-600 mt-0.5">
              Dynamic FPIC checkpoint triggered by new research questions, community steward
              turnover, researcher turnover, or agreement renewals.
            </p>
          </div>
          <button
            onClick={() => setShowNewReconsent((v) => !v)}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded border border-amber-400 bg-amber-50 text-amber-950 hover:bg-amber-100 self-start"
          >
            <Plus className="w-3.5 h-3.5" />
            {showNewReconsent ? 'Cancel' : 'Trigger Re-Consent Check'}
          </button>
        </div>

        {showNewReconsent && (
          <form
            onSubmit={handleTriggerReconsent}
            className="bg-stonebg border border-stone-200 rounded-md p-4 space-y-3"
          >
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">
                  Active Workspace
                </label>
                {availableWorkspaces.length > 0 ? (
                  <select
                    required
                    value={reconsentForm.workspace_id}
                    onChange={(e) =>
                      setReconsentForm({ ...reconsentForm, workspace_id: e.target.value })
                    }
                    className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                  >
                    <option value="">Select workspace…</option>
                    {availableWorkspaces.map((ws: any) => (
                      <option key={ws.id} value={ws.id}>
                        {ws.title || ws.project_title || ws.id} ({ws.status || 'active'})
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type="text"
                    required
                    placeholder="Workspace ID (e.g., ws-001)"
                    value={reconsentForm.workspace_id}
                    onChange={(e) =>
                      setReconsentForm({ ...reconsentForm, workspace_id: e.target.value })
                    }
                    className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white font-mono"
                  />
                )}
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">Trigger Type</label>
                <select
                  value={reconsentForm.trigger_type}
                  onChange={(e) =>
                    setReconsentForm({ ...reconsentForm, trigger_type: e.target.value })
                  }
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                >
                  <option value="new_research_question">New Research Question</option>
                  <option value="steward_turnover">Steward Turnover</option>
                  <option value="researcher_turnover">Researcher Turnover</option>
                  <option value="agreement_renewal">Agreement Renewal</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">Summary</label>
                <input
                  type="text"
                  required
                  placeholder="Describe scope change or personnel transition…"
                  value={reconsentForm.summary}
                  onChange={(e) => setReconsentForm({ ...reconsentForm, summary: e.target.value })}
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                />
              </div>
            </div>
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={busyKey === 'trigger-reconsent'}
                className="inline-flex items-center gap-1.5 text-xs font-medium px-4 py-1.5 rounded bg-amber-700 text-white hover:bg-amber-800 disabled:opacity-50"
              >
                <AlertTriangle className="w-3.5 h-3.5" /> Submit Re-Consent Gate
              </button>
            </div>
          </form>
        )}

        {reconsentEvents.length === 0 ? (
          <div className="text-xs text-stone-500 bg-stonebg border border-stone-200 rounded p-4">
            No re-consent or personnel turnover events recorded.
          </div>
        ) : (
          <div className="space-y-2.5">
            {reconsentEvents.map((ev: any) => {
              const isPending = ev.status === 'pending_reconsent';
              return (
                <div
                  key={ev.id}
                  className={`border rounded-md p-3.5 space-y-2 ${
                    isPending ? 'bg-amber-50/40 border-amber-200' : 'bg-stonebg border-stone-200'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-[11px] font-medium px-2 py-0.5 rounded border bg-white border-stone-300 text-stone-800">
                        {TRIGGER_LABELS[ev.trigger_type] || ev.trigger_type}
                      </span>
                      <span
                        className={`text-[11px] px-2 py-0.5 rounded border font-medium uppercase tracking-wide ${statusPillClass(
                          ev.status
                        )}`}
                      >
                        {ev.status === 'pending_reconsent' ? 'Pending Re-Consent' : ev.status}
                      </span>
                      {ev.workspace_id && (
                        <span className="font-mono text-[11px] text-stone-500">
                          Workspace: {ev.workspace_id}
                        </span>
                      )}
                    </div>
                    <span className="font-mono text-[11px] text-stone-500">
                      {formatShortDate(ev.created_at || ev.triggered_at)}
                    </span>
                  </div>

                  <p className="text-xs text-stone-800">{ev.summary}</p>

                  {ev.decision_notes && (
                    <div className="text-xs text-stone-600 bg-white border border-stone-200 rounded px-2.5 py-1">
                      <strong>Decision Notes:</strong> {ev.decision_notes}
                    </div>
                  )}

                  {isPending && canEditGovernance && (
                    <div className="pt-1 flex flex-col sm:flex-row gap-2 items-stretch sm:items-center">
                      <input
                        type="text"
                        placeholder="Decision rationale for ledger…"
                        value={reconsentNotes[ev.id] || ''}
                        onChange={(e) =>
                          setReconsentNotes((prev) => ({ ...prev, [ev.id]: e.target.value }))
                        }
                        className="flex-1 border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                      />
                      <div className="flex gap-2">
                        <button
                          onClick={() => handleReconsentDecision(ev.id, 'approved')}
                          disabled={busyKey === `reconsent-${ev.id}-approved`}
                          className="inline-flex items-center gap-1 text-xs font-medium px-3 py-1.5 rounded bg-emerald-700 text-white hover:bg-emerald-800 disabled:opacity-50"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" /> Approve Re-Consent
                        </button>
                        <button
                          onClick={() => handleReconsentDecision(ev.id, 'denied')}
                          disabled={busyKey === `reconsent-${ev.id}-denied`}
                          className="inline-flex items-center gap-1 text-xs font-medium px-3 py-1.5 rounded bg-rose-700 text-white hover:bg-rose-800 disabled:opacity-50"
                        >
                          <XCircle className="w-3.5 h-3.5" /> Deny &amp; Revoke
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* SECTION C: Two-Tier Federated Governance, Interim Delegation & Multi-Territory Co-Consent */}
      <section className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
          <div>
            <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
              <Globe2 className="w-5 h-5 text-cedar-800" /> Two-Tier Federated Governance, Interim
              Delegation &amp; Multi-Territory Co-Consent
            </h3>
            <p className="text-xs text-stone-600 mt-0.5">
              Supports local-first community authority with optional interim federated delegation
              while local capacity is built, plus multi-territory co-consent across overlapping
              watersheds.
            </p>
          </div>
          {canEditGovernance && (
            <button
              onClick={() => setShowNewCoConsent((v) => !v)}
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded bg-cedar-800 text-white hover:bg-cedar-900 self-start"
            >
              <Plus className="w-3.5 h-3.5" />
              {showNewCoConsent ? 'Cancel' : 'Add Co-Consent Territory'}
            </button>
          )}
        </div>

        {/* Community Tier & Interim Delegation Bar */}
        <div className="bg-stonebg border border-stone-200 rounded-md p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Building2 className="w-4 h-4 text-cedar-800" />
              <span className="text-sm font-medium text-stone-900">
                {community.name || 'Governing Community'}
              </span>
              <span className="text-[11px] font-mono px-2 py-0.5 rounded border bg-cedar-50 border-cedar-100 text-cedar-900">
                Tier: {community.governance_tier || 'local_sovereign'}
              </span>
              <span
                className={`text-[11px] px-2 py-0.5 rounded border font-medium ${
                  community.interim_governance_active
                    ? 'bg-amber-50 border-amber-300 text-amber-900'
                    : 'bg-emerald-50 border-emerald-300 text-emerald-900'
                }`}
              >
                {community.interim_governance_active
                  ? 'Interim Delegation Active'
                  : 'Direct Local Governance'}
              </span>
            </div>
            <p className="text-xs text-stone-600">
              {community.interim_governance_active
                ? 'A federated Indigenous governance body is holding interim review authority until local stewardship capacity assumes direct control.'
                : 'Local community stewards and decision makers exercise direct sovereign authority.'}
            </p>
          </div>

          {canEditGovernance && community.id && (
            <div className="flex flex-col sm:flex-row gap-2 items-stretch sm:items-center">
              <input
                type="text"
                placeholder="Reason for governance delegation change…"
                value={interimReason}
                onChange={(e) => setInterimReason(e.target.value)}
                className="border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white sm:w-64"
              />
              <button
                onClick={() =>
                  handleToggleInterimGovernance(community.id, !community.interim_governance_active)
                }
                disabled={busyKey === 'toggle-interim'}
                className={`inline-flex items-center justify-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded border whitespace-nowrap disabled:opacity-50 ${
                  community.interim_governance_active
                    ? 'border-emerald-300 bg-emerald-50 text-emerald-900 hover:bg-emerald-100'
                    : 'border-amber-300 bg-amber-50 text-amber-950 hover:bg-amber-100'
                }`}
              >
                {community.interim_governance_active
                  ? 'Restore Direct Local Governance'
                  : 'Enable Interim Delegation'}
              </button>
            </div>
          )}
        </div>

        {/* Add Co-Consent Territory Form */}
        {showNewCoConsent && canEditGovernance && (
          <form
            onSubmit={handleAddCoConsent}
            className="bg-stonebg border border-stone-200 rounded-md p-4 space-y-3"
          >
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">
                  Territory Name
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g., Upper Salish Estuary"
                  value={coConsentForm.territory_name}
                  onChange={(e) =>
                    setCoConsentForm({ ...coConsentForm, territory_name: e.target.value })
                  }
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">
                  Governing Authority
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g., Coast Salish Inter-Tribal Council"
                  value={coConsentForm.governing_authority}
                  onChange={(e) =>
                    setCoConsentForm({ ...coConsentForm, governing_authority: e.target.value })
                  }
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-700 mb-1">
                  Dataset ID (optional)
                </label>
                <input
                  type="text"
                  placeholder="e.g., ds-salish-01"
                  value={coConsentForm.dataset_id}
                  onChange={(e) =>
                    setCoConsentForm({ ...coConsentForm, dataset_id: e.target.value })
                  }
                  className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs bg-white font-mono"
                />
              </div>
            </div>
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <label className="inline-flex items-center gap-2 text-xs text-stone-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={coConsentForm.interim_delegated}
                  onChange={(e) =>
                    setCoConsentForm({ ...coConsentForm, interim_delegated: e.target.checked })
                  }
                  className="rounded border-stone-300 text-cedar-800"
                />
                Represented via Interim Federated Delegation
              </label>
              <button
                type="submit"
                disabled={busyKey === 'add-coconsent'}
                className="inline-flex items-center gap-1.5 text-xs font-medium px-4 py-1.5 rounded bg-cedar-800 text-white hover:bg-cedar-900 disabled:opacity-50"
              >
                <Plus className="w-3.5 h-3.5" /> Add Territory Co-Consent
              </button>
            </div>
          </form>
        )}

        {/* Co-Consent Table */}
        <div className="overflow-x-auto border border-stone-200 rounded-md">
          <table className="w-full text-left text-xs">
            <thead className="bg-stonebg border-b border-stone-200 text-stone-600">
              <tr>
                <th className="px-3 py-2.5 font-medium">Territory</th>
                <th className="px-3 py-2.5 font-medium">Governing Authority</th>
                <th className="px-3 py-2.5 font-medium">Delegation</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                {canEditGovernance && <th className="px-3 py-2.5 font-medium text-right">Action</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100 bg-white">
              {coConsents.length === 0 ? (
                <tr>
                  <td colSpan={canEditGovernance ? 5 : 4} className="px-3 py-4 text-stone-500">
                    No overlapping territory co-consents registered.
                  </td>
                </tr>
              ) : (
                coConsents.map((cc: any) => {
                  const isDelegated = Boolean(cc.interim_delegated ?? cc.via_interim_governance);
                  const isPending = cc.status === 'pending';
                  return (
                    <tr key={cc.id} className="hover:bg-stonebg/50">
                      <td className="px-3 py-2.5 font-medium text-stone-900">
                        <div>{cc.territory_name}</div>
                        {cc.dataset_id && (
                          <div className="font-mono text-[10px] text-stone-500">{cc.dataset_id}</div>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-stone-700">
                        {cc.governing_authority || cc.authority_name || '—'}
                      </td>
                      <td className="px-3 py-2.5">
                        {isDelegated ? (
                          <span className="text-[11px] px-2 py-0.5 rounded border bg-amber-50 border-amber-300 text-amber-900 font-medium">
                            Interim Delegated
                          </span>
                        ) : (
                          <span className="text-[11px] px-2 py-0.5 rounded border bg-slate-50 border-slate-200 text-slate-700">
                            Direct Authority
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        <span
                          className={`text-[11px] px-2 py-0.5 rounded border font-medium uppercase tracking-wide ${statusPillClass(
                            cc.status
                          )}`}
                        >
                          {cc.status}
                        </span>
                      </td>
                      {canEditGovernance && (
                        <td className="px-3 py-2.5 text-right">
                          {isPending ? (
                            <div className="inline-flex items-center gap-1.5">
                              <input
                                type="text"
                                placeholder="Note…"
                                value={coConsentNotes[cc.id] || ''}
                                onChange={(e) =>
                                  setCoConsentNotes((prev) => ({
                                    ...prev,
                                    [cc.id]: e.target.value,
                                  }))
                                }
                                className="border border-stone-300 rounded px-2 py-1 text-[11px] w-28"
                              />
                              <button
                                onClick={() => handleCoConsentDecision(cc.id, 'approved')}
                                disabled={busyKey === `coconsent-${cc.id}-approved`}
                                className="px-2 py-1 rounded bg-emerald-700 text-white text-[11px] font-medium hover:bg-emerald-800 disabled:opacity-50"
                              >
                                Approve
                              </button>
                              <button
                                onClick={() => handleCoConsentDecision(cc.id, 'denied')}
                                disabled={busyKey === `coconsent-${cc.id}-denied`}
                                className="px-2 py-1 rounded bg-rose-700 text-white text-[11px] font-medium hover:bg-rose-800 disabled:opacity-50"
                              >
                                Deny
                              </button>
                            </div>
                          ) : (
                            <span className="text-[11px] text-stone-400 font-mono">
                              {formatShortDate(cc.decided_at || cc.updated_at)}
                            </span>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* SECTION D: Governed Reference Database (Walled Garden) */}
      <section className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4">
        <div>
          <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
            <Database className="w-5 h-5 text-cedar-800" /> Governed Reference Database (Walled
            Garden)
          </h3>
          <p className="text-xs text-stone-600 mt-0.5">
            Community-curated reference barcode libraries—including <em>taonga</em> and culturally
            protected taxa—kept inside sovereign infrastructure rather than automatically pushed to
            open public repositories.
          </p>
        </div>

        {refLibraries.length === 0 ? (
          <div className="text-xs text-stone-500 bg-stonebg border border-stone-200 rounded p-4">
            No governed reference libraries registered.
          </div>
        ) : (
          <div className="space-y-3">
            {refLibraries.map((lib: any) => {
              const tierInfo = TIER_LABELS[lib.consent_tier];
              const isExpanded = expandedLibId === lib.id;
              const seqs = libSequences[lib.id] || [];
              const labels: any[] = lib.tk_bc_labels || [];
              const isRevoked = lib.status === 'revoked';

              return (
                <div
                  key={lib.id}
                  className="border border-stone-200 rounded-md p-4 bg-stonebg space-y-2.5"
                >
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Dna className="w-4 h-4 text-cedar-800" />
                      <span className="text-sm font-medium text-stone-900">{lib.name}</span>
                      <span
                        className={`text-[11px] px-2 py-0.5 rounded border font-medium ${
                          tierInfo
                            ? tierInfo.badgeClass
                            : 'bg-slate-100 text-slate-800 border-slate-300'
                        }`}
                      >
                        {tierInfo ? tierInfo.title : lib.consent_tier || 'walled_garden'}
                      </span>
                      <span
                        className={`text-[11px] px-2 py-0.5 rounded border font-medium uppercase tracking-wide ${statusPillClass(
                          lib.status
                        )}`}
                      >
                        {lib.status || 'active'}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        onClick={() => handleToggleSequences(lib.id)}
                        className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded border border-stone-300 bg-white text-stone-800 hover:bg-stone-100"
                      >
                        {isExpanded ? (
                          <>
                            <ChevronUp className="w-3.5 h-3.5" /> Hide Sequences
                          </>
                        ) : (
                          <>
                            <ChevronDown className="w-3.5 h-3.5" /> Inspect Sequences
                          </>
                        )}
                      </button>

                      {canEditGovernance && !isRevoked && (
                        <button
                          onClick={() =>
                            setRevokeLibOpenId(revokeLibOpenId === lib.id ? null : lib.id)
                          }
                          className="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded border border-rose-300 bg-rose-50 text-rose-900 hover:bg-rose-100"
                        >
                          <ShieldOff className="w-3.5 h-3.5" /> Revoke External Access
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="text-xs text-stone-600 flex flex-wrap items-center gap-x-4 gap-y-1">
                    <span>
                      <strong>Sequences:</strong>{' '}
                      <span className="font-mono">{lib.sequence_count ?? 0}</span>
                    </span>
                    <span>
                      <strong>
                        <em>Taonga</em> Species:
                      </strong>{' '}
                      <span className="font-mono text-ochre-800 font-semibold">
                        {lib.taonga_species_count ?? 0}
                      </span>
                    </span>
                    {lib.marker_locus && (
                      <span>
                        <strong>Marker:</strong>{' '}
                        <span className="font-mono">{lib.marker_locus}</span>
                      </span>
                    )}
                    {labels.length > 0 && (
                      <span className="inline-flex flex-wrap items-center gap-1">
                        <strong>TK/BC Labels:</strong>
                        {labels.map((lbl: any, idx: number) => {
                          const code = typeof lbl === 'string' ? lbl : lbl.code || lbl.name;
                          return (
                            <span
                              key={`${lib.id}-lbl-${idx}`}
                              className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-ochre-50 border border-ochre-100 text-ochre-800"
                            >
                              {code}
                            </span>
                          );
                        })}
                      </span>
                    )}
                  </div>

                  {revokeLibOpenId === lib.id && canEditGovernance && (
                    <div className="bg-white border border-rose-200 rounded p-3 flex flex-col sm:flex-row gap-2 items-stretch sm:items-center">
                      <input
                        type="text"
                        placeholder="Reason for revoking external reference library access…"
                        value={revokeLibReasons[lib.id] || ''}
                        onChange={(e) =>
                          setRevokeLibReasons((prev) => ({ ...prev, [lib.id]: e.target.value }))
                        }
                        className="flex-1 border border-stone-300 rounded px-2.5 py-1.5 text-xs"
                      />
                      <button
                        onClick={() => handleRevokeLibrary(lib.id, lib.name)}
                        disabled={busyKey === `revoke-lib-${lib.id}`}
                        className="inline-flex items-center justify-center gap-1 text-xs font-medium px-3 py-1.5 rounded bg-rose-700 text-white hover:bg-rose-800 disabled:opacity-50"
                      >
                        <ShieldOff className="w-3.5 h-3.5" /> Confirm Revocation
                      </button>
                    </div>
                  )}

                  {isExpanded && (
                    <div className="bg-white border border-stone-200 rounded-md p-3 space-y-2">
                      <div className="text-[11px] font-semibold text-stone-700 uppercase tracking-wider flex items-center justify-between">
                        <span>Walled-Garden Sequence Preview</span>
                        <span className="font-mono text-stone-500">
                          {seqs.length} record(s) loaded
                        </span>
                      </div>
                      {loadingLibId === lib.id ? (
                        <div className="text-xs text-stone-500 py-2">Loading sequences…</div>
                      ) : seqs.length === 0 ? (
                        <div className="text-xs text-stone-500 py-2">
                          No sequences visible for your current role.
                        </div>
                      ) : (
                        <div className="overflow-x-auto">
                          <table className="w-full text-left text-xs">
                            <thead className="border-b border-stone-200 text-stone-500">
                              <tr>
                                <th className="py-1.5 pr-3 font-medium">Accession / ID</th>
                                <th className="py-1.5 pr-3 font-medium">Taxon</th>
                                <th className="py-1.5 pr-3 font-medium">Marker</th>
                                <th className="py-1.5 pr-3 font-medium">Taonga</th>
                                <th className="py-1.5 font-medium">Sequence Preview</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-stone-100">
                              {seqs.map((s: any, idx: number) => (
                                <tr key={s.id || idx}>
                                  <td className="py-1.5 pr-3 font-mono text-stone-800">
                                    {s.accession_id || s.accession || s.id}
                                  </td>
                                  <td className="py-1.5 pr-3 text-stone-900">
                                    <em>{s.scientific_name || s.taxon_name || '—'}</em>
                                    {s.indigenous_name && (
                                      <span className="text-stone-500 ml-1">
                                        ({s.indigenous_name})
                                      </span>
                                    )}
                                  </td>
                                  <td className="py-1.5 pr-3 font-mono text-stone-600">
                                    {s.marker || s.locus || '—'}
                                  </td>
                                  <td className="py-1.5 pr-3">
                                    {s.is_taonga || s.taonga_species ? (
                                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-ochre-50 border border-ochre-100 text-ochre-800 font-medium">
                                        Taonga
                                      </span>
                                    ) : (
                                      <span className="text-stone-400">—</span>
                                    )}
                                  </td>
                                  <td className="py-1.5 font-mono text-[11px] text-stone-600">
                                    {s.sequence_preview ||
                                      (s.sequence ? `${String(s.sequence).slice(0, 32)}…` : 'Redacted')}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* SECTION E: eDNA Privacy Guards */}
      <section className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4">
        <div>
          <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-emerald-700" /> eDNA Privacy Guards (Human DNA
            Quarantine &amp; Population Haplotype Redaction)
          </h3>
          <p className="text-xs text-stone-600 mt-0.5">
            Automated genomic privacy enforcement protecting incidental human DNA detections and
            population-genetics-sensitive haplotypes before any external DwC-A or workspace release.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="border border-stone-200 rounded-md p-4 bg-stonebg space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-stone-800 flex items-center gap-1.5">
                <EyeOff className="w-4 h-4 text-rose-700" /> Human DNA Export Quarantine
              </span>
              <span
                className={`text-[11px] font-mono px-2 py-0.5 rounded border font-medium ${
                  blockHumanDna
                    ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
                    : 'bg-rose-50 border-rose-300 text-rose-900'
                }`}
              >
                block_human_dna_export: {blockHumanDna ? 'ON' : 'OFF'}
              </span>
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900">
              {quarantinedHumanCount} quarantined detection(s)
            </div>
            <p className="text-xs text-stone-600">
              Incidental <em>Homo sapiens</em> reads and human-derived sequences are isolated from
              researcher workspaces and strictly blocked from external publication.
            </p>
          </div>

          <div className="border border-stone-200 rounded-md p-4 bg-stonebg space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-stone-800 flex items-center gap-1.5">
                <Eye className="w-4 h-4 text-cedar-800" /> Population-Level Haplotype Redaction
              </span>
              <span
                className={`text-[11px] font-mono px-2 py-0.5 rounded border font-medium ${
                  redactHaplotypes
                    ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
                    : 'bg-amber-50 border-amber-300 text-amber-900'
                }`}
              >
                redact_population_level_haplotypes: {redactHaplotypes ? 'ON' : 'OFF'}
              </span>
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900">
              {redactedHaplotypeCount} sensitive detection(s) protected
            </div>
            <p className="text-xs text-stone-600">
              Fine-scale intraspecific haplotypes and kinship-informative variants are coarsened or
              stripped on external DwC-A exports to prevent unauthorized population-genetics
              exploitation.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
};
