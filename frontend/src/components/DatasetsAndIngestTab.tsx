import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Download,
  FileSpreadsheet,
  Globe,
  RefreshCw,
  ShieldOff,
  Tag,
  Upload,
} from 'lucide-react';
import { AuthState, apiDownloadBlob, apiFetch, TIER_LABELS } from '../api';

interface Props {
  auth: AuthState;
  overview: any;
  onRefresh: () => void;
  canEditGovernance: boolean;
}

export const DatasetsAndIngestTab: React.FC<Props> = ({
  auth,
  overview,
  onRefresh,
  canEditGovernance,
}) => {
  const [catalogLabels, setCatalogLabels] = useState<any[]>([]);
  const [expandedDatasetId, setExpandedDatasetId] = useState<string | null>(null);
  const [datasetDetail, setDatasetDetail] = useState<any>(null);

  const [editForms, setEditForms] = useState<Record<string, any>>({});
  const [revokeReason, setRevokeReason] = useState<Record<string, string>>({});
  const [publishNotes, setPublishNotes] = useState<Record<string, string>>({});

  // FAIRe Upload State
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadTier, setUploadTier] = useState('request');
  const [uploadLabel, setUploadLabel] = useState('Tribal Sovereign Data — CARE & OCAP Governed');
  const [uploadCodes, setUploadCodes] = useState('BC_P,BC_CV,TK_A,TK_CS');
  const [overrideProjectId, setOverrideProjectId] = useState('');
  const [validateOnly, setValidateOnly] = useState(false);
  const [ingestResult, setIngestResult] = useState<any>(null);

  const [banner, setBanner] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  useEffect(() => {
    apiFetch('/api/local-contexts/labels', auth)
      .then((r) => setCatalogLabels(r.labels || []))
      .catch(() => {});
  }, [auth]);

  useEffect(() => {
    const initial: Record<string, any> = {};
    overview.datasets.forEach((ds: any) => {
      initial[ds.id] = {
        consent_tier: ds.default_consent_tier,
        external_precision_override: ds.external_precision_override || '',
        sovereignty_label: ds.sovereignty_label,
        label_codes: (ds.tk_bc_labels || []).map((l: any) => l.code),
        reason: '',
      };
    });
    setEditForms(initial);
  }, [overview.datasets]);

  async function toggleSampleInspect(dsId: string) {
    if (expandedDatasetId === dsId) {
      setExpandedDatasetId(null);
      setDatasetDetail(null);
      return;
    }
    try {
      const d = await apiFetch(`/api/datasets/${dsId}`, auth);
      setDatasetDetail(d);
      setExpandedDatasetId(dsId);
    } catch (err: any) {
      setBanner({ type: 'err', text: err.message });
    }
  }

  async function handleSaveDatasetGovernance(dsId: string) {
    const f = editForms[dsId];
    if (!f?.reason?.trim()) {
      setBanner({ type: 'err', text: 'Please enter a plain-language reason for the community ledger.' });
      return;
    }
    const chosenLabels = catalogLabels.filter((l) => f.label_codes.includes(l.code));
    try {
      await apiFetch(`/api/datasets/${dsId}/governance`, auth, {
        method: 'PATCH',
        body: JSON.stringify({
          consent_tier: f.consent_tier,
          external_precision_override: f.external_precision_override || null,
          sovereignty_label: f.sovereignty_label,
          tk_bc_labels: chosenLabels,
          reason: f.reason,
        }),
      });
      setBanner({
        type: 'ok',
        text: 'Dataset consent tier, precision, and Local Contexts labels updated and signed in ledger.',
      });
      onRefresh();
    } catch (err: any) {
      setBanner({ type: 'err', text: err.message });
    }
  }

  async function handleInitiateGate3Publish(ds: any, portalType: string) {
    const note =
      publishNotes[ds.id] ||
      `Community-initiated ${portalType} Darwin Core Archive release for ${ds.title}.`;
    try {
      const res = await apiFetch('/api/products/gate3', auth, {
        method: 'POST',
        body: JSON.stringify({
          community_id: overview.community.id,
          dataset_id: ds.id,
          product_type: portalType,
          title: `${ds.title} — ${portalType.toUpperCase()} Biodiversity Release`,
          product_overview: note,
        }),
      });
      setBanner({
        type: 'ok',
        text: `Initiated Gate 3 Research Product Release (${res.preview.exported_record_count} candidate records, ${res.preview.excluded_sensitive_count} sensitive excluded). Open the Request & Product Inbox to complete Gate 3 review.`,
      });
      onRefresh();
    } catch (err: any) {
      setBanner({ type: 'err', text: err.message });
    }
  }

  async function handleRevokeDataset(dsId: string) {
    const r = revokeReason[dsId];
    if (!r || r.trim().length < 5) {
      setBanner({
        type: 'err',
        text: 'Enter a clear revocation reason (at least 5 characters) to generate a Takedown Manifest.',
      });
      return;
    }
    try {
      const res = await apiFetch(`/api/datasets/${dsId}/revoke`, auth, {
        method: 'POST',
        body: JSON.stringify({ reason: r, new_consent_tier: 'closed' }),
      });
      setBanner({
        type: 'ok',
        text: `Dataset restricted to Closed. Revoked ${res.revoked_releases_count} published release(s) and generated ${res.takedown_manifests.length} signed Takedown Manifest(s).`,
      });
      setRevokeReason({ ...revokeReason, [dsId]: '' });
      onRefresh();
    } catch (err: any) {
      setBanner({ type: 'err', text: err.message });
    }
  }

  async function handleToggleSampleSensitive(samp: any) {
    try {
      await apiFetch(`/api/samples/${samp.id}/override`, auth, {
        method: 'PATCH',
        body: JSON.stringify({
          consent_tier_override: !samp.culturally_sensitive ? 'closed' : null,
          location_precision_override: !samp.culturally_sensitive ? 'withheld' : null,
          culturally_sensitive: !samp.culturally_sensitive,
          cultural_sensitivity_note: !samp.culturally_sensitive
            ? 'Marked culturally sensitive by Data Steward.'
            : '',
          reason: `Updated sample ${samp.samp_name} cultural sensitivity protection.`,
        }),
      });
      if (expandedDatasetId) {
        const d = await apiFetch(`/api/datasets/${expandedDatasetId}`, auth);
        setDatasetDetail(d);
      }
      onRefresh();
    } catch (err: any) {
      setBanner({ type: 'err', text: err.message });
    }
  }

  async function handleIngestSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!uploadFile) {
      setBanner({ type: 'err', text: 'Choose a FAIReSheets .xlsx workbook first.' });
      return;
    }
    const fd = new FormData();
    fd.append('workbook', uploadFile);
    fd.append('community_id', overview.community.id);
    fd.append('consent_tier', uploadTier);
    fd.append('sovereignty_label', uploadLabel);
    fd.append('tk_bc_label_codes', uploadCodes);
    if (overrideProjectId.trim()) {
      fd.append('override_project_id', overrideProjectId.trim());
    }
    fd.append('validate_only', String(validateOnly));
    try {
      const res = await apiFetch('/api/datasets/ingest-faire', auth, {
        method: 'POST',
        body: fd,
      });
      setIngestResult(res);
      if (res.ingested) {
        setBanner({
          type: 'ok',
          text: `Registered FAIRe dataset '${res.project_id}' into community raw zone and recorded ledger entry.`,
        });
        setOverrideProjectId('');
        onRefresh();
      } else if (res.validation_report?.valid) {
        setBanner({
          type: 'ok',
          text: "Validation passed (100% mandatory FAIRe terms present). Uncheck 'Validate only' and click Ingest to save.",
        });
      } else {
        setBanner({
          type: 'err',
          text: 'Workbook validation found missing or invalid mandatory FAIRe fields — see report below.',
        });
      }
    } catch (err: any) {
      setBanner({ type: 'err', text: err.message });
    }
  }

  return (
    <div className="space-y-6">
      {banner && (
        <div
          className={`px-4 py-3 rounded-md border text-sm flex items-center justify-between ${
            banner.type === 'ok'
              ? 'bg-emerald-50 border-emerald-300 text-emerald-950'
              : 'bg-red-50 border-red-300 text-red-950'
          }`}
        >
          <span>{banner.text}</span>
          <button onClick={() => setBanner(null)} className="text-xs underline ml-4">
            Close
          </button>
        </div>
      )}

      {/* Per-Dataset Sovereign Controls */}
      <div className="space-y-5">
        {overview.datasets.map((ds: any) => {
          const form = editForms[ds.id] || {
            consent_tier: ds.default_consent_tier,
            external_precision_override: ds.external_precision_override || '',
            sovereignty_label: ds.sovereignty_label,
            label_codes: [],
            reason: '',
          };
          const tierInfo = TIER_LABELS[ds.default_consent_tier] || TIER_LABELS.closed;

          return (
            <div
              key={ds.id}
              className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm space-y-5"
            >
              <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs px-2 py-0.5 rounded bg-stone-100 border border-stone-200 text-stone-800">
                      {ds.project_id}
                    </span>
                    <span className={`text-xs px-2.5 py-0.5 rounded border font-medium ${tierInfo.badgeClass}`}>
                      {tierInfo.title}
                    </span>
                    <span className="text-xs px-2 py-0.5 rounded bg-cedar-50 text-cedar-900 border border-cedar-100">
                      Zone: {ds.zone_state === 'raw_and_harmonized' ? 'Raw + Harmonized' : 'Raw Only'}
                    </span>
                  </div>
                  <h3 className="text-2xl font-serif font-medium text-stone-900 mt-2">{ds.title}</h3>
                  <p className="text-sm text-stone-600 mt-1">{ds.plain_summary}</p>
                  <div className="flex flex-wrap gap-1.5 mt-3">
                    {(ds.tk_bc_labels || []).map((lbl: any) => (
                      <span
                        key={lbl.code}
                        title={lbl.community_text}
                        className="inline-flex items-center gap-1 text-[11px] font-mono bg-amber-50/80 text-amber-950 border border-amber-200 px-2 py-0.5 rounded"
                      >
                        <Tag className="w-3 h-3" /> {lbl.code} · {lbl.name}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => toggleSampleInspect(ds.id)}
                    className="text-xs font-medium px-3 py-1.5 rounded border border-stone-300 hover:bg-stone-100"
                  >
                    {expandedDatasetId === ds.id
                      ? 'Hide Samples'
                      : `Inspect Samples (${ds.sample_count})`}
                  </button>
                  {canEditGovernance && (
                    <button
                      onClick={() =>
                        apiDownloadBlob(
                          `/api/datasets/${ds.id}/raw-download`,
                          auth,
                          `${ds.project_id}_FAIReSheets.xlsx`
                        )
                      }
                      className="inline-flex items-center gap-1 text-xs font-medium px-3 py-1.5 rounded border border-stone-300 hover:bg-stone-100"
                    >
                      <Download className="w-3.5 h-3.5" /> Steward Raw .xlsx
                    </button>
                  )}
                  {canEditGovernance && ds.zone_state !== 'raw_and_harmonized' && (
                    <button
                      onClick={async () => {
                        try {
                          await apiFetch(`/api/datasets/${ds.id}/harmonize`, auth, { method: 'POST' });
                          onRefresh();
                        } catch (e: any) {
                          setBanner({ type: 'err', text: e.message });
                        }
                      }}
                      className="inline-flex items-center gap-1 text-xs font-medium px-3 py-1.5 rounded border border-cedar-700 text-cedar-800 hover:bg-cedar-50"
                    >
                      <RefreshCw className="w-3.5 h-3.5" /> Harmonize
                    </button>
                  )}
                </div>
              </div>

              {/* Steward Governance Controls */}
              {canEditGovernance && (
                <div className="bg-stonebg border border-stone-200 rounded-md p-4 space-y-4">
                  <div className="text-xs font-semibold uppercase tracking-wider text-stone-600">
                    Release or Restrict Dataset Access (Logged to Community Ledger)
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-stone-700 mb-1">
                        Consent Tier
                      </label>
                      <select
                        value={form.consent_tier}
                        onChange={(e) =>
                          setEditForms({
                            ...editForms,
                            [ds.id]: { ...form, consent_tier: e.target.value },
                          })
                        }
                        className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-sm bg-white"
                      >
                        <option value="closed">1. Closed — Community Only</option>
                        <option value="request">2. Request — Reviewed Workspace Access</option>
                        <option value="derived_only">3. Derived Only — Aggregated & Coarsened</option>
                        <option value="open_with_attribution">
                          4. Open with Attribution — Publishable with Labels
                        </option>
                      </select>
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-stone-700 mb-1">
                        External Map Precision Override
                      </label>
                      <select
                        value={form.external_precision_override}
                        onChange={(e) =>
                          setEditForms({
                            ...editForms,
                            [ds.id]: { ...form, external_precision_override: e.target.value },
                          })
                        }
                        className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-sm bg-white"
                      >
                        <option value="">Use Tier Default (10 km grid / withheld)</option>
                        <option value="1km_grid">1 km Grid (~0.01°)</option>
                        <option value="10km_grid">10 km Grid (~0.1°)</option>
                        <option value="watershed_centroid">Watershed Centroid (±25 km)</option>
                        <option value="withheld">Completely Withheld</option>
                      </select>
                    </div>

                    <div>
                      <label className="block text-xs font-medium text-stone-700 mb-1">
                        Sovereignty Statement
                      </label>
                      <input
                        type="text"
                        value={form.sovereignty_label}
                        onChange={(e) =>
                          setEditForms({
                            ...editForms,
                            [ds.id]: { ...form, sovereignty_label: e.target.value },
                          })
                        }
                        className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-sm bg-white"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-stone-700 mb-1">
                      Local Contexts TK & BC Labels
                    </label>
                    <div className="flex flex-wrap gap-2">
                      {catalogLabels.map((lbl) => {
                        const checked = form.label_codes?.includes(lbl.code);
                        return (
                          <label
                            key={lbl.code}
                            className={`inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded border cursor-pointer ${
                              checked
                                ? 'bg-cedar-800 text-white border-cedar-800'
                                : 'bg-white text-stone-700 border-stone-300'
                            }`}
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) => {
                                const next = e.target.checked
                                  ? [...form.label_codes, lbl.code]
                                  : form.label_codes.filter((c: string) => c !== lbl.code);
                                setEditForms({
                                  ...editForms,
                                  [ds.id]: { ...form, label_codes: next },
                                });
                              }}
                              className="sr-only"
                            />
                            <span className="font-mono">{lbl.code}</span> · {lbl.name.split(' (')[0]}
                          </label>
                        );
                      })}
                    </div>
                  </div>

                  <div className="flex flex-col sm:flex-row gap-2">
                    <input
                      type="text"
                      placeholder="Plain-language reason for changing access or labels..."
                      value={form.reason}
                      onChange={(e) =>
                        setEditForms({ ...editForms, [ds.id]: { ...form, reason: e.target.value } })
                      }
                      className="flex-1 border border-stone-300 rounded px-3 py-1.5 text-sm bg-white"
                    />
                    <button
                      type="button"
                      onClick={() => handleSaveDatasetGovernance(ds.id)}
                      className="bg-cedar-800 hover:bg-cedar-900 text-white text-sm font-medium px-4 py-1.5 rounded"
                    >
                      Apply Governance Update
                    </button>
                  </div>

                  {/* Community-Initiated OBIS/GBIF Release + Emergency Revocation */}
                  <div className="pt-3 border-t border-stone-200 grid grid-cols-1 lg:grid-cols-2 gap-4">
                    <div className="space-y-1.5">
                      <div className="text-xs font-medium text-stone-800 flex items-center gap-1.5">
                        <Globe className="w-3.5 h-3.5 text-cedar-800" /> Community-Initiated OBIS / GBIF
                        Release (Starts Gate 3 Review)
                      </div>
                      <div className="flex gap-2">
                        <input
                          type="text"
                          placeholder="Optional release note for DAUC & Council..."
                          value={publishNotes[ds.id] || ''}
                          onChange={(e) =>
                            setPublishNotes({ ...publishNotes, [ds.id]: e.target.value })
                          }
                          className="flex-1 border border-stone-300 rounded px-2.5 py-1 text-xs bg-white"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            handleInitiateGate3Publish(ds, 'obis_and_gbif_dwca_release')
                          }
                          className="bg-emerald-800 hover:bg-emerald-900 text-white text-xs font-medium px-3 py-1.5 rounded whitespace-nowrap"
                        >
                          Start OBIS & GBIF Gate 3 Release
                        </button>
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      <div className="text-xs font-medium text-red-900 flex items-center gap-1.5">
                        <ShieldOff className="w-3.5 h-3.5 text-red-700" /> Revoke Access & Issue Takedown
                        Manifest
                      </div>
                      <div className="flex gap-2">
                        <input
                          type="text"
                          placeholder="Reason for revocation & takedown notice..."
                          value={revokeReason[ds.id] || ''}
                          onChange={(e) =>
                            setRevokeReason({ ...revokeReason, [ds.id]: e.target.value })
                          }
                          className="flex-1 border border-red-200 rounded px-2.5 py-1 text-xs bg-white"
                        />
                        <button
                          type="button"
                          onClick={() => handleRevokeDataset(ds.id)}
                          className="bg-red-800 hover:bg-red-900 text-white text-xs font-medium px-3 py-1.5 rounded whitespace-nowrap"
                        >
                          Revoke & Takedown
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* Expandable Sample List */}
              {expandedDatasetId === ds.id && datasetDetail && (
                <div className="border border-stone-200 rounded-md overflow-hidden">
                  <div className="bg-stone-50 px-4 py-2.5 border-b border-stone-200 text-xs font-medium text-stone-700 flex justify-between">
                    <span>
                      Samples ({datasetDetail.samples.length}) · FAIRe Completeness:{' '}
                      {datasetDetail.dataset.faire_validation_report?.completeness_percent}%
                    </span>
                    <span>Click sensitivity toggle to protect/unprotect individual stations</span>
                  </div>
                  <div className="overflow-x-auto max-h-64">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-white border-b border-stone-200 text-stone-500">
                        <tr>
                          <th className="px-3 py-2">Sample ID</th>
                          <th className="px-3 py-2">Date</th>
                          <th className="px-3 py-2">Locality & Habitat</th>
                          <th className="px-3 py-2">Exact Coordinates</th>
                          <th className="px-3 py-2">Cultural Protection</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-stone-100">
                        {datasetDetail.samples.map((s: any) => (
                          <tr key={s.id} className={s.culturally_sensitive ? 'bg-amber-50/70' : ''}>
                            <td className="px-3 py-2 font-mono font-medium">{s.samp_name}</td>
                            <td className="px-3 py-2 font-mono">{s.event_date}</td>
                            <td className="px-3 py-2">
                              {s.geo_loc_name} · <span className="text-stone-500">{s.habitat}</span>
                            </td>
                            <td className="px-3 py-2 font-mono">
                              {s.decimal_latitude}, {s.decimal_longitude}
                            </td>
                            <td className="px-3 py-2">
                              <button
                                disabled={!canEditGovernance}
                                onClick={() => handleToggleSampleSensitive(s)}
                                className={`px-2 py-0.5 rounded border text-[11px] font-medium ${
                                  s.culturally_sensitive
                                    ? 'bg-amber-200 border-amber-400 text-amber-950'
                                    : 'bg-stone-100 border-stone-300 text-stone-700'
                                }`}
                              >
                                {s.culturally_sensitive
                                  ? 'Culturally Sensitive (Restricted)'
                                  : 'Standard Station'}
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* FAIReSheets Workbook Ingest Panel */}
      {canEditGovernance && (
        <div className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <div>
              <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
                <FileSpreadsheet className="w-5 h-5 text-cedar-800" /> Register New eDNA Dataset
                (FAIReSheets Workbook Ingest)
              </h3>
              <p className="text-xs text-stone-600 mt-0.5">
                Upload a NOAA AOML FAIReSheets-compatible Excel workbook (
                <code className="font-mono">projectMetadata</code>,{' '}
                <code className="font-mono">sampleMetadata</code>,{' '}
                <code className="font-mono">detections</code>). Validates mandatory FAIRe terms and
                stores the raw file in our community&apos;s isolated <code className="font-mono">raw/</code>{' '}
                folder.
              </p>
            </div>
            <a
              href="/api/datasets/template/fairesheets.xlsx"
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-2 rounded border border-cedar-700 text-cedar-800 hover:bg-cedar-50 whitespace-nowrap"
            >
              <Download className="w-3.5 h-3.5" /> Download Sample FAIReSheets .xlsx
            </a>
          </div>

          <form onSubmit={handleIngestSubmit} className="grid grid-cols-1 md:grid-cols-5 gap-3 items-end">
            <div>
              <label className="block text-xs font-medium text-stone-700 mb-1">
                FAIReSheets Workbook (.xlsx)
              </label>
              <input
                type="file"
                accept=".xlsx"
                onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                className="w-full text-xs border border-stone-300 rounded p-1.5 bg-stonebg"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-700 mb-1">
                Initial Consent Tier
              </label>
              <select
                value={uploadTier}
                onChange={(e) => setUploadTier(e.target.value)}
                className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-sm bg-stonebg"
              >
                <option value="closed">Closed — Community Only</option>
                <option value="request">Request — Reviewed Access</option>
                <option value="derived_only">Derived Only</option>
                <option value="open_with_attribution">Open with Attribution</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-700 mb-1">
                Local Contexts Label Codes
              </label>
              <input
                type="text"
                value={uploadCodes}
                onChange={(e) => setUploadCodes(e.target.value)}
                className="w-full font-mono text-xs border border-stone-300 rounded px-2.5 py-2 bg-stonebg"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-700 mb-1">
                Override Project ID (optional)
              </label>
              <input
                type="text"
                placeholder="Uses sheet project_id if blank"
                value={overrideProjectId}
                onChange={(e) => setOverrideProjectId(e.target.value)}
                className="w-full font-mono text-xs border border-stone-300 rounded px-2.5 py-2 bg-stonebg"
              />
            </div>
            <div className="flex items-center gap-2">
              <label className="inline-flex items-center gap-1.5 text-xs text-stone-700 whitespace-nowrap">
                <input
                  type="checkbox"
                  checked={validateOnly}
                  onChange={(e) => setValidateOnly(e.target.checked)}
                />
                Validate only
              </label>
              <button
                type="submit"
                className="flex-1 inline-flex items-center justify-center gap-1.5 bg-cedar-800 hover:bg-cedar-900 text-white text-sm font-medium px-4 py-1.5 rounded"
              >
                <Upload className="w-4 h-4" /> Ingest
              </button>
            </div>
          </form>

          {ingestResult && (
            <div className="bg-stonebg border border-stone-200 rounded p-4 text-xs space-y-1.5">
              <div className="font-semibold text-stone-900">
                FAIRe Validation Report —{' '}
                {ingestResult.validation_report.valid ? 'VALID (100% Mandatory Terms Present)' : 'GAPS FOUND'}
              </div>
              <div>
                Samples: {ingestResult.validation_report.sample_count} · Detections:{' '}
                {ingestResult.validation_report.detection_count} · Completeness:{' '}
                {ingestResult.validation_report.completeness_percent}%
              </div>
              {ingestResult.validation_report.missing_project_mandatory?.length > 0 && (
                <div className="text-red-800 flex items-center gap-1">
                  <AlertTriangle className="w-3.5 h-3.5" /> Missing mandatory project terms:{' '}
                  {ingestResult.validation_report.missing_project_mandatory.join(', ')}
                </div>
              )}
              {ingestResult.validation_report.sample_mandatory_gaps?.length > 0 && (
                <div className="text-red-800 space-y-0.5">
                  <div className="font-medium flex items-center gap-1">
                    <AlertTriangle className="w-3.5 h-3.5" /> Sample metadata gaps:
                  </div>
                  {ingestResult.validation_report.sample_mandatory_gaps.map((g: any, idx: number) => (
                    <div key={idx} className="pl-5">
                      Sample <code className="font-mono">{g.samp_name}</code>: missing{' '}
                      {g.missing_mandatory_terms.join(', ')}
                    </div>
                  ))}
                </div>
              )}
              {ingestResult.validation_report.detection_gaps?.length > 0 && (
                <div className="text-red-800 space-y-0.5">
                  <div className="font-medium flex items-center gap-1">
                    <AlertTriangle className="w-3.5 h-3.5" /> Detection table gaps:
                  </div>
                  {ingestResult.validation_report.detection_gaps.map((g: any, idx: number) => (
                    <div key={idx} className="pl-5">
                      Row {g.row}: missing {g.missing_columns.join(', ')}
                    </div>
                  ))}
                </div>
              )}
              {ingestResult.validation_report.orphan_detection_samples?.length > 0 && (
                <div className="text-red-800 flex items-center gap-1">
                  <AlertTriangle className="w-3.5 h-3.5" /> Detections reference unknown sample IDs:{' '}
                  {ingestResult.validation_report.orphan_detection_samples.join(', ')}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
