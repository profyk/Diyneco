/** Remembers, in this tab only, which payment the guest left for and where to come back to. It
 * decides nothing: the server asks the provider what happened. */
export type Pending = { payment: string; back: "/my-stay" | "/table" } | { booking: string };

const KEY = "diyneco.pay";

export function leaveToPay(pending: Pending, url: string): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(pending));
  } catch {
    // Private mode without storage: the return page then uses the provider's reference.
  }
  window.location.assign(url);
}

export function pendingPayment(): Pending | null {
  try {
    return JSON.parse(sessionStorage.getItem(KEY) ?? "null") as Pending | null;
  } catch {
    return null;
  }
}
