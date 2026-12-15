import { useEffect } from "react";
import { useStore } from "../state/store";
import { CHECK_INTERVAL_MS, useUpdateStore } from "../state/updateStore";

/**
 * Look for a newer release once the app knows its version (Tauri only), then
 * once a day. With the setting off nothing is asked; turning it on asks at once.
 */
export function useUpdateCheck(): void {
  const inApp = useStore((s) => s.appMode !== null);
  const enabled = useUpdateStore((s) => s.enabled);

  useEffect(() => {
    if (!inApp || !enabled) return;
    const { check } = useUpdateStore.getState();
    void check();
    const timer = setInterval(() => void check(), CHECK_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [inApp, enabled]);
}
