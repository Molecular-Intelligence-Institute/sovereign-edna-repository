export interface Persona {
  id: string;
  username: string;
  display_name: string;
  organization: string;
  research_group: string | null;
  community_id: string | null;
  roles: string[];
}

export interface KeycloakConfig {
  url: string;
  realm: string;
  client_id: string;
  google_idp_alias: string;
}

export interface AuthState {
  bearerToken: string | null;
  demoUsername: string | null;
}

const STORAGE_KEY = 'ntvedna_auth_state';

export function loadAuthState(): AuthState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw);
  } catch {
    // ignore
  }
  return { bearerToken: null, demoUsername: 'steward_nadia' };
}

export function saveAuthState(state: AuthState) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
}

export function buildAuthHeaders(auth: AuthState): Record<string, string> {
  const headers: Record<string, string> = {};
  if (auth.bearerToken) {
    headers['Authorization'] = `Bearer ${auth.bearerToken}`;
  } else if (auth.demoUsername) {
    headers['X-Demo-User'] = auth.demoUsername;
  }
  return headers;
}

export async function apiFetch<T = any>(
  path: string,
  auth: AuthState,
  init: RequestInit = {}
): Promise<T> {
  const headers: Record<string, string> = {
    ...buildAuthHeaders(auth),
    ...(init.headers as Record<string, string> | undefined),
  };
  if (init.body && !(init.body instanceof FormData) && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  const resp = await fetch(path, { ...init, headers });
  if (!resp.ok) {
    let errText = `HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      errText = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || body);
    } catch {
      errText = await resp.text();
    }
    throw new Error(errText);
  }
  return resp.json();
}

export async function apiDownloadBlob(path: string, auth: AuthState, filename: string) {
  const resp = await fetch(path, { headers: buildAuthHeaders(auth) });
  if (!resp.ok) {
    let msg = `Download blocked (${resp.status})`;
    try {
      const b = await resp.json();
      msg = b.detail || msg;
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// --- Keycloak OIDC Authorization Code + PKCE Helpers ---
function base64UrlEncode(buf: Uint8Array): string {
  return btoa(String.fromCharCode(...buf))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

export async function startKeycloakOidcLogin(kc: KeycloakConfig, idpHint?: string) {
  const verifierBytes = new Uint8Array(32);
  crypto.getRandomValues(verifierBytes);
  const verifier = base64UrlEncode(verifierBytes);
  sessionStorage.setItem('kc_pkce_verifier', verifier);

  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  const challenge = base64UrlEncode(new Uint8Array(digest));

  const redirectUri = `${window.location.origin}/`;
  const params = new URLSearchParams({
    client_id: kc.client_id,
    response_type: 'code',
    scope: 'openid profile email',
    redirect_uri: redirectUri,
    code_challenge: challenge,
    code_challenge_method: 'S256',
  });
  if (idpHint) {
    params.set('kc_idp_hint', idpHint);
  }
  window.location.href = `${kc.url}/realms/${kc.realm}/protocol/openid-connect/auth?${params.toString()}`;
}

export async function completeKeycloakCallbackIfPresent(kc: KeycloakConfig): Promise<string | null> {
  const url = new URL(window.location.href);
  const code = url.searchParams.get('code');
  const verifier = sessionStorage.getItem('kc_pkce_verifier');
  if (!code || !verifier) return null;

  url.searchParams.delete('code');
  url.searchParams.delete('session_state');
  url.searchParams.delete('iss');
  window.history.replaceState({}, document.title, url.pathname);
  sessionStorage.removeItem('kc_pkce_verifier');

  const body = new URLSearchParams({
    grant_type: 'authorization_code',
    client_id: kc.client_id,
    code,
    redirect_uri: `${window.location.origin}/`,
    code_verifier: verifier,
  });

  const resp = await fetch(`${kc.url}/realms/${kc.realm}/protocol/openid-connect/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  });
  if (!resp.ok) {
    throw new Error('Failed to exchange Keycloak OIDC code for token.');
  }
  const tok = await resp.json();
  return tok.access_token || null;
}

export const TIER_LABELS: Record<string, { title: string; badgeClass: string; shortDesc: string }> = {
  closed: {
    title: 'Closed — Community Only',
    badgeClass: 'bg-stone-200 text-stone-800 border-stone-300',
    shortDesc: 'Only authorized community members can see or use this dataset.',
  },
  request: {
    title: 'Request — Reviewed Research Access',
    badgeClass: 'bg-amber-50 text-amber-900 border-amber-300',
    shortDesc: 'Summary listed; outside researchers need 3-gate approval to work inside a locked workspace.',
  },
  derived_only: {
    title: 'Derived Only — Coarsened Summaries',
    badgeClass: 'bg-sky-50 text-sky-900 border-sky-300',
    shortDesc: 'Aggregated species counts and coarsened maps only; sample IDs and sequences never leave.',
  },
  open_with_attribution: {
    title: 'Open with Attribution & Labels',
    badgeClass: 'bg-emerald-50 text-emerald-900 border-emerald-300',
    shortDesc: 'Community may publish coarsened occurrences to OBIS/GBIF (after Gate 3) with TK/BC Labels.',
  },
};
