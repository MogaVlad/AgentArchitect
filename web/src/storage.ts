// Saved settings (theme, last plan, side bars, layers…) in the browser's local storage.
// Some browsers refuse storage, for example with all cookies blocked or a strict privacy
// extension: then reading it throws. Settings are only a convenience, so the app keeps
// working and simply doesn't remember them.

/** A saved setting, or null if there is none or the browser refuses storage. */
export function readSetting(key: string): string | null {
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

/** Saves a setting; does nothing if the browser refuses storage. */
export function saveSetting(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value)
  } catch {
    // Storage blocked or full: the setting just isn't remembered.
  }
}

/** Removes every setting this app saved (keys start with "aa-"). */
export function clearSettings(): void {
  try {
    const keys = Array.from({ length: window.localStorage.length }, (_, i) => window.localStorage.key(i))
    for (const key of keys) if (key?.startsWith('aa-')) window.localStorage.removeItem(key)
  } catch {
    // Nothing to clear if storage is blocked.
  }
}
