// Monochrome nav icons from ionicons 8 (MIT). They use currentColor, so the
// surrounding element's `color` controls them.

type Props = { className?: string; size?: number };

const common = {
  viewBox: "0 0 512 512",
  fill: "none",
  stroke: "currentColor",
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  strokeWidth: 32,
  "aria-hidden": true,
};

export type NavIconName = "chat" | "folder" | "mail" | "chart" | "settings" | "info";

export function NavIcon({ name, className, size = 22 }: Props & { name: NavIconName }) {
  const dims = { width: size, height: size };
  switch (name) {
    case "info":
      return (
        <svg {...common} {...dims} className={className}>
          <path d="M248 64C146.39 64 64 146.39 64 248s82.39 184 184 184 184-82.39 184-184S349.61 64 248 64Z" strokeMiterlimit={10} />
          <path d="M220 220h32v116M208 340h88" />
          <path d="M248 130a26 26 0 1 0 26 26 26 26 0 0 0-26-26" fill="currentColor" stroke="none" />
        </svg>
      );
    case "chat":
      return (
        <svg {...common} {...dims} className={className} strokeMiterlimit={10}>
          <path d="M431 320.6c-1-3.6 1.2-8.6 3.3-12.2a34 34 0 0 1 2.1-3.1A162 162 0 0 0 464 215c.3-92.2-77.5-167-173.7-167-83.9 0-153.9 57.1-170.3 132.9a160.7 160.7 0 0 0-3.7 34.2c0 92.3 74.8 169.1 171 169.1 15.3 0 35.9-4.6 47.2-7.7s22.5-7.2 25.4-8.3a26.4 26.4 0 0 1 9.3-1.7 26 26 0 0 1 10.1 2l56.7 20.1a13.5 13.5 0 0 0 3.9 1 8 8 0 0 0 8-8 13 13 0 0 0-.5-2.7Z" />
          <path d="M66.46 232a146.23 146.23 0 0 0 6.39 152.67c2.31 3.49 3.61 6.19 3.21 8s-11.93 61.87-11.93 61.87a8 8 0 0 0 2.71 7.68A8.17 8.17 0 0 0 72 464a7.3 7.3 0 0 0 2.91-.6l56.21-22a15.7 15.7 0 0 1 12 .2c18.94 7.38 39.88 12 60.83 12A159.2 159.2 0 0 0 284 432.11" />
        </svg>
      );
    case "folder":
      return (
        <svg {...common} {...dims} className={className}>
          <path d="M440 432H72a40 40 0 0 1-40-40V120a40 40 0 0 1 40-40h75.89a40 40 0 0 1 22.19 6.72l27.84 18.56a40 40 0 0 0 22.19 6.72H440a40 40 0 0 1 40 40v240a40 40 0 0 1-40 40M32 192h448" />
        </svg>
      );
    case "mail":
      return (
        <svg {...common} {...dims} className={className}>
          <rect width="416" height="320" x="48" y="96" rx="40" ry="40" />
          <path d="m112 160 144 112 144-112" />
        </svg>
      );
    case "chart":
      return (
        <svg {...common} {...dims} className={className}>
          <path d="M32 32v432a16 16 0 0 0 16 16h432" />
          <rect width="80" height="192" x="96" y="224" rx="20" ry="20" />
          <rect width="80" height="240" x="240" y="176" rx="20" ry="20" />
          <rect width="80" height="304" x="383.64" y="112" rx="20" ry="20" />
        </svg>
      );
    case "settings":
      return (
        <svg {...common} {...dims} className={className}>
          <path d="M262.29 192.31a64 64 0 1 0 57.4 57.4 64.13 64.13 0 0 0-57.4-57.4M416.39 256a154 154 0 0 1-1.53 20.79l45.21 35.46a10.81 10.81 0 0 1 2.45 13.75l-42.77 74a10.81 10.81 0 0 1-13.14 4.59l-44.9-18.08a16.11 16.11 0 0 0-15.17 1.75A164.5 164.5 0 0 1 325 400.8a15.94 15.94 0 0 0-8.82 12.14l-6.73 47.89a11.08 11.08 0 0 1-10.68 9.17h-85.54a11.11 11.11 0 0 1-10.69-8.87l-6.72-47.82a16.07 16.07 0 0 0-9-12.22 155 155 0 0 1-21.46-12.57 16 16 0 0 0-15.11-1.71l-44.89 18.07a10.81 10.81 0 0 1-13.14-4.58l-42.77-74a10.8 10.8 0 0 1 2.45-13.75l38.21-30a16.05 16.05 0 0 0 6-14.08c-.36-4.17-.58-8.33-.58-12.5s.21-8.27.58-12.35a16 16 0 0 0-6.07-13.94l-38.19-30A10.81 10.81 0 0 1 49.48 186l42.77-74a10.81 10.81 0 0 1 13.14-4.59l44.9 18.08a16.11 16.11 0 0 0 15.17-1.75A164.5 164.5 0 0 1 187 111.2a15.94 15.94 0 0 0 8.82-12.14l6.73-47.89A11.08 11.08 0 0 1 213.23 42h85.54a11.11 11.11 0 0 1 10.69 8.87l6.72 47.82a16.07 16.07 0 0 0 9 12.22 155 155 0 0 1 21.46 12.57 16 16 0 0 0 15.11 1.71l44.89-18.07a10.81 10.81 0 0 1 13.14 4.58l42.77 74a10.8 10.8 0 0 1-2.45 13.75l-38.21 30a16.05 16.05 0 0 0-6.05 14.08c.33 4.14.55 8.3.55 12.47" />
        </svg>
      );
  }
}
