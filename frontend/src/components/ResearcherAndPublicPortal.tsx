import React, { useEffect, useState } from 'react';
import { BookOpen, Lock, Send, ShieldAlert, Sparkles, Tag } from 'lucide-react';
import { AuthState, Persona, apiDownloadBlob, apiFetch, TIER_LABELS } from '../api';

interface Props {
  auth: AuthState;
  actor: Persona | null;
}

export const ResearcherAndPublicPortal: React.FC<Props> = ({ auth, actor }) => {
  const [catalogue, setCatalogue] = useState<any>(null);
  const [federated, setFederated] = useState<any>(null);
  const [myRequests, setMyRequests] = useState<any[]>([]);
  const [workspaces, setWorkspaces] = useState<any[]>([]);
  const [activeWorkspaceAnalysis, setActiveWorkspaceAnalysis] = useState<any>(null);

  // Gate 1 form
  const [g1Title, setG1Title] = useState('');
  const [g1Group, setG1Group] = useState(actor?.research_group || 'Group B');
  const [g1Datasets, setG1Datasets] = useState<string[]>([]);
  const [g1Paragraph, setG1Paragraph] = useState('');

  // Gate 2 form
  const [g2Methods, setG2Methods] = useState('');
  const [g2Scope, setG2Scope] = useState('');
  const [g2Benefit, setG2Benefit] = useState('');
  const [g2Reciprocity, setG2Reciprocity] = useState('');

  // Workspace Gate 3 & Report-back forms
  const [prodTitle, setProdTitle] = useState('');
  const [prodOverview, setProdOverview] = useState('');
  const [repTitle, setRepTitle] = useState('');
  const [repFindings, setRepFindings] = useState('');
  const [repBenefit, setRepBenefit] = useState('');

  const [alert, setAlert] = useState<{ ok: boolean; text: string } | null>(null);

  async function refreshPortal() {
    const [cat, fed] = await Promise.all([
      apiFetch('/api/public/catalogue', auth),
      apiFetch('/api/federation/catalogue', auth),
    ]);
    setCatalogue(cat);
    setFederated(fed);
    if (actor) {
      const [reqs, ws] = await Promise.all([
        apiFetch('/api/requests', auth),
        apiFetch('/api/workspaces', auth),
      ]);
      setMyRequests(reqs.requests || []);
      setWorkspaces(ws.workspaces || []);
    } else {
      setMyRequests([]);
      setWorkspaces([]);
    }
  }

  useEffect(() => {
    setActiveWorkspaceAnalysis(null);
    setG1Group(actor?.research_group || 'Group B');
    refreshPortal().catch((e) => setAlert({ ok: false, text: e.message }));
  }, [auth, actor]);

  async function handleSubmitGate1(e: React.FormEvent) {
    e.preventDefault();
    if (!catalogue?.datasets?.[0]) return;
    const communityId = catalogue.datasets[0].governing_community.id;
    try {
      await apiFetch('/api/requests/gate1', auth, {
        method: 'POST',
        body: JSON.stringify({
          community_id: communityId,
          project_title: g1Title,
          research_group_name: g1Group,
          dataset_ids: g1Datasets.length ? g1Datasets : [catalogue.datasets[0].dataset_id],
          initial_summary_paragraph: g1Paragraph,
        }),
      });
      setAlert({
        ok: true,
        text: 'Submitted Gate 1 Initial Research Request! Program Coordinators will review fit.',
      });
      setG1Title('');
      setG1Paragraph('');
      await refreshPortal();
    } catch (err: any) {
      setAlert({ ok: false, text: err.message });
    }
  }

  async function handleSubmitGate2(reqId: string) {
    try {
      await apiFetch(`/api/requests/${reqId}/gate2-submit`, auth, {
        method: 'POST',
        body: JSON.stringify({
          detailed_objectives_and_methods: g2Methods,
          requested_scope: g2Scope,
          requested_team_user_ids: actor ? [actor.id] : [],
          requested_duration_days: 180,
          benefit_sharing_statement: g2Benefit,
          reciprocity_and_reporting_plan: g2Reciprocity,
        }),
      });
      setAlert({
        ok: true,
        text: 'Submitted Gate 2 Detailed Request for Data Access & Use Committee and Tribal Nation review.',
      });
      await refreshPortal();
    } catch (err: any) {
      setAlert({ ok: false, text: err.message });
    }
  }

  async function handleOpenWorkspace(wsId: string) {
    setAlert(null);
    try {
      const res = await apiFetch(`/api/workspaces/${wsId}/analyze`, auth);
      setActiveWorkspaceAnalysis(res);
    } catch (err: any) {
      setActiveWorkspaceAnalysis(null);
      setAlert({ ok: false, text: err.message });
    }
  }

  async function handleAttemptRawDownload(dsId: string) {
    try {
      await apiDownloadBlob(`/api/datasets/${dsId}/raw-download`, auth, 'raw.xlsx');
    } catch (err: any) {
      setAlert({
        ok: false,
        text: `Enforced & Logged to Ledger: ${err.message}`,
      });
    }
  }

  async function handleSubmitWorkspaceProduct(wsId: string, commId: string) {
    try {
      await apiFetch('/api/products/gate3', auth, {
        method: 'POST',
        body: JSON.stringify({
          community_id: commId,
          workspace_id: wsId,
          product_type: 'workspace_summary_table',
          title: prodTitle,
          product_overview: prodOverview,
        }),
      });
      setAlert({
        ok: true,
        text: 'Submitted Gate 3 Research Product Request! Output stays inside workspace until DAUC & Governing Tribal Nation approve.',
      });
      setProdTitle('');
      setProdOverview('');
    } catch (err: any) {
      setAlert({ ok: false, text: err.message });
    }
  }

  async function handleReportResultsBack(reqId: string) {
    try {
      await apiFetch(`/api/requests/${reqId}/report-results`, auth, {
        method: 'POST',
        body: JSON.stringify({
          summary_title: repTitle,
          findings_plain_language: repFindings,
          community_benefit_outcomes: repBenefit,
        }),
      });
      setAlert({
        ok: true,
        text: 'Results reported back to governing community and saved in institutional memory!',
      });
      setRepTitle('');
      setRepFindings('');
      setRepBenefit('');
      await refreshPortal();
    } catch (err: any) {
      setAlert({ ok: false, text: err.message });
    }
  }

  return (
    <div className="space-y-6">
      {alert && (
        <div
          className={`px-4 py-3 rounded-md border text-sm flex justify-between ${
            alert.ok
              ? 'bg-emerald-50 border-emerald-300 text-emerald-950'
              : 'bg-red-50 border-red-300 text-red-950'
          }`}
        >
          <span>{alert.text}</span>
          <button onClick={() => setAlert(null)} className="text-xs underline ml-4">
            Dismiss
          </button>
        </div>
      )}

      {/* Public Lay Catalogue */}
      <div className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm space-y-4">
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-2">
          <div>
            <span className="text-xs font-medium uppercase tracking-wider text-cedar-800 bg-cedar-50 px-2.5 py-1 rounded border border-cedar-100">
              Public Lay Catalogue (D4I Fig. 2)
            </span>
            <h2 className="text-2xl font-serif font-medium text-stone-900 mt-2">
              Discoverable Sovereign eDNA Datasets
            </h2>
          </div>
          {federated && (
            <span className="text-xs font-mono bg-stonebg px-3 py-1.5 rounded border border-stone-200">
              Federated Node Index: {federated.listed_dataset_count} dataset(s) opted in
            </span>
          )}
        </div>
        <p className="text-sm text-stone-600">{catalogue?.lay_overview}</p>

        {catalogue?.datasets?.length === 0 && (
          <div className="bg-stonebg border border-stone-200 rounded p-6 text-center text-sm text-stone-600">
            No datasets are currently listed in the public catalogue (governing community has set mode
            to Storage Only or Closed).
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {(catalogue?.datasets || []).map((ds: any) => {
            const tInfo = TIER_LABELS[ds.consent_tier] || TIER_LABELS.request;
            return (
              <div
                key={ds.dataset_id}
                className="border border-stone-200 rounded-lg p-5 bg-stonebg space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-xs bg-white px-2 py-0.5 rounded border border-stone-200">
                    {ds.project_id} · {ds.target_marker}
                  </span>
                  <span className={`text-xs px-2 py-0.5 rounded border font-medium ${tInfo.badgeClass}`}>
                    {tInfo.title}
                  </span>
                </div>
                <h3 className="text-xl font-serif font-medium text-stone-900">{ds.title}</h3>
                <p className="text-xs text-stone-700">{ds.plain_summary}</p>
                <div className="text-xs text-stone-700 space-y-1 bg-white p-3 rounded border border-stone-200">
                  <div>
                    <strong>Governing Community:</strong> {ds.governing_community.name}
                  </div>
                  <div>
                    <strong>Elements in Dataset:</strong> {ds.element_counts.samples} physical filter
                    samples · {ds.element_counts.detections} taxonomic ASV detections
                  </div>
                  <div>
                    <strong>How Collected:</strong> {ds.how_collected}
                  </div>
                  <div>
                    <strong>FAIRe Metadata Fields Described ({ds.faire_metadata_fields_described.length}):</strong>{' '}
                    <span className="font-mono text-[11px] text-stone-600">
                      {ds.faire_metadata_fields_described.slice(0, 10).join(', ')}...
                    </span>
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(ds.tk_bc_labels || []).map((l: any) => (
                    <span
                      key={l.code}
                      className="inline-flex items-center gap-1 text-[11px] font-mono bg-amber-50 text-amber-950 border border-amber-200 px-2 py-0.5 rounded"
                    >
                      <Tag className="w-3 h-3" /> {l.code}
                    </span>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Secured Workspaces for Approved Researchers */}
      {actor && workspaces.length > 0 && (
        <div className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm space-y-4">
          <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
            <Lock className="w-5 h-5 text-cedar-800" /> Secured Virtual Research Workspaces (No Raw
            Download)
          </h3>
          <p className="text-xs text-stone-600">
            Try opening Group A&apos;s workspace as <strong>Dr. Maya Lin</strong> (individually
            approved in the signed Data Use Agreement) versus her colleague{' '}
            <strong>Dr. Evan Ross</strong> (same research group, not yet approved — blocked and logged!).
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {workspaces.map((ws) => (
              <div key={ws.id} className="border border-stone-200 rounded-md p-4 bg-stonebg space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-sm text-stone-900">{ws.workspace_name}</span>
                  <span className="font-mono text-xs px-2 py-0.5 rounded bg-white border border-stone-200">
                    {ws.status}
                  </span>
                </div>
                <div className="text-xs text-stone-600">
                  Your per-person authorization:{' '}
                  {ws.current_actor_is_approved_person ? (
                    <strong className="text-emerald-800">APPROVED INDIVIDUAL</strong>
                  ) : (
                    <strong className="text-red-800">NOT ON APPROVED PERSON LIST</strong>
                  )}
                </div>
                <div className="flex flex-wrap gap-2 pt-1">
                  <button
                    onClick={() => handleOpenWorkspace(ws.id)}
                    className="bg-cedar-800 hover:bg-cedar-900 text-white text-xs font-medium px-3 py-1.5 rounded"
                  >
                    Enter Secured Workspace
                  </button>
                  {ws.dataset_ids?.[0] && (
                    <button
                      onClick={() => handleAttemptRawDownload(ws.dataset_ids[0])}
                      className="inline-flex items-center gap-1 border border-red-300 text-red-900 bg-red-50 hover:bg-red-100 text-xs px-3 py-1.5 rounded"
                    >
                      <ShieldAlert className="w-3.5 h-3.5" /> Test Raw File Download (Blocked)
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          {activeWorkspaceAnalysis && (
            <div className="border-2 border-cedar-700 rounded-lg p-5 bg-cedar-50/30 space-y-5 mt-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-200 pb-3">
                <div>
                  <span className="text-xs font-mono uppercase bg-cedar-800 text-white px-2 py-0.5 rounded">
                    Isolated Virtual Workspace Session · Download Disabled
                  </span>
                  <h4 className="text-xl font-serif font-medium text-stone-900 mt-1">
                    {activeWorkspaceAnalysis.workspace.workspace_name}
                  </h4>
                </div>
                <span className="text-xs text-ochre-800 font-medium">
                  {activeWorkspaceAnalysis.workspace.notice}
                </span>
              </div>

              {activeWorkspaceAnalysis.datasets.map((d: any) => (
                <div key={d.dataset_id} className="bg-white border border-stone-200 rounded p-4 space-y-3">
                  <div className="flex flex-wrap justify-between gap-2">
                    <h5 className="font-serif text-lg font-medium text-stone-900">{d.title}</h5>
                    <span className="text-xs font-mono text-stone-600">
                      Permitted stations: {d.permitted_sample_count} · Sacred/Closed withheld:{' '}
                      {d.withheld_closed_sample_count} · Precision: {d.workspace_location_precision}
                    </span>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                      <div className="text-xs font-semibold text-stone-600 mb-1.5">
                        Taxonomic Read Abundance Summary
                      </div>
                      <div className="space-y-1.5">
                        {d.taxonomic_summary.slice(0, 6).map((t: any) => (
                          <div key={t.scientific_name} className="text-xs flex justify-between border-b border-stone-100 pb-1">
                            <span>
                              <em>{t.scientific_name}</em> ({t.vernacular_name})
                            </span>
                            <span className="font-mono">
                              {t.total_reads.toLocaleString()} reads ({t.samples_detected} sites)
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                    <div>
                      <div className="text-xs font-semibold text-stone-600 mb-1.5">
                        Habitat × Species Richness Matrix
                      </div>
                      <div className="space-y-1.5">
                        {d.habitat_richness.map((h: any) => (
                          <div key={h.habitat} className="text-xs bg-stonebg p-2 rounded border border-stone-200">
                            <strong>{h.habitat}:</strong> {h.species_richness} species detected
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>
              ))}

              {/* Gate 3 Output Request + Mandatory Results Report-Back */}
              {(() => {
                const wsMeta = workspaces.find(
                  (w) => w.id === activeWorkspaceAnalysis.workspace.id
                );
                if (!wsMeta) return null;
                return (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
                    <div className="bg-white border border-stone-200 rounded p-4 space-y-2">
                      <div className="text-xs font-semibold uppercase tracking-wider text-cedar-800 flex items-center gap-1">
                        <Sparkles className="w-3.5 h-3.5" /> Request Gate 3 Output Export (Chart / Summary
                        Table)
                      </div>
                      <input
                        type="text"
                        placeholder="Output title (e.g., Riffle vs. Pool Richness Summary Table)"
                        value={prodTitle}
                        onChange={(e) => setProdTitle(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs"
                      />
                      <textarea
                        rows={2}
                        placeholder="Describe exact summary numbers/chart requested to leave the workspace..."
                        value={prodOverview}
                        onChange={(e) => setProdOverview(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs"
                      />
                      <button
                        onClick={() => handleSubmitWorkspaceProduct(wsMeta.id, wsMeta.community_id)}
                        className="bg-cedar-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        Submit Gate 3 Product Request
                      </button>
                    </div>

                    <div className="bg-white border border-stone-200 rounded p-4 space-y-2">
                      <div className="text-xs font-semibold uppercase tracking-wider text-emerald-900 flex items-center gap-1">
                        <BookOpen className="w-3.5 h-3.5" /> Report Findings Back to Community
                      </div>
                      <input
                        type="text"
                        placeholder="Brief title..."
                        value={repTitle}
                        onChange={(e) => setRepTitle(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs"
                      />
                      <input
                        type="text"
                        placeholder="Plain-language findings for Tribal stewardship..."
                        value={repFindings}
                        onChange={(e) => setRepFindings(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs"
                      />
                      <input
                        type="text"
                        placeholder="Community reciprocity / benefit delivered..."
                        value={repBenefit}
                        onChange={(e) => setRepBenefit(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1.5 text-xs"
                      />
                      <button
                        onClick={() => handleReportResultsBack(wsMeta.request_id)}
                        className="bg-emerald-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        Submit Results Report-Back
                      </button>
                    </div>
                  </div>
                );
              })()}
            </div>
          )}
        </div>
      )}

      {/* Submit Gate 1 Initial Request & Track Decision Status */}
      {actor ? (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <form
            onSubmit={handleSubmitGate1}
            className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm space-y-3"
          >
            <h3 className="text-xl font-serif font-medium text-stone-900 flex items-center gap-2">
              <Send className="w-4 h-4 text-cedar-800" /> Submit Gate 1 Initial Research Request
            </h3>
            <p className="text-xs text-stone-600">
              Start with one short paragraph covering purpose, key objectives, and general approach. If
              Program Coordinators confirm fit, you will be invited to submit a Gate 2 Detailed Request.
            </p>
            <input
              type="text"
              required
              placeholder="Project title..."
              value={g1Title}
              onChange={(e) => setG1Title(e.target.value)}
              className="w-full border border-stone-300 rounded px-3 py-1.5 text-sm"
            />
            <input
              type="text"
              required
              placeholder="Research group name (e.g., Group B)..."
              value={g1Group}
              onChange={(e) => setG1Group(e.target.value)}
              className="w-full border border-stone-300 rounded px-3 py-1.5 text-sm"
            />
            <div className="space-y-1">
              <div className="text-xs font-medium text-stone-700">Requested Dataset(s):</div>
              {(catalogue?.datasets || []).map((d: any) => (
                <label key={d.dataset_id} className="flex items-center gap-2 text-xs text-stone-800">
                  <input
                    type="checkbox"
                    checked={g1Datasets.includes(d.dataset_id)}
                    onChange={(e) =>
                      setG1Datasets(
                        e.target.checked
                          ? [...g1Datasets, d.dataset_id]
                          : g1Datasets.filter((x) => x !== d.dataset_id)
                      )
                    }
                  />
                  {d.title} ({d.consent_tier})
                </label>
              ))}
            </div>
            <textarea
              rows={3}
              required
              placeholder="One short paragraph: purpose, key objectives, and general approach..."
              value={g1Paragraph}
              onChange={(e) => setG1Paragraph(e.target.value)}
              className="w-full border border-stone-300 rounded px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="bg-cedar-800 hover:bg-cedar-900 text-white text-sm font-medium px-4 py-2 rounded"
            >
              Submit Gate 1 Fit Check
            </button>
          </form>

          {/* Researcher Application Status Tracker */}
          <div className="bg-white border border-stone-200 rounded-lg p-6 shadow-sm space-y-3">
            <h3 className="text-xl font-serif font-medium text-stone-900">
              My Data-Use Requests & Gate Status ({myRequests.length})
            </h3>
            {myRequests.map((r) => (
              <div key={r.id} className="border border-stone-200 rounded p-3.5 bg-stonebg space-y-2">
                <div className="flex justify-between items-center">
                  <span className="font-medium text-sm text-stone-900">{r.project_title}</span>
                  <span className="font-mono text-xs px-2 py-0.5 rounded bg-white border border-stone-200">
                    {r.status}
                  </span>
                </div>
                <p className="text-xs text-stone-600">{r.initial_summary_paragraph}</p>

                {(r.status === 'gate1_approved_awaiting_detailed' ||
                  r.status === 'gate2_changes_requested') &&
                  r.requester_user_id === actor.id && (
                    <div className="bg-white border border-cedar-700 rounded p-3 space-y-2 mt-2">
                      <div className="text-xs font-semibold text-cedar-900">
                        Invited to Submit Gate 2 Detailed Research Request:
                      </div>
                      <input
                        type="text"
                        placeholder="Detailed objectives and in-workspace methods..."
                        value={g2Methods}
                        onChange={(e) => setG2Methods(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1 text-xs"
                      />
                      <input
                        type="text"
                        placeholder="Requested scope (e.g., coarsened 1 km presence summary)..."
                        value={g2Scope}
                        onChange={(e) => setG2Scope(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1 text-xs"
                      />
                      <input
                        type="text"
                        placeholder="Direct community benefit-sharing commitment..."
                        value={g2Benefit}
                        onChange={(e) => setG2Benefit(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1 text-xs"
                      />
                      <input
                        type="text"
                        placeholder="Reciprocity and reporting-back plan..."
                        value={g2Reciprocity}
                        onChange={(e) => setG2Reciprocity(e.target.value)}
                        className="w-full border border-stone-300 rounded px-2.5 py-1 text-xs"
                      />
                      <button
                        onClick={() => handleSubmitGate2(r.id)}
                        className="bg-cedar-800 text-white text-xs font-medium px-3 py-1.5 rounded"
                      >
                        Submit Gate 2 Proposal
                      </button>
                    </div>
                  )}
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="bg-white border border-stone-200 rounded-lg p-6 text-center text-sm text-stone-600">
          Sign in with Keycloak OIDC (or pick a Researcher persona in the top bar) to submit a Gate 1
          Initial Research Request or enter an approved Secured Workspace.
        </div>
      )}
    </div>
  );
};
