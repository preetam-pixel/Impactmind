import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from 'react';
import type { AnalysisStatus, RiskCategory } from '../types/api';

export type Tone =
  | 'neutral'
  | 'accent'
  | 'lavender'
  | 'mint'
  | 'peach'
  | 'success'
  | 'warning'
  | 'danger';

const toneClasses: Record<Tone, string> = {
  neutral: 'border-line bg-sidebar text-ink',
  accent: 'border-[#C7D7FA] bg-[#EEF3FE] text-[#3B62CC]',
  lavender: 'border-[#DDD6FE] bg-[#F4F1FE] text-[#6B4FD9]',
  mint: 'border-[#BCEAD7] bg-[#ECFDF5] text-[#15803D]',
  peach: 'border-[#F7CDB9] bg-[#FFF7ED] text-[#C2410C]',
  success: 'border-[#BBF7D0] bg-[#F0FDF4] text-risk-low',
  warning: 'border-[#FDE68A] bg-[#FFFBEB] text-risk-medium',
  danger: 'border-[#FECACA] bg-[#FEF2F2] text-risk-high',
};

const dotClasses: Record<Tone, string> = {
  neutral: 'bg-muted',
  accent: 'bg-accent',
  lavender: 'bg-pastel-lavender',
  mint: 'bg-pastel-mint',
  peach: 'bg-pastel-peach',
  success: 'bg-risk-low',
  warning: 'bg-risk-medium',
  danger: 'bg-risk-high',
};

export function Dot({ tone = 'neutral', pulse = false }: { tone?: Tone; pulse?: boolean }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${dotClasses[tone]} ${
        pulse ? 'animate-pulse-soft' : ''
      }`}
    />
  );
}

export function Badge({
  tone = 'neutral',
  children,
  className = '',
}: {
  tone?: Tone;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${toneClasses[tone]} ${className}`}
    >
      {children}
    </span>
  );
}

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';
type ButtonSize = 'sm' | 'md';

const buttonVariants: Record<ButtonVariant, string> = {
  primary:
    'border border-accent bg-accent text-white shadow-sm hover:border-accent-deep hover:bg-accent-deep active:bg-accent-deep',
  secondary:
    'border border-line bg-surface text-ink shadow-sm hover:border-line-strong hover:bg-raised',
  ghost:
    'border border-transparent text-ink/75 hover:bg-sidebar hover:text-ink',
  danger:
    'border border-[#FECACA] bg-[#FEF2F2] text-risk-high hover:border-[#FCA5A5] hover:bg-[#FEE2E2]',
};

const buttonSizes: Record<ButtonSize, string> = {
  sm: 'h-8 gap-1.5 rounded-[10px] px-3 text-xs',
  md: 'h-9 gap-2 rounded-[10px] px-4 text-[13px]',
};

export function buttonStyles(
  variant: ButtonVariant = 'primary',
  size: ButtonSize = 'md',
  extra = '',
): string {
  return `inline-flex items-center justify-center font-medium transition-all duration-150 active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas disabled:cursor-not-allowed disabled:opacity-50 ${buttonSizes[size]} ${buttonVariants[variant]} ${extra}`;
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

export function Button({
  variant = 'primary',
  size = 'md',
  className = '',
  type = 'button',
  ...props
}: ButtonProps) {
  return <button type={type} className={buttonStyles(variant, size, className)} {...props} />;
}

export const fieldClass =
  'w-full rounded-[10px] border border-line bg-surface px-3 py-2 text-sm text-ink placeholder:text-muted/75 transition-colors duration-150 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20 disabled:cursor-not-allowed disabled:bg-sidebar disabled:opacity-60';

export const monoFieldClass = `${fieldClass} font-mono text-xs`;

export const labelClass = 'mb-1.5 block text-xs font-medium text-ink';

export const hintClass = 'mt-1.5 text-xs leading-relaxed text-muted';

export function Field({
  label,
  htmlFor,
  hint,
  error,
  children,
}: {
  label: string;
  htmlFor: string;
  hint?: string;
  error?: string | null;
  children: ReactNode;
}) {
  return (
    <div>
      <label htmlFor={htmlFor} className={labelClass}>
        {label}
      </label>
      {children}
      {error ? (
        <p role="alert" className="mt-1.5 text-xs text-risk-high">
          {error}
        </p>
      ) : hint ? (
        <p className={hintClass}>{hint}</p>
      ) : null}
    </div>
  );
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0 space-y-1">
        {eyebrow ? <p className="text-xs font-medium text-muted">{eyebrow}</p> : null}
        <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-[26px]">{title}</h1>
        {description ? (
          <p className="max-w-2xl text-sm leading-relaxed text-muted">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function Panel({
  title,
  subtitle,
  actions,
  children,
  className = '',
  bodyClassName = 'p-5',
  eyebrow,
}: {
  title?: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClassName?: string;
  eyebrow?: string;
}) {
  return (
    <section
      className={`animate-rise overflow-hidden rounded-[16px] border border-line bg-surface shadow-card transition-shadow duration-200 hover:shadow-elevated ${className}`}
    >
      {title || actions ? (
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4">
          <div className="min-w-0">
            {eyebrow ? <p className="mb-0.5 text-xs font-medium text-muted">{eyebrow}</p> : null}
            {title ? <h2 className="text-[15px] font-semibold text-ink">{title}</h2> : null}
            {subtitle ? <p className="mt-0.5 text-xs leading-relaxed text-muted">{subtitle}</p> : null}
          </div>
          {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
        </div>
      ) : null}
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}

const metricIconTone: Record<'blue' | 'lavender' | 'mint' | 'peach', string> = {
  blue: 'bg-[#EEF3FE] text-accent',
  lavender: 'bg-[#F4F1FE] text-[#6B4FD9]',
  mint: 'bg-[#ECFDF5] text-[#15803D]',
  peach: 'bg-[#FFF7ED] text-[#C2410C]',
};

export function Metric({
  label,
  value,
  hint,
  icon,
  tone = 'blue',
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: ReactNode;
  tone?: 'blue' | 'lavender' | 'mint' | 'peach';
}) {
  return (
    <div className="group animate-rise rounded-[16px] border border-line bg-surface p-5 shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:shadow-elevated">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium text-muted">{label}</p>
        {icon ? (
          <span
            className={`grid h-8 w-8 place-items-center rounded-[10px] transition-transform duration-200 group-hover:scale-105 ${metricIconTone[tone]}`}
          >
            {icon}
          </span>
        ) : null}
      </div>
      <div className="mt-2.5 text-2xl font-semibold tracking-tight text-ink tabular-nums">
        {value}
      </div>
      {hint ? <p className="mt-1 text-xs leading-relaxed text-muted">{hint}</p> : null}
    </div>
  );
}

export function Skeleton({ className = 'h-4 w-full' }: { className?: string }) {
  return <div aria-hidden="true" className={`skeleton-shimmer rounded-lg ${className}`} />;
}

export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="animate-fade-in flex flex-col items-center justify-center gap-3 rounded-[16px] border border-dashed border-line-strong bg-raised px-6 py-10 text-center">
      {icon ? (
        <div className="grid h-10 w-10 place-items-center rounded-full border border-line bg-surface text-accent shadow-sm">
          {icon}
        </div>
      ) : null}
      <p className="text-sm font-semibold text-ink">{title}</p>
      {description ? (
        <p className="max-w-sm text-xs leading-relaxed text-muted">{description}</p>
      ) : null}
      {action ? <div className="mt-1">{action}</div> : null}
    </div>
  );
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-[16px] border border-[#FECACA] bg-[#FEF2F2] px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-2.5 text-sm text-[#991B1B]">
        <span className="mt-0.5 font-semibold text-risk-high" aria-hidden="true">
          !
        </span>
        <span className="leading-relaxed">{message}</span>
      </div>
      {onRetry ? (
        <Button variant="secondary" size="sm" onClick={onRetry} className="shrink-0">
          Try again
        </Button>
      ) : null}
    </div>
  );
}

export function StateBlock({
  loading,
  error,
  empty,
  emptyState,
  onRetry,
  skeleton,
  children,
}: {
  loading: boolean;
  error: string | null;
  empty?: boolean;
  emptyState?: ReactNode;
  onRetry?: () => void;
  skeleton?: ReactNode;
  children: ReactNode;
}) {
  if (loading) {
    return (
      skeleton ?? (
        <div role="status" aria-label="Loading" className="space-y-3">
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      )
    );
  }
  if (error) {
    return <ErrorNote message={error} onRetry={onRetry} />;
  }
  if (empty) {
    return (
      <>
        {emptyState ?? (
          <EmptyState title="Nothing here yet" description="No data available from the API." />
        )}
      </>
    );
  }
  return <>{children}</>;
}

export function DetailList({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="divide-y divide-line text-sm">
      {items.map(([label, value]) => (
        <div key={label} className="flex items-start justify-between gap-6 py-2.5">
          <dt className="shrink-0 text-xs text-muted">{label}</dt>
          <dd className="min-w-0 break-words text-right text-[13px] font-medium text-ink">
            {value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

const riskTones: Record<RiskCategory, Tone> = {
  Low: 'success',
  Medium: 'warning',
  High: 'danger',
};

export function RiskBadge({ category }: { category: RiskCategory | null | undefined }) {
  if (!category) {
    return <span className="text-xs text-muted">—</span>;
  }
  const tone = riskTones[category];
  return (
    <Badge tone={tone}>
      <Dot tone={tone} />
      {category}
    </Badge>
  );
}

const statusTones: Record<AnalysisStatus, Tone> = {
  queued: 'lavender',
  running: 'accent',
  succeeded: 'success',
  failed: 'danger',
  cancelled: 'neutral',
};

export function StatusBadge({ status }: { status: AnalysisStatus }) {
  const tone = statusTones[status];
  return (
    <Badge tone={tone}>
      <Dot tone={tone} pulse={status === 'queued' || status === 'running'} />
      {status}
    </Badge>
  );
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function formatRelative(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const delta = date.getTime() - Date.now();
  const abs = Math.abs(delta);
  const units: [Intl.RelativeTimeFormatUnit, number][] = [
    ['year', 31_536_000_000],
    ['month', 2_592_000_000],
    ['day', 86_400_000],
    ['hour', 3_600_000],
    ['minute', 60_000],
  ];
  const formatter = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' });
  for (const [unit, ms] of units) {
    if (abs >= ms) return formatter.format(Math.round(delta / ms), unit);
  }
  return 'just now';
}

export function shortId(value: string | null | undefined): string {
  return value ? value.slice(0, 8) : '—';
}

export function pluralise(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

export async function copyToClipboard(text: string): Promise<boolean> {
  try {
    if (!navigator.clipboard?.writeText) return false;
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

function prefersInstantValue(): boolean {
  if (typeof window === 'undefined') return true;
  if (typeof navigator !== 'undefined' && /jsdom/i.test(navigator.userAgent)) return true;
  return Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
}

/** Smoothly counts from 0 (or previous value) to `value` via ease-out RAF in real browsers. */
export function AnimatedNumber({
  value,
  decimals = 0,
  suffix = '',
  prefix = '',
  durationMs = 560,
}: {
  value: number;
  decimals?: number;
  suffix?: string;
  prefix?: string;
  durationMs?: number;
}) {
  const [display, setDisplay] = useState<number>(() => (prefersInstantValue() ? value : 0));
  const currentRef = useRef(prefersInstantValue() ? value : 0);

  useEffect(() => {
    if (prefersInstantValue()) {
      currentRef.current = value;
      setDisplay(value);
      return;
    }
    const startVal = currentRef.current;
    if (Math.abs(value - startVal) < 1e-6) {
      setDisplay(value);
      return;
    }
    let rafId = 0;
    const startTime = performance.now();
    const tick = (now: number) => {
      const progress = Math.min(1, (now - startTime) / durationMs);
      const eased = 1 - Math.pow(1 - progress, 3);
      const next = startVal + (value - startVal) * eased;
      currentRef.current = next;
      setDisplay(next);
      if (progress < 1) {
        rafId = requestAnimationFrame(tick);
      } else {
        currentRef.current = value;
        setDisplay(value);
      }
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [value, durationMs]);

  return (
    <span className="tabular-nums">
      {prefix}
      {display.toFixed(decimals)}
      {suffix}
    </span>
  );
}

export interface SlidingTabOption<T extends string> {
  value: T;
  label: string;
}

/** Segmented control with a smooth spring-eased sliding active capsule. */
export function SlidingTabs<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
  compact = false,
}: {
  options: readonly SlidingTabOption<T>[];
  value: T;
  onChange: (next: T) => void;
  ariaLabel: string;
  compact?: boolean;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const buttonRefs = useRef(new Map<string, HTMLButtonElement>());
  const [pill, setPill] = useState<{ left: number; width: number } | null>(null);

  useLayoutEffect(() => {
    const activeButton = buttonRefs.current.get(value);
    if (!activeButton) return;
    setPill({
      left: activeButton.offsetLeft,
      width: activeButton.offsetWidth,
    });
  }, [value, options]);

  return (
    <div
      ref={containerRef}
      role="group"
      aria-label={ariaLabel}
      className={`relative inline-flex flex-wrap rounded-[10px] border border-line bg-sidebar ${
        compact ? 'p-0.5 text-[11px]' : 'p-1 text-xs'
      }`}
    >
      {pill && pill.width > 0 ? (
        <span
          aria-hidden="true"
          className={`pointer-events-none absolute top-1 bottom-1 rounded-[8px] bg-surface shadow-sm transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
            compact ? '!top-0.5 !bottom-0.5 !rounded-[6px]' : ''
          }`}
          style={{
            transform: `translate3d(${pill.left}px, 0, 0)`,
            width: `${pill.width}px`,
            left: 0,
          }}
        />
      ) : null}
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            ref={(el) => {
              if (el) buttonRefs.current.set(option.value, el);
              else buttonRefs.current.delete(option.value);
            }}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(option.value)}
            className={`relative z-10 font-medium transition-colors duration-150 ${
              compact ? 'rounded-[6px] px-2.5 py-1' : 'rounded-[8px] px-3 py-1.5'
            } ${
              active
                ? `${pill && pill.width > 0 ? '' : 'bg-surface shadow-sm '}text-ink`
                : 'text-muted hover:text-ink'
            }`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
