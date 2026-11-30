import React, { useEffect, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Database,
  FileCheck2,
  HardDriveDownload,
  Lock,
  ShieldCheck,
  Sliders,
  Users,
} from 'lucide-react';
import { AuthState, apiDownloadBlob, apiFetch, TIER_LABELS } from '../api';

interface Props {
  auth: AuthState;
  overview: any;
  onRefresh: () => void;
  canEditGovernance: boolean;
}

export const StewardOverviewTab: React.FC<Props> = ({
  auth,
  overview,
  onRefresh,
  canEditGovernance,
}) => {
  const comm = overview.community;
  const metrics = overview.metrics;

  const [mode, setMode] = useState<string>(comm.participation_mode);
  const [harmOptIn, setHarmOptIn] = useState<boolean>(comm.harmonization_opt_in);
  const [fedOptIn, setFedOptIn] = useState<boolean>(comm.federated_listing_enabled);
  const [modeReason, setModeReason] = useState<string>('');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [showPolicyEditor, setShowPolicyEditor] = useState(false);
  const [policyText, setPolicyText] = useState(
    JSON.stringify(overview.active_policy?.policy_json || {}, null, 2)
  );
  const [policyRationale, setPolicyRationale] = useState('');
  const [recentEntries, setRecentEntries] = useState<any[]>([]);

  useEffect(() => {
    apiFetch('/api/ledger', auth)
      .then((res) => setRecentEntries((res.entries || []).slice(0, 8)))
      .catch(() => {});
  }, [auth, overview]);

  async function handleSaveMode(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await apiFetch(`/api/community/${comm.id}/mode`, auth, {
        method: 'PATCH',
        body: JSON.stringify({
          participation_mode: mode,
          harmonization_opt_in: harmOptIn,
          federated_listing_enabled: fedOptIn,
          reason: modeReason || 'Updated community repository mode from Steward Dashboard.',
        }),
      });
      setModeReason('');
      setStatusMsg('Saved community participation mode and recorded signed ledger entry.');
      onRefresh();
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }

  async function handleTriggerBackup() {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await apiFetch(`/api/community/${comm.id}/backup`, auth, { method: 'POST' });
      setStatusMsg(
        `Encrypted backup synced (${res.transport_method}) — SHA-256: ${res.bundle_sha256.slice(0, 16)}...`
      );
      onRefresh();
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }

  async function handleSavePolicy(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const parsed = JSON.parse(policyText);
      const res = await apiFetch(`/api/community/${comm.id}/policy`, auth, {
        method: 'PUT',
        body: JSON.stringify({
          policy_json: parsed,
          rationale: policyRationale || 'Updated declarative community consent rules.',
        }),
      });
      setStatusMsg(`Published Policy v${res.version} (no code deploy needed).`);
      setShowPolicyEditor(false);
      setPolicyRationale('');
      onRefresh();
    } catch (err: any) {
      setErrorMsg(err.message);
    }
  }

  return (
    <div className="space-y-6">
      {statusMsg && (
        <div className="bg-emerald-50 border border-emerald-300 text-emerald-950 px-4 py-3 rounded-md text-sm flex items-center justify-between">
          <span>{statusMsg}</span>
          <button onClick={() => setStatusMsg(null)} className="text-xs underline">
            Dismiss
          </button>
        </div>
      )}
      {errorMsg && (
        <div className="bg-red-50 border border-red-300 text-red-950 px-4 py-3 rounded-md text-sm">
          {errorMsg}
        </div>
      )}

      {/* Community Header & Ledger Verification Pill */}
      <div className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm">
        <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 text-xs font-medium uppercase tracking-wider text-cedar-800 bg-cedar-50 border border-cedar-100 px-2.5 py-1 rounded">
              Governing Community Overview
            </span>
            <h2 className="text-2xl md:text-3xl font-serif font-medium text-stone-900 mt-2">
              {comm.name}
            </h2>
            <p className="text-sm text-stone-600 mt-1 max-w-3xl">{comm.territory_description}</p>
            <p className="text-xs text-stone-500 mt-2">
              <strong>Watershed:</strong> {comm.watershed_name} · <strong>Local Contexts Project:</strong>{' '}
              <code className="font-mono bg-stone-100 px-1.5 py-0.5 rounded">
                {comm.local_contexts_project_id}
              </code>
            </p>
          </div>
          <div className="flex flex-col items-start lg:items-end gap-2">
            <div
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-md border text-xs font-medium ${
                overview.ledger_verification?.valid
                  ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
                  : 'bg-red-50 border-red-300 text-red-900'
              }`}
            >
              <ShieldCheck className="w-4 h-4" />
              {overview.ledger_verification?.valid
                ? `Signed Ledger Verified (${overview.ledger_verification.checked_count} entries)`
                : 'Ledger Tamper Alert'}
            </div>
            <span className="text-xs font-mono text-stone-500">
              Active Policy: v{overview.active_policy?.version || 1} (stored as data)
            </span>
          </div>
        </div>

        {/* Plain-Language Summary Metrics */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mt-6 pt-5 border-t border-stone-100">
          <div className="bg-stonebg rounded-md p-4 border border-stone-200/80">
            <div className="flex items-center gap-2 text-stone-600 text-xs font-medium">
              <Database className="w-4 h-4 text-cedar-800" /> Datasets & Samples
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900 mt-1">
              {metrics.dataset_count} datasets · {metrics.total_samples} samples
            </div>
            <div className="text-xs text-ochre-800 mt-1">
              {metrics.culturally_sensitive_samples} culturally protected stations restricted
            </div>
          </div>

          <div className="bg-stonebg rounded-md p-4 border border-stone-200/80">
            <div className="flex items-center gap-2 text-stone-600 text-xs font-medium">
              <Users className="w-4 h-4 text-cedar-800" /> Who Has Workspace Access
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900 mt-1">
              {metrics.active_workspaces} active workspace(s)
            </div>
            <div className="text-xs text-stone-600 mt-1">
              {metrics.pending_requests} request(s) waiting in review inbox
            </div>
          </div>

          <div className="bg-stonebg rounded-md p-4 border border-stone-200/80">
            <div className="flex items-center gap-2 text-stone-600 text-xs font-medium">
              <CheckCircle2 className="w-4 h-4 text-cedar-800" /> Published Externally
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900 mt-1">
              {metrics.published_releases} active release(s)
            </div>
            <div className="text-xs text-stone-600 mt-1">
              {metrics.revoked_releases} revoked · {metrics.pending_gate3_products} Gate 3 pending
            </div>
          </div>

          <div className="bg-stonebg rounded-md p-4 border border-stone-200/80">
            <div className="flex items-center gap-2 text-stone-600 text-xs font-medium">
              <Lock className="w-4 h-4 text-cedar-800" /> Encrypted Partner Backup
            </div>
            <div className="text-2xl font-serif font-semibold text-stone-900 mt-1">
              {overview.backups?.length || 0} snapshot(s)
            </div>
            <div className="text-xs text-stone-600 mt-1">
              SFTP + SSH Key + AES-256-GCM
            </div>
          </div>
        </div>
      </div>

      {/* What's Been Updated Recently (Datasets + Live Change Feed) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-3">
          <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
            <Database className="w-5 h-5 text-cedar-800" /> Registered Data Sources & Latest Status
          </h3>
          <p className="text-xs text-stone-600">
            Every uploaded FAIRe workbook appears here immediately with its consent tier, storage
            zone, sample count, and latest governance note.
          </p>
          <div className="space-y-2.5">
            {overview.datasets.map((ds: any) => {
              const tInfo = TIER_LABELS[ds.default_consent_tier] || TIER_LABELS.closed;
              return (
                <div
                  key={ds.id}
                  className="border border-stone-200 rounded-md p-3.5 bg-stonebg space-y-1.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-medium text-cedar-900">
                      {ds.project_id}
                    </span>
                    <span
                      className={`text-[11px] px-2 py-0.5 rounded border font-medium ${tInfo.badgeClass}`}
                    >
                      {tInfo.title}
                    </span>
                  </div>
                  <div className="text-sm font-medium text-stone-900">{ds.title}</div>
                  <div className="text-xs text-stone-600">
                    {ds.sample_count} samples ({ds.culturally_sensitive_sample_count} protected) ·{' '}
                    {ds.detection_count} ASV detections · Zone:{' '}
                    <strong>
                      {ds.zone_state === 'raw_and_harmonized' ? 'Raw + Harmonized' : 'Raw Only'}
                    </strong>
                  </div>
                  {ds.last_governance_note && (
                    <div className="text-xs text-stone-700 bg-white border border-stone-200 rounded px-2.5 py-1">
                      <strong>Latest update:</strong> {ds.last_governance_note}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <div className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-3">
          <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
            <Activity className="w-5 h-5 text-cedar-800" /> What&apos;s Been Updated (Live Activity Feed)
          </h3>
          <p className="text-xs text-stone-600">
            Real-time log of newly ingested data sources, consent tier changes, approvals, blocked
            downloads, and backups.
          </p>
          <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
            {recentEntries.map((ent: any) => {
              const isAlert =
                ent.action_type.includes('DENIED') || ent.action_type.includes('REVOKED');
              return (
                <div
                  key={ent.sequence_id}
                  className={`border rounded-md p-2.5 text-xs ${
                    isAlert ? 'bg-amber-50/60 border-amber-200' : 'bg-stonebg border-stone-200'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-medium text-stone-900">
                      #{ent.sequence_id} · {ent.action_type}
                    </span>
                    <span className="font-mono text-[11px] text-stone-500">
                      {ent.timestamp_utc.slice(11, 19)} UTC
                    </span>
                  </div>
                  <div className="text-stone-700 mt-0.5">
                    <strong>{ent.actor_name}:</strong> {ent.rationale}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Two-Column Governance Section: Participation Mode + Active Workspaces/Releases */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* D4I Participation Mode & Backup */}
        <div className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4">
          <h3 className="text-xl font-serif font-medium text-stone-900">
            How Our Community Uses This Repository
          </h3>
          <p className="text-xs text-stone-600">
            Choose one of the three D4I participation modes. Switching to{' '}
            <strong>Storage Only</strong> immediately removes all datasets from public discovery and
            blocks outside research requests.
          </p>
          <form onSubmit={handleSaveMode} className="space-y-3">
            <div>
              <label className="block text-xs font-medium text-stone-700 mb-1">
                Participation Mode
              </label>
              <select
                disabled={!canEditGovernance}
                value={mode}
                onChange={(e) => setMode(e.target.value)}
                className="w-full border border-stone-300 rounded-md px-3 py-2 text-sm bg-stonebg"
              >
                <option value="storage_only">
                  Storage Only — Sovereign virtual storage; zero outside research access
                </option>
                <option value="research_with_conditions">
                  Available for Research with Conditions — Requires 3-gate approval & signed agreement
                </option>
                <option value="available_broadly">
                  Available Broadly — Workspace access under standing terms (raw download still disabled)
                </option>
              </select>
            </div>

            <div className="flex flex-col sm:flex-row gap-4 pt-1">
              <label className="inline-flex items-center gap-2 text-xs text-stone-800">
                <input
                  type="checkbox"
                  disabled={!canEditGovernance || mode === 'storage_only'}
                  checked={mode === 'storage_only' ? false : harmOptIn}
                  onChange={(e) => setHarmOptIn(e.target.checked)}
                  className="rounded border-stone-300 text-cedar-800"
                />
                Opt in to dedicated Harmonization Workspace
              </label>
              <label className="inline-flex items-center gap-2 text-xs text-stone-800">
                <input
                  type="checkbox"
                  disabled={!canEditGovernance || mode === 'storage_only'}
                  checked={mode === 'storage_only' ? false : fedOptIn}
                  onChange={(e) => setFedOptIn(e.target.checked)}
                  className="rounded border-stone-300 text-cedar-800"
                />
                List summary in Federated Multi-Tribe Catalogue
              </label>
            </div>

            {canEditGovernance && (
              <div className="flex flex-col sm:flex-row gap-2 pt-2">
                <input
                  type="text"
                  required
                  placeholder="Plain-language reason for ledger record..."
                  value={modeReason}
                  onChange={(e) => setModeReason(e.target.value)}
                  className="flex-1 border border-stone-300 rounded-md px-3 py-1.5 text-sm"
                />
                <button
                  type="submit"
                  className="bg-cedar-800 hover:bg-cedar-900 text-white text-sm font-medium px-4 py-1.5 rounded-md"
                >
                  Save Mode
                </button>
              </div>
            )}
          </form>

          <div className="pt-4 border-t border-stone-200 flex items-center justify-between gap-3">
            <div className="text-xs text-stone-600">
              <strong>Partner Backup Server (SFTP + SSH Key):</strong>{' '}
              {overview.backups?.[0] ? (
                <span className="font-mono">
                  Last SHA-256 {overview.backups[0].bundle_sha256.slice(0, 12)}...
                </span>
              ) : (
                'None yet'
              )}
            </div>
            {canEditGovernance && (
              <button
                type="button"
                onClick={handleTriggerBackup}
                className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded border border-stone-300 hover:bg-stone-100 text-stone-800"
              >
                <HardDriveDownload className="w-3.5 h-3.5" /> Sync Encrypted Backup
              </button>
            )}
          </div>
        </div>

        {/* Who Has Access & What Has Been Published Where */}
        <div className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4">
          <h3 className="text-xl font-serif font-medium text-stone-900">
            Who Currently Has Access & Published Releases
          </h3>

          <div className="space-y-2.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-stone-500">
              Secured Research Workspaces (Download Disabled)
            </div>
            {overview.workspaces.map((ws: any) => (
              <div
                key={ws.id}
                className="border border-stone-200 rounded-md p-3 bg-stonebg flex items-start justify-between gap-2"
              >
                <div>
                  <div className="text-sm font-medium text-stone-900">{ws.workspace_name}</div>
                  <div className="text-xs text-stone-600 mt-0.5">
                    Approved individuals:{' '}
                    <code className="font-mono bg-white px-1.5 py-0.5 rounded border border-stone-200">
                      {ws.approved_user_ids.join(', ')}
                    </code>
                  </div>
                </div>
                <span
                  className={`text-xs px-2 py-0.5 rounded border font-medium ${
                    ws.status === 'active'
                      ? 'bg-emerald-50 text-emerald-900 border-emerald-300'
                      : 'bg-red-50 text-red-900 border-red-300'
                  }`}
                >
                  {ws.status}
                </span>
              </div>
            ))}
          </div>

          <div className="space-y-2.5 pt-2">
            <div className="text-xs font-semibold uppercase tracking-wider text-stone-500">
              Outbound OBIS / GBIF Darwin Core Releases (Gate 3)
            </div>
            {overview.releases.map((rel: any) => (
              <div
                key={rel.id}
                className="border border-stone-200 rounded-md p-3 bg-stonebg flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2"
              >
                <div>
                  <div className="text-sm font-medium text-stone-900">
                    {rel.target_portal.replaceAll('_', ' & ')} · {rel.exported_record_count} coarsened
                    records ({rel.applied_precision})
                  </div>
                  <div className="text-xs text-stone-600 font-mono mt-0.5">
                    Payload SHA-256: {rel.payload_sha256.slice(0, 18)}... · {rel.excluded_sensitive_count}{' '}
                    sensitive excluded
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span
                    className={`text-xs px-2 py-0.5 rounded border font-medium ${
                      rel.status === 'published'
                        ? 'bg-emerald-50 text-emerald-900 border-emerald-300'
                        : 'bg-red-50 text-red-900 border-red-300'
                    }`}
                  >
                    {rel.status}
                  </span>
                  {rel.status === 'published' && (
                    <button
                      onClick={() =>
                        apiDownloadBlob(
                          `/api/releases/${rel.id}/download-dwca`,
                          auth,
                          `dwca_${rel.target_portal}.zip`
                        )
                      }
                      className="text-xs underline text-cedar-800 hover:text-cedar-900"
                    >
                      Inspect DwC-A .zip
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Stored D4I Agreements & Data-Driven Policy Schema */}
      <div className="bg-white border border-stone-200 rounded-lg p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
              <FileCheck2 className="w-5 h-5 text-cedar-800" /> Stored Sovereign Agreements (First-Class
              Objects)
            </h3>
            <p className="text-xs text-stone-600">
              In D4I, signed agreements — not informal researcher discretion — define repository storage,
              interconnectivity security, and per-person workspace permissions.
            </p>
          </div>
          {canEditGovernance && (
            <button
              onClick={() => setShowPolicyEditor(!showPolicyEditor)}
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded border border-stone-300 hover:bg-stone-100"
            >
              <Sliders className="w-3.5 h-3.5" />{' '}
              {showPolicyEditor ? 'Hide Policy Rules JSON' : 'Inspect / Edit Policy Rules (Data)'}
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {overview.agreements.map((agr: any) => (
            <div key={agr.id} className="border border-stone-200 rounded-md p-3.5 bg-stonebg space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-white border border-stone-200 text-cedar-900">
                  {agr.agreement_type}
                </span>
                <span
                  className={`text-[11px] font-medium ${
                    agr.status === 'executed' ? 'text-emerald-800' : 'text-red-800'
                  }`}
                >
                  {agr.status}
                </span>
              </div>
              <div className="text-sm font-medium text-stone-900">{agr.title}</div>
              <div className="text-xs text-stone-600">Counterparty: {agr.counterparty_name}</div>
              {agr.approved_user_ids?.length > 0 && (
                <div className="text-xs text-stone-700">
                  Approved persons: <code className="font-mono">{agr.approved_user_ids.join(', ')}</code>
                </div>
              )}
              <div className="text-[11px] font-mono text-stone-500 truncate" title={agr.storage_key}>
                Stored: {agr.storage_key}
              </div>
            </div>
          ))}
        </div>

        {showPolicyEditor && (
          <form onSubmit={handleSavePolicy} className="pt-4 border-t border-stone-200 space-y-3">
            <div className="text-xs text-stone-700">
              <strong>Declarative Policy Document (PostgreSQL JSON):</strong> Modify consent tier
              rules or coordinate precision here without redeploying any code. Every save creates a new
              signed policy version.
            </div>
            <textarea
              rows={12}
              value={policyText}
              onChange={(e) => setPolicyText(e.target.value)}
              className="w-full font-mono text-xs border border-stone-300 rounded-md p-3 bg-stone-950 text-stone-100"
            />
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                type="text"
                required
                placeholder="Reason for updating community policy rules..."
                value={policyRationale}
                onChange={(e) => setPolicyRationale(e.target.value)}
                className="flex-1 border border-stone-300 rounded-md px-3 py-1.5 text-sm"
              />
              <button
                type="submit"
                className="bg-cedar-800 hover:bg-cedar-900 text-white text-sm font-medium px-4 py-1.5 rounded-md"
              >
                Publish New Policy Version
              </button>
            </div>
          </form>
        )}
      </div>

      {/* Takedown Manifests (shown automatically when revocations exist) */}
      {overview.takedowns?.length > 0 && (
        <div className="bg-amber-50/70 border border-amber-300 rounded-lg p-5 space-y-3">
          <h3 className="text-lg font-serif font-medium text-amber-950">
            Issued Downstream Takedown Manifests ({overview.takedowns.length})
          </h3>
          {overview.takedowns.map((tm: any) => (
            <div key={tm.id} className="bg-white border border-amber-200 rounded p-3 text-xs space-y-1">
              <div className="font-medium text-stone-900">
                Release <code className="font-mono">{tm.release_id}</code> revoked — Reason: {tm.reason}
              </div>
              <div className="font-mono text-stone-600">
                Manifest SHA-256: {tm.manifest_sha256} · Revoked occurrences:{' '}
                {tm.manifest_json?.revoked_release?.revoked_occurrence_count}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
