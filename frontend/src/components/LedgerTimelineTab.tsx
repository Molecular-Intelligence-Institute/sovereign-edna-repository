import React, { useEffect, useState } from 'react';
import { CheckCircle2, FileDown, FileJson, Search, ShieldAlert } from 'lucide-react';
import { AuthState, apiDownloadBlob, apiFetch } from '../api';

interface Props {
  auth: AuthState;
}

export const LedgerTimelineTab: React.FC<Props> = ({ auth }) => {
  const [data, setData] = useState<any>(null);
  const [actionFilter, setActionFilter] = useState('');
  const [search, setSearch] = useState('');
  const [error, setError] = useState<string | null>(null);

  async function fetchLedger() {
    setError(null);
    const params = new URLSearchParams();
    if (actionFilter) params.set('action_type', actionFilter);
    if (search.trim()) params.set('search', search.trim());
    try {
      const res = await apiFetch(`/api/ledger?${params.toString()}`, auth);
      setData(res);
    } catch (e: any) {
      setError(e.message);
    }
  }

  useEffect(() => {
    fetchLedger();
  }, [auth, actionFilter]);

  return (
    <div className="space-y-6">
      <div className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div>
            <h2 className="text-2xl font-serif font-medium text-stone-900">
              Signed, Hash-Chained Governance & Access Ledger
            </h2>
            <p className="text-sm text-stone-600 mt-1">
              Every dataset ingest, policy edit, review decision, workspace session, denied read,
              partner backup, OBIS/GBIF export hash, and revocation is server-signed (Ed25519) and
              linked to the previous entry&apos;s SHA-256 hash — no blockchain required.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() =>
                apiDownloadBlob('/api/ledger/export.json', auth, 'sovereign_edna_signed_ledger.json')
              }
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3.5 py-2 rounded border border-stone-300 hover:bg-stone-100"
            >
              <FileJson className="w-4 h-4 text-cedar-800" /> Export JSON Ledger
            </button>
            <button
              onClick={() =>
                apiDownloadBlob('/api/ledger/export.pdf', auth, 'sovereign_edna_audit_report.pdf')
              }
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3.5 py-2 rounded bg-cedar-800 hover:bg-cedar-900 text-white"
            >
              <FileDown className="w-4 h-4" /> Download PDF Audit Report
            </button>
          </div>
        </div>

        {data?.verification && (
          <div
            className={`p-3.5 rounded-md border flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs ${
              data.verification.valid
                ? 'bg-emerald-50 border-emerald-300 text-emerald-950'
                : 'bg-red-50 border-red-300 text-red-950'
            }`}
          >
            <div className="flex items-center gap-2 font-medium">
              {data.verification.valid ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-700" />
              ) : (
                <ShieldAlert className="w-4 h-4 text-red-700" />
              )}
              {data.verification.valid
                ? `Cryptographic Chain Intact — Verified ${data.verification.checked_count} signed entries`
                : `Tamper Detected at entry #${data.verification.first_invalid_sequence}`}
            </div>
            <div className="font-mono text-[11px]">
              Head SHA-256: {data.verification.head_hash}
            </div>
          </div>
        )}

        {/* Filter Bar */}
        <div className="flex flex-col sm:flex-row gap-3 pt-1">
          <select
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            className="border border-stone-300 rounded px-3 py-1.5 text-xs bg-stonebg"
          >
            <option value="">All Action Types</option>
            {(data?.distinct_action_types || []).map((a: string) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
          <div className="flex-1 flex gap-2">
            <input
              type="text"
              placeholder="Filter by person, dataset ID, SHA-256 hash, or reason..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && fetchLedger()}
              className="flex-1 border border-stone-300 rounded px-3 py-1.5 text-xs"
            />
            <button
              onClick={fetchLedger}
              className="inline-flex items-center gap-1 bg-stone-800 text-white text-xs px-3 py-1.5 rounded"
            >
              <Search className="w-3.5 h-3.5" /> Search
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-300 text-red-950 px-4 py-3 rounded text-sm">
          {error}
        </div>
      )}

      {/* Timeline Entries */}
      <div className="space-y-3">
        {(data?.entries || []).map((entry: any) => {
          const isDeniedOrRevoked =
            entry.action_type.includes('DENIED') || entry.action_type.includes('REVOKED');
          return (
            <div
              key={entry.sequence_id}
              className={`bg-white border rounded-lg p-4 shadow-sm space-y-2 ${
                isDeniedOrRevoked ? 'border-amber-300 bg-amber-50/20' : 'border-stone-200'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-stone-900 text-white">
                    #{entry.sequence_id}
                  </span>
                  <span
                    className={`font-mono text-xs px-2 py-0.5 rounded border font-medium ${
                      isDeniedOrRevoked
                        ? 'bg-red-50 text-red-900 border-red-200'
                        : 'bg-cedar-50 text-cedar-900 border-cedar-100'
                    }`}
                  >
                    {entry.action_type}
                  </span>
                  <span className="text-xs text-stone-700">
                    by <strong>{entry.actor_name}</strong> ({entry.actor_role})
                  </span>
                </div>
                <span className="font-mono text-xs text-stone-500">
                  Policy {entry.policy_version_id} · {entry.timestamp_utc.slice(0, 19).replace('T', ' ')} UTC
                </span>
              </div>

              {entry.rationale && (
                <div className="text-sm text-stone-800">{entry.rationale}</div>
              )}

              <div className="bg-stonebg border border-stone-200 rounded p-2.5 font-mono text-[11px] text-stone-700 space-y-1 overflow-x-auto">
                <div>Objects: {JSON.stringify(entry.target_objects)}</div>
                <div className="text-stone-500">
                  prev_hash: {entry.previous_hash} → entry_hash: {entry.entry_hash}
                </div>
                <div className="text-stone-500 truncate">
                  ed25519_sig: {entry.signature}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
