/** A code from the part of the address after the #, which browsers never send to a server. It is
 * kept in this tab while the guest signs in, so it does not travel in the sign-in address. */
export function codeFromAddress(name: "t" | "code"): string | null {
  const key = `diyneco.${name}`;
  const found = new URLSearchParams(window.location.hash.slice(1)).get(name);
  try {
    if (found) sessionStorage.setItem(key, found);
    return found ?? sessionStorage.getItem(key);
  } catch {
    return found; // storage can be switched off; the guest then scans again after signing in
  }
}

export function forgetCode(name: "t" | "code"): void {
  try {
    sessionStorage.removeItem(`diyneco.${name}`);
  } catch {
    // nothing was kept
  }
}
