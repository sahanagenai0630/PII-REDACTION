import type { SVGProps } from "react";

const PATHS = {
  shield: "M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6l7-3z",
  shieldCheck: "M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6l7-3z M9 12l2 2 4-4",
  lock: "M7 11V8a5 5 0 0110 0v3 M5 11h14v10H5z",
  unlock: "M7 11V8a5 5 0 019.6-2 M5 11h14v10H5z",
  scan: "M4 8V5a1 1 0 011-1h3 M16 4h3a1 1 0 011 1v3 M20 16v3a1 1 0 01-1 1h-3 M8 20H5a1 1 0 01-1-1v-3 M7 12h10",
  tag: "M3 12V4a1 1 0 011-1h8l9 9-9 9-9-9z M8 8h.01",
  sparkle: "M12 3v4 M12 17v4 M3 12h4 M17 12h4 M6 6l2.5 2.5 M15.5 15.5L18 18 M6 18l2.5-2.5 M15.5 8.5L18 6",
  restore: "M3 12a9 9 0 109-9 M3 4v5h5",
  check: "M5 12l5 5 9-10",
  x: "M6 6l12 12 M18 6L6 18",
  alert: "M12 9v4 M12 17h.01 M10.3 3.9L2.4 18a2 2 0 001.7 3h15.8a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z",
  pause: "M12 22a10 10 0 100-20 10 10 0 000 20z M10 9v6 M14 9v6",
  play: "M8 5v14l11-7z",
  arrowRight: "M5 12h14 M13 6l6 6-6 6",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z M12 15a3 3 0 100-6 3 3 0 000 6z",
  eyeOff: "M3 3l18 18 M10.6 5.1A10.8 10.8 0 0112 5c6.5 0 10 7 10 7a17 17 0 01-3.2 4.1 M6.6 6.6C3.9 8.4 2 12 2 12s3.5 7 10 7a10 10 0 005.4-1.6 M9.9 9.9a3 3 0 004.2 4.2",
  user: "M12 12a4 4 0 100-8 4 4 0 000 8z M4 21a8 8 0 0116 0",
  cpu: "M9 3v2 M15 3v2 M9 19v2 M15 19v2 M3 9h2 M3 15h2 M19 9h2 M19 15h2 M6 5h12a1 1 0 011 1v12a1 1 0 01-1 1H6a1 1 0 01-1-1V6a1 1 0 011-1z M9 9h6v6H9z",
  globe: "M12 21a9 9 0 100-18 9 9 0 000 18z M3 12h18 M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z",
  chart: "M4 20V10 M10 20V4 M16 20v-7 M22 20H2",
  inbox: "M3 13l3-8h12l3 8 M3 13v6h18v-6 M3 13h5l1.5 2h5L16 13h5",
  book: "M4 4h6a3 3 0 013 3v13a2 2 0 00-2-2H4z M20 4h-6a3 3 0 00-3 3v13a2 2 0 012-2h7z",
  clock: "M12 21a9 9 0 100-18 9 9 0 000 18z M12 7v5l3 2",
  marker: "M15 5l4 4 M4 20l4-1 11-11-4-4L4 15z",
  send: "M22 2L11 13 M22 2l-7 20-4-9-9-4z",
  info: "M12 21a9 9 0 100-18 9 9 0 000 18z M12 11v5 M12 8h.01",
  file: "M14 3H6a1 1 0 00-1 1v16a1 1 0 001 1h12a1 1 0 001-1V8z M14 3v5h5 M8 13h8 M8 17h6",
  upload: "M12 16V4 M7 9l5-5 5 5 M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3",
  download: "M12 4v12 M7 11l5 5 5-5 M4 16v3a1 1 0 001 1h14a1 1 0 001-1v-3",
  smile: "M12 21a9 9 0 100-18 9 9 0 000 18z M8.5 14a4.5 4.5 0 007 0 M9 9.5h.01 M15 9.5h.01",
  list: "M9 6h11 M9 12h11 M9 18h11 M4 6h.01 M4 12h.01 M4 18h.01",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 18, ...rest }: { name: IconName; size?: number } & SVGProps<SVGSVGElement>) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
