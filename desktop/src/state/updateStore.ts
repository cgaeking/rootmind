// The update notice: whether the app may ask GitHub for a newer release
// (persisted, on by default), the release it found, and what installing it did.

import { create } from "zustand";
import { updateCheck, updateInstall } from "../api/update";
import type { Update } from "../api/update";

export const UPDATE_CHECK_KEY = "rlm.updateCheck";

/** Ask again after a day while the app keeps running. */
export const CHECK_INTERVAL_MS = 24 * 60 * 60 * 1000;

function readEnabled(): boolean {
  try {
    return localStorage.getItem(UPDATE_CHECK_KEY) !== "off";
  } catch {
    return true;
  }
}

function writeEnabled(on: boolean) {
  try {
    if (on) localStorage.removeItem(UPDATE_CHECK_KEY);
    else localStorage.setItem(UPDATE_CHECK_KEY, "off");
  } catch {
    /* storage unavailable: the choice lasts for this session only */
  }
}

/** A short line under the notice after installing did not go ahead. */
export type UpdateNote = "notVerified" | "failed";

interface UpdateState {
  enabled: boolean;
  setEnabled: (on: boolean) => void;

  /** A newer release, null while there is none (or none known). */
  available: Update | null;
  /** The version the user put off with Later (until the next start). */
  dismissed: string | null;
  installing: boolean;
  note: UpdateNote | null;

  /** Ask GitHub; quiet on failure. Does nothing while the setting is off. */
  check: () => Promise<void>;
  dismiss: () => void;
  /** Download, check and start the installer (Windows). */
  install: () => Promise<void>;
}

export const useUpdateStore = create<UpdateState>()((set, get) => ({
  enabled: readEnabled(),
  setEnabled: (on) => {
    writeEnabled(on);
    set(on ? { enabled: true } : { enabled: false, available: null, note: null });
  },

  available: null,
  dismissed: null,
  installing: false,
  note: null,

  check: async () => {
    if (!get().enabled) return;
    try {
      const update = await updateCheck();
      // The setting may have been turned off while the request ran.
      if (!get().enabled) return;
      // A note belongs to the version it was about; a newer one starts fresh.
      set((s) => ({
        available: update,
        note: update?.version === s.available?.version ? s.note : null,
      }));
    } catch {
      /* offline or GitHub not reachable: try again next time */
    }
  },

  dismiss: () => set((s) => ({ dismissed: s.available?.version ?? null, note: null })),

  install: async () => {
    const update = get().available;
    if (!update || get().installing) return;
    set({ installing: true, note: null });
    try {
      const { result } = await updateInstall(update.version);
      // "started": the app quits. "cancelled": the user declined the prompt.
      if (result === "mismatch") set({ note: "notVerified" });
      else if (result === "failed" || result === "unsupported") set({ note: "failed" });
    } catch {
      set({ note: "failed" });
    } finally {
      set({ installing: false });
    }
  },
}));
