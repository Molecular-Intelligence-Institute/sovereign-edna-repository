import React, { useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  Compass,
  Database,
  Inbox,
  KeyRound,
  LayoutDashboard,
  LogOut,
  MapPin,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import {
  AuthState,
  KeycloakConfig,
  Persona,
  apiFetch,
  completeKeycloakCallbackIfPresent,
  loadAuthState,
  saveAuthState,
  startKeycloakOidcLogin,
} from './api';
import { DatasetsAndIngestTab } from './components/DatasetsAndIngestTab';
import { EcosystemGovernanceTab } from './components/EcosystemGovernanceTab';
import { LedgerTimelineTab } from './components/LedgerTimelineTab';
import { RequestInboxTab } from './components/RequestInboxTab';
import { ResearcherAndPublicPortal } from './components/ResearcherAndPublicPortal';
import { SideBySideMap } from './components/SideBySideMap';
import { StewardOverviewTab } from './components/StewardOverviewTab';

type TabKey = 'overview' | 'datasets' | 'inbox' | 'ecosystem' | 'map' | 'ledger' | 'portal';

export const App: React.FC = () => {
  const [auth, setAuth] = useState<AuthState>(() => loadAuthState());
  const [kcConfig, setKcConfig] = useState<KeycloakConfig | null>(null);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [actor, setActor] = useState<Persona | null>(null);
  const [overview, setOverview] = useState<any>(null);
  const [activeTab, setActiveTab] = useState<TabKey>('overview');
  const [authError, setAuthError] = useState<string | null>(null);

  const loadSessionAndOverview = useCallback(async (currentAuth: AuthState) => {
    const cfg = await apiFetch('/api/auth/config', currentAuth);
    setKcConfig(cfg.keycloak);
    setPersonas(cfg.personas || []);

    const me = cfg.current_actor
      ? {
          id: cfg.current_actor.user_id,
          username: cfg.current_actor.username,
          display_name: cfg.current_actor.display_name,
          organization: cfg.current_actor.organization,
          research_group: cfg.current_actor.research_group,
          community_id: cfg.current_actor.community_id,
          roles: cfg.current_actor.roles || [],
        }
      : null;
    setActor(me);

    const govRoles = new Set([
      'data_steward',
      'tribal_decision_maker',
      'viewer',
      'program_coordinator',
      'dauc_member',
      'tcec_member',
      'dag_advisor',
      'tag_advisor',
    ]);
    const hasGovAccess = me?.roles?.some((r: string) => govRoles.has(r));

    if (hasGovAccess) {
      try {
        const ov = await apiFetch('/api/community/overview', currentAuth);
        setOverview(ov);
      } catch {
        setOverview(null);
      }
    } else {
      setOverview(null);
      setActiveTab('portal');
    }
  }, []);

  useEffect(() => {
    apiFetch('/api/auth/config', auth)
      .then(async (cfg) => {
        if (cfg.keycloak) {
          const token = await completeKeycloakCallbackIfPresent(cfg.keycloak);
          if (token) {
            const nextAuth: AuthState = { bearerToken: token, demoUsername: null };
            saveAuthState(nextAuth);
            setAuth(nextAuth);
            return;
          }
        }
        await loadSessionAndOverview(auth);
      })
      .catch((e) => setAuthError(e.message));
  }, []);

  useEffect(() => {
    loadSessionAndOverview(auth).catch((e) => setAuthError(e.message));
  }, [auth, loadSessionAndOverview]);

  function handleSelectPersona(username: string) {
    const next: AuthState = {
      bearerToken: null,
      demoUsername: username || null,
    };
    saveAuthState(next);
    setAuth(next);
    if (!username || username.startsWith('researcher_')) {
      setActiveTab('portal');
    } else if (username === 'coordinator_jordan' || username === 'dauc_leilani') {
      setActiveTab('inbox');
    } else {
      setActiveTab('overview');
    }
  }

  const roles = new Set(actor?.roles || []);
  const canEditGovernance = roles.has('data_steward') || roles.has('tribal_decision_maker');
  const isCommunityMember =
    canEditGovernance || roles.has('viewer');
  const isGovernanceOrCommittee =
    isCommunityMember ||
    roles.has('program_coordinator') ||
    roles.has('dauc_member') ||
    roles.has('tcec_member');

  const roleSummary = (() => {
    if (!actor) {
      return {
        badge: 'Public Visitor (Unauthenticated)',
        canSee:
          'Public Lay Catalogue only: dataset titles, sample/ASV counts, FAIRe metadata field names, collection methods, and Local Contexts TK/BC Labels.',
        cannotSee:
          'Zero GPS coordinates, zero sample IDs, zero raw DNA sequences, no workspace access, and cannot submit requests until signed in.',
      };
    }
    if (canEditGovernance) {
      return {
        badge: 'Admin / Community Data Steward & Tribal Decision Maker',
        canSee:
          'Full sovereign view: upload FAIRe data sources, download raw .xlsx files, view exact GPS coordinates (including sacred sites), edit consent tiers & JSON policy rules, render final Gate 2/3 decisions, initiate OBIS/GBIF releases, revoke access, sync SFTP backups, and export signed PDF/JSON ledger audits.',
        cannotSee: 'No restrictions inside your own community deployment.',
      };
    }
    if (roles.has('viewer')) {
      return {
        badge: 'Community Internal Viewer (e.g., Tribal Fisheries Biologist)',
        canSee:
          'Read-only community dashboard, exact internal vs. public map comparison, request history, and signed audit ledger.',
        cannotSee:
          'Cannot change consent tiers/policies, cannot approve requests, and cannot download raw FAIRe workbooks.',
      };
    }
    if (roles.has('program_coordinator') || roles.has('dauc_member')) {
      return {
        badge: 'Governance Reviewer (Coordinator / Data Access & Use Committee)',
        canSee:
          '3-Gate Review Inbox (triage Gate 1 or vote on Gate 2/3 requests), governance overview, and signed audit ledger.',
        cannotSee:
          'Cannot override final Tribal Nation decisions, cannot download community raw files, and cannot see community-internal exact sacred site maps.',
      };
    }
    return {
      badge: 'External Researcher User',
      canSee:
        'Discoverable catalogue summaries, submit Gate 1/2 data-use requests, report findings back, and — ONLY if individually named on an executed Gate 2 Agreement — analyze preloaded summaries inside a Secured Workspace.',
      cannotSee:
        'Raw file downloads are strictly disabled (403); sacred/closed stations are stripped; cannot initiate OBIS/GBIF exports; unapproved group colleagues are blocked.',
    };
  })();

  return (
    <div className="min-h-screen flex flex-col">
      {/* Mandatory Non-Adoption & Co-Design Reference Banner */}
      <div className="bg-ochre-800 text-amber-50 px-4 py-2.5 text-xs border-b border-ochre-700">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row sm:items-center gap-2">
          <span className="inline-flex items-center gap-1.5 font-semibold uppercase tracking-wider text-amber-200 whitespace-nowrap">
            <ShieldAlert className="w-4 h-4" /> Reference Proof of Concept
          </span>
          <span className="text-amber-50/95">
            No Tribal Nation or Indigenous community has adopted this software. Following Anderson,
            Tsosie et al. (<em>Nature Genetics</em> 2025), every governance default, committee queue,
            and consent tier shown here is a placeholder to be co-designed with a governing community,
            and the seed community is fictional.
          </span>
        </div>
      </div>

      {/* Main Header & Keycloak / Persona Bar */}
      <header className="bg-white border-b border-stone-200 sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 py-4 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div>
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded bg-cedar-800 text-white flex items-center justify-center font-serif font-semibold text-lg">
                S
              </div>
              <div>
                <h1 className="text-xl md:text-2xl font-serif font-medium text-stone-900 leading-tight">
                  Sovereign eDNA Data Repository
                </h1>
                <p className="text-xs text-stone-500">
                  Community-governed environmental DNA infrastructure · D4I TDR + CARE/OCAP + FAIRe
                </p>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-1.5">
              <span className="text-xs text-stone-500 font-medium">Viewing as:</span>
              <select
                value={auth.bearerToken ? '__oidc__' : auth.demoUsername || ''}
                onChange={(e) => {
                  if (e.target.value !== '__oidc__') handleSelectPersona(e.target.value);
                }}
                className="border border-stone-300 rounded-md px-2.5 py-1.5 text-xs bg-stonebg font-medium text-stone-900"
              >
                {auth.bearerToken && (
                  <option value="__oidc__">
                    Keycloak OIDC: {actor?.display_name || 'Authenticated'}
                  </option>
                )}
                <option value="">Public Visitor (Unauthenticated)</option>
                {personas.map((p) => (
                  <option key={p.username} value={p.username}>
                    {p.display_name}
                  </option>
                ))}
              </select>
            </div>

            {kcConfig && !auth.bearerToken && (
              <>
                <button
                  onClick={() => startKeycloakOidcLogin(kcConfig)}
                  className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded border border-cedar-800 text-cedar-900 hover:bg-cedar-50"
                >
                  <KeyRound className="w-3.5 h-3.5" /> Keycloak Login
                </button>
                <button
                  onClick={() => startKeycloakOidcLogin(kcConfig, kcConfig.google_idp_alias)}
                  className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded border border-stone-300 text-stone-700 hover:bg-stone-100"
                  title="Sign in via Google OAuth configured in Keycloak"
                >
                  Google OAuth
                </button>
              </>
            )}

            {auth.bearerToken && (
              <button
                onClick={() => handleSelectPersona('steward_nadia')}
                className="inline-flex items-center gap-1 text-xs text-red-800 border border-red-200 px-2.5 py-1.5 rounded hover:bg-red-50"
              >
                <LogOut className="w-3.5 h-3.5" /> Exit OIDC Token
              </button>
            )}
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="max-w-7xl mx-auto px-4 flex overflow-x-auto border-t border-stone-100 gap-1">
          {isGovernanceOrCommittee && (
            <>
              <button
                onClick={() => setActiveTab('overview')}
                className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium border-b-2 whitespace-nowrap ${
                  activeTab === 'overview'
                    ? 'border-cedar-800 text-cedar-900'
                    : 'border-transparent text-stone-600 hover:text-stone-900'
                }`}
              >
                <LayoutDashboard className="w-3.5 h-3.5" /> Steward Overview
              </button>
              <button
                onClick={() => setActiveTab('datasets')}
                className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium border-b-2 whitespace-nowrap ${
                  activeTab === 'datasets'
                    ? 'border-cedar-800 text-cedar-900'
                    : 'border-transparent text-stone-600 hover:text-stone-900'
                }`}
              >
                <Database className="w-3.5 h-3.5" /> Datasets & FAIRe Ingest
              </button>
              <button
                onClick={() => setActiveTab('inbox')}
                className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium border-b-2 whitespace-nowrap ${
                  activeTab === 'inbox'
                    ? 'border-cedar-800 text-cedar-900'
                    : 'border-transparent text-stone-600 hover:text-stone-900'
                }`}
              >
                <Inbox className="w-3.5 h-3.5" /> 3-Gate Review Inbox
                {overview?.metrics?.pending_requests + overview?.metrics?.pending_gate3_products >
                  0 && (
                  <span className="ml-1 px-1.5 py-0.2 bg-amber-200 text-amber-950 rounded-full font-mono text-[10px]">
                    {overview.metrics.pending_requests + overview.metrics.pending_gate3_products}
                  </span>
                )}
              </button>
              <button
                onClick={() => setActiveTab('ecosystem')}
                className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium border-b-2 whitespace-nowrap ${
                  activeTab === 'ecosystem'
                    ? 'border-cedar-800 text-cedar-900'
                    : 'border-transparent text-stone-600 hover:text-stone-900'
                }`}
              >
                <ShieldCheck className="w-3.5 h-3.5" /> Ecosystem &amp; Sovereignty
              </button>
              {isCommunityMember && (
                <button
                  onClick={() => setActiveTab('map')}
                  className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium border-b-2 whitespace-nowrap ${
                    activeTab === 'map'
                      ? 'border-cedar-800 text-cedar-900'
                      : 'border-transparent text-stone-600 hover:text-stone-900'
                  }`}
                >
                  <MapPin className="w-3.5 h-3.5" /> Community vs. Public Map
                </button>
              )}
              <button
                onClick={() => setActiveTab('ledger')}
                className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium border-b-2 whitespace-nowrap ${
                  activeTab === 'ledger'
                    ? 'border-cedar-800 text-cedar-900'
                    : 'border-transparent text-stone-600 hover:text-stone-900'
                }`}
              >
                <ScrollText className="w-3.5 h-3.5" /> Signed Audit Ledger
              </button>
            </>
          )}

          <button
            onClick={() => setActiveTab('portal')}
            className={`inline-flex items-center gap-1.5 px-4 py-2.5 text-xs font-medium border-b-2 whitespace-nowrap ${
              activeTab === 'portal'
                ? 'border-cedar-800 text-cedar-900'
                : 'border-transparent text-stone-600 hover:text-stone-900'
            }`}
          >
            <Compass className="w-3.5 h-3.5" /> Public Catalogue & Researcher Workspace
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 py-6">
        {/* Role Visibility Strip: Clearly explains Admin vs. User permissions */}
        <div className="mb-6 bg-white border border-stone-200 rounded-lg px-4 py-3 shadow-sm text-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="font-semibold text-cedar-900">
              Active Role View: <span className="font-mono">{roleSummary.badge}</span>
            </div>
            <div className="text-stone-700">
              <strong>What you can see &amp; do:</strong> {roleSummary.canSee}
            </div>
            <div className="text-stone-500">
              <strong>Restricted / Hidden:</strong> {roleSummary.cannotSee}
            </div>
          </div>
        </div>

        {authError && (
          <div className="mb-4 bg-red-50 border border-red-300 text-red-950 px-4 py-3 rounded text-xs">
            {authError}
          </div>
        )}

        {activeTab === 'overview' && overview && (
          <StewardOverviewTab
            auth={auth}
            overview={overview}
            onRefresh={() => loadSessionAndOverview(auth)}
            canEditGovernance={canEditGovernance}
          />
        )}

        {activeTab === 'datasets' && overview && (
          <DatasetsAndIngestTab
            auth={auth}
            overview={overview}
            onRefresh={() => loadSessionAndOverview(auth)}
            canEditGovernance={canEditGovernance}
          />
        )}

        {activeTab === 'inbox' && isGovernanceOrCommittee && (
          <RequestInboxTab
            auth={auth}
            actor={actor}
            personas={personas}
            onRefreshParent={() => loadSessionAndOverview(auth)}
          />
        )}

        {activeTab === 'ecosystem' && (
          <EcosystemGovernanceTab
            auth={auth}
            actor={actor}
            canEditGovernance={canEditGovernance}
            onRefreshOverview={() => loadSessionAndOverview(auth)}
          />
        )}

        {activeTab === 'map' && overview && isCommunityMember && (
          <SideBySideMap auth={auth} datasets={overview.datasets || []} />
        )}

        {activeTab === 'ledger' && isGovernanceOrCommittee && <LedgerTimelineTab auth={auth} />}

        {activeTab === 'portal' && <ResearcherAndPublicPortal auth={auth} actor={actor} />}
      </main>

      <footer className="border-t border-stone-200 bg-white py-4 px-4 text-xs text-stone-500 mt-10">
        <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2">
          <span className="flex items-center gap-1.5">
            <BookOpen className="w-3.5 h-3.5 text-cedar-800" /> Modeled on D4I Tribal Data Repository
            (Anderson, Tsosie et al., <em>Nature Genetics</em> 2025) · FAIRe · CARE & OCAP · Local
            Contexts
          </span>
          <span className="font-mono">Deny-by-default · Ed25519 Signed Ledger</span>
        </div>
      </footer>
    </div>
  );
};
