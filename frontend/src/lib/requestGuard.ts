/**
 * Channel-scoped AbortController registry preventing out-of-order UI updates
 * when a manager rapidly clicks posture toggles, budget chips, or brief submissions.
 */

const activeControllers = new Map<string, AbortController>();

export function nextAbortSignal(channel: string): AbortSignal {
  const prev = activeControllers.get(channel);
  if (prev) {
    prev.abort();
  }
  const controller = new AbortController();
  activeControllers.set(channel, controller);
  return controller.signal;
}

export function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === "AbortError";
}
