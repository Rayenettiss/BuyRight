export interface StoredTokens {
  accessToken: string;
  refreshToken: string;
}

export type SessionStatus = "loading" | "authenticated" | "unauthenticated";

const STORAGE_KEY = "buyright.session";

type Listener = () => void;

const listeners = new Set<Listener>();
let memoryTokens: StoredTokens | null = null;
let memoryRemember = false;

function notify(): void {
  listeners.forEach((listener) => listener());
}

function readFrom(storage: Storage | null): StoredTokens | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      "accessToken" in parsed &&
      "refreshToken" in parsed &&
      typeof parsed.accessToken === "string" &&
      typeof parsed.refreshToken === "string"
    ) {
      return { accessToken: parsed.accessToken, refreshToken: parsed.refreshToken };
    }
    return null;
  } catch {
    return null;
  }
}

function getLocal(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function getSession(): Storage | null {
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

function write(storage: Storage | null, tokens: StoredTokens): boolean {
  if (!storage) return false;
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify(tokens));
    return true;
  } catch {
    return false;
  }
}

function remove(storage: Storage | null): void {
  if (!storage) return;
  try {
    storage.removeItem(STORAGE_KEY);
  } catch {
    // Storage is unavailable: nothing to remove.
  }
}

/** Where the current session lives: true = localStorage (remembered). */
function isRemembered(): boolean {
  if (readFrom(getLocal())) return true;
  if (readFrom(getSession())) return false;
  return memoryRemember;
}

export function getTokens(): StoredTokens | null {
  if (typeof window === "undefined") return null;
  return readFrom(getLocal()) ?? readFrom(getSession()) ?? memoryTokens;
}

/** Stores a new session. remember = true uses localStorage, false sessionStorage. */
export function setTokens(tokens: StoredTokens, remember: boolean): void {
  if (typeof window === "undefined") return;
  remove(remember ? getSession() : getLocal());
  const stored = write(remember ? getLocal() : getSession(), tokens);
  memoryTokens = stored ? null : tokens;
  memoryRemember = remember;
  notify();
}

/** Replaces the tokens (after a refresh) in the storage the session already uses. */
export function updateTokens(tokens: StoredTokens): void {
  setTokens(tokens, isRemembered());
}

export function clearTokens(): void {
  if (typeof window === "undefined") return;
  remove(getLocal());
  remove(getSession());
  memoryTokens = null;
  notify();
}

export function getSessionStatus(): SessionStatus {
  return getTokens() ? "authenticated" : "unauthenticated";
}

export function subscribe(listener: Listener): () => void {
  listeners.add(listener);
  const onStorage = (event: StorageEvent) => {
    if (event.key === STORAGE_KEY || event.key === null) listener();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

/**
 * Id of the signed-in user (the access token's "sub"), or null.
 * Read only to notice that the account changed; the server checks the token.
 */
export function getSessionUserId(): string | null {
  const token = getTokens()?.accessToken;
  if (!token) return null;
  try {
    const payload = token.split(".")[1];
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
    const sub = (JSON.parse(json) as { sub?: unknown }).sub;
    return sub === undefined || sub === null ? null : String(sub);
  } catch {
    return null;
  }
}

/** Browser keys that belong to one account and must not leak to the next one. */
const PER_USER_KEYS = ["buyright.active_scan_job_id", "buyright:onboarding-seen"];

export function clearPerUserBrowserState(): void {
  for (const key of PER_USER_KEYS) {
    try {
      window.localStorage.removeItem(key);
    } catch {
      // Storage blocked: nothing to clear.
    }
  }
}
