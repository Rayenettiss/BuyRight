/**
 * Full-page redirect for guards (signed out, setup not finished).
 *
 * With cacheComponents, routes stay mounted (React Activity) and a client
 * router.replace() issued from an effect during a fresh load can be dropped,
 * leaving the user on a blank "Loading" page. Guards only redirect in rare
 * cases, so a real page load is the reliable choice. Clicks inside the app
 * keep using the client router.
 */
export function redirectTo(path: string): void {
  if (leavingFor === null && window.location.pathname !== path) window.location.replace(path);
}

let leavingFor: string | null = null;

/**
 * Leaves for `path` with a full page load and makes the guards stand down: used
 * when the session ends on purpose (account deleted), so the signed-out guard
 * does not send the user to a bare /login first.
 */
export function leaveTo(path: string): void {
  leavingFor = path;
  window.location.replace(path);
}
