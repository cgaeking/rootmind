import { openExternal } from "../utils/openExternal";

/** A link that opens in the system browser, never in the app's webview. */
export function ExternalLink({ href, children }: { href: string; children: string }) {
  return (
    <a
      href={href}
      onClick={(e) => {
        e.preventDefault();
        void openExternal(href);
      }}
      // Middle-click would otherwise open the link in a new webview window.
      onAuxClick={(e) => e.preventDefault()}
    >
      {children}
    </a>
  );
}
