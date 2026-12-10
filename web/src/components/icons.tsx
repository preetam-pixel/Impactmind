import type { ReactNode, SVGProps } from 'react';

type IconProps = SVGProps<SVGSVGElement> & { className?: string };

function Icon({ children, className = 'h-4 w-4', ...rest }: IconProps & { children: ReactNode }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.65}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className={className}
      {...rest}
    >
      {children}
    </svg>
  );
}

export function LogoMark({ className = 'h-8 w-8' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true" focusable="false">
      <rect x="1.25" y="1.25" width="29.5" height="29.5" rx="9" fill="#FFFFFF" stroke="#E8E9F0" />
      <circle cx="10.5" cy="10" r="2.4" fill="none" stroke="#557DEB" strokeWidth="1.8" />
      <circle cx="10.5" cy="22" r="2.4" fill="none" stroke="#91D9BD" strokeWidth="1.8" />
      <circle cx="21.5" cy="16" r="2.7" fill="#557DEB" />
      <path d="M10.5 12.5v7" stroke="#8EB8F5" strokeWidth="1.8" strokeLinecap="round" />
      <path
        d="M12.9 10.4c3.4 0 4.2 5.6 6.2 5.6"
        stroke="#B6A6F5"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  );
}

export const IconGrid = (props: IconProps) => (
  <Icon {...props}>
    <rect x="3.5" y="3.5" width="7" height="7" rx="1.6" />
    <rect x="13.5" y="3.5" width="7" height="7" rx="1.6" />
    <rect x="3.5" y="13.5" width="7" height="7" rx="1.6" />
    <rect x="13.5" y="13.5" width="7" height="7" rx="1.6" />
  </Icon>
);

export const IconRepository = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4.5 5.5A2 2 0 0 1 6.5 3.5h11a2 2 0 0 1 2 2v13a2.5 2.5 0 0 1-2.5 2.5H6.5a2 2 0 0 1-2-2V5.5Z" />
    <path d="M4.5 16.5h13.9" />
    <path d="M8.5 3.5v11l2.25-1.8L13 14.5" />
  </Icon>
);

export const IconCompare = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="6.5" cy="6" r="2.5" />
    <circle cx="17.5" cy="18" r="2.5" />
    <path d="M6.5 8.5v4A3.5 3.5 0 0 0 10 16h7.5" />
    <path d="m15 13.5 2.5 2.5-2.5 2.5" />
    <path d="M17.5 15.5v-4A3.5 3.5 0 0 0 14 8h-2" />
  </Icon>
);

export const IconHistory = (props: IconProps) => (
  <Icon {...props}>
    <path d="M3.75 12a8.25 8.25 0 1 0 2.5-5.9" />
    <path d="M3.5 4.5v4h4" />
    <path d="M12 7.5V12l3 1.9" />
  </Icon>
);

export const IconSearch = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="11" cy="11" r="6.5" />
    <path d="m16 16 4.5 4.5" />
  </Icon>
);

export const IconPlus = (props: IconProps) => (
  <Icon {...props}>
    <path d="M12 5v14M5 12h14" />
  </Icon>
);

export const IconChevronDown = (props: IconProps) => (
  <Icon {...props}>
    <path d="m6 9.5 6 6 6-6" />
  </Icon>
);

export const IconChevronRight = (props: IconProps) => (
  <Icon {...props}>
    <path d="m9.5 6 6 6-6 6" />
  </Icon>
);

export const IconArrowRight = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4.5 12h15M13.5 6l6 6-6 6" />
  </Icon>
);

export const IconArrowUpRight = (props: IconProps) => (
  <Icon {...props}>
    <path d="M7 17 17 7M8 7h9v9" />
  </Icon>
);

export const IconArrowLeft = (props: IconProps) => (
  <Icon {...props}>
    <path d="M19.5 12h-15M10.5 6l-6 6 6 6" />
  </Icon>
);

export const IconSwap = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4.5 8.5h13M14 5l3.5 3.5L14 12" />
    <path d="M19.5 15.5h-13M10 12l-3.5 3.5L10 19" />
  </Icon>
);

export const IconCheck = (props: IconProps) => (
  <Icon {...props}>
    <path d="m5 12.5 4.5 4.5L19 7" />
  </Icon>
);

export const IconCheckCircle = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="12" cy="12" r="8.5" />
    <path d="m8.25 12.25 2.5 2.5 5-5.5" />
  </Icon>
);

export const IconAlert = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 7.75v5M12 16.25v.01" />
  </Icon>
);

export const IconAlertTriangle = (props: IconProps) => (
  <Icon {...props}>
    <path d="M12 4.5 21 19.5H3L12 4.5Z" />
    <path d="M12 10v4M12 17v.01" />
  </Icon>
);

export const IconX = (props: IconProps) => (
  <Icon {...props}>
    <path d="m6 6 12 12M18 6 6 18" />
  </Icon>
);

export const IconMenu = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4 7h16M4 12h16M4 17h16" />
  </Icon>
);

export const IconCopy = (props: IconProps) => (
  <Icon {...props}>
    <rect x="9" y="9" width="11" height="11" rx="2" />
    <path d="M15 6.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h.5" />
  </Icon>
);

export const IconDownload = (props: IconProps) => (
  <Icon {...props}>
    <path d="M12 4v10.5M7.75 10.5 12 14.75l4.25-4.25" />
    <path d="M4.75 17.5V19a1.5 1.5 0 0 0 1.5 1.5h11.5a1.5 1.5 0 0 0 1.5-1.5v-1.5" />
  </Icon>
);

export const IconRefresh = (props: IconProps) => (
  <Icon {...props}>
    <path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3" />
    <path d="M19.75 4.5v4.25h-4.25" />
  </Icon>
);

export const IconLoader = (props: IconProps) => (
  <Icon {...props}>
    <path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3M6 6l2.1 2.1M15.9 15.9 18 18M18 6l-2.1 2.1M8.1 15.9 6 18" />
  </Icon>
);

export const IconFile = (props: IconProps) => (
  <Icon {...props}>
    <path d="M13.5 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9l-5.5-5.5Z" />
    <path d="M13.25 3.75V9.5h5.5" />
  </Icon>
);

export const IconLayers = (props: IconProps) => (
  <Icon {...props}>
    <path d="m12 3.5 8.5 4.5L12 12.5 3.5 8 12 3.5Z" />
    <path d="m4.5 12 7.5 4 7.5-4M4.5 16l7.5 4 7.5-4" />
  </Icon>
);

export const IconTest = (props: IconProps) => (
  <Icon {...props}>
    <path d="M9 3.5h6M10 3.5v5.2L5.9 17a2 2 0 0 0 1.7 3h8.8a2 2 0 0 0 1.7-3L14 8.7V3.5" />
    <path d="M8 14h8" />
  </Icon>
);

export const IconClock = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 7.5V12l3 1.75" />
  </Icon>
);

export const IconDatabase = (props: IconProps) => (
  <Icon {...props}>
    <ellipse cx="12" cy="6" rx="7.5" ry="2.75" />
    <path d="M4.5 6v12c0 1.52 3.36 2.75 7.5 2.75s7.5-1.23 7.5-2.75V6" />
    <path d="M4.5 12c0 1.52 3.36 2.75 7.5 2.75s7.5-1.23 7.5-2.75" />
  </Icon>
);

export const IconShield = (props: IconProps) => (
  <Icon {...props}>
    <path d="M12 3.5 19.5 6v5.5c0 4.2-3.1 7.6-7.5 9-4.4-1.4-7.5-4.8-7.5-9V6L12 3.5Z" />
    <path d="m8.75 12 2.25 2.25 4.25-4.5" />
  </Icon>
);

export const IconGitCommit = (props: IconProps) => (
  <Icon {...props}>
    <circle cx="12" cy="12" r="3.5" />
    <path d="M3.5 12h5M15.5 12h5" />
  </Icon>
);

export const IconFilter = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4 6h16M7 12h10M10 18h4" />
  </Icon>
);

export const IconSparkle = (props: IconProps) => (
  <Icon {...props}>
    <path d="M12 3.5 13.8 9l5.5 1.8-5.5 1.8L12 18.2l-1.8-5.6L4.7 10.8 10.2 9 12 3.5Z" />
  </Icon>
);

export const IconTerminal = (props: IconProps) => (
  <Icon {...props}>
    <rect x="3.5" y="4.5" width="17" height="15" rx="2.5" />
    <path d="m7.5 9.5 2.5 2.5-2.5 2.5M12.5 15h4" />
  </Icon>
);

export const IconFolderTree = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h3a2.5 2.5 0 0 1 2.5 2.5V7h5a2 2 0 0 1 2 2v3" />
    <rect x="2.5" y="9" width="7" height="5" rx="1.5" />
    <rect x="14.5" y="15" width="7" height="5" rx="1.5" />
    <path d="M6 14v1.5a2 2 0 0 0 2 2h6.5" />
  </Icon>
);

export const IconCommand = (props: IconProps) => (
  <Icon {...props}>
    <path d="M9 6.5a2.5 2.5 0 1 0-2.5 2.5H9m0-2.5V9m0 0h6m-6 0v6m6-6a2.5 2.5 0 1 0 2.5-2.5H15m0 0V9m0 6v2.5a2.5 2.5 0 1 0 2.5-2.5H15m0 0h-4.5" />
  </Icon>
);

export const IconTrash = (props: IconProps) => (
  <Icon {...props}>
    <path d="M4.5 6.5h15M9.5 3.75h5" />
    <path d="M6.75 6.5 7.5 19a1.75 1.75 0 0 0 1.75 1.65h5.5A1.75 1.75 0 0 0 16.5 19l.75-12.5" />
    <path d="M10 10.5v6M14 10.5v6" />
  </Icon>
);
