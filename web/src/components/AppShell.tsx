import { useCallback, useEffect, useState, type ComponentType, type ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { apiBaseUrl, apiClient } from '../api/client';
import { CommandPalette } from './CommandPalette';
import {
  IconCompare,
  IconGrid,
  IconHistory,
  IconMenu,
  IconPlus,
  IconRepository,
  IconSearch,
  IconShield,
  IconTerminal,
  IconX,
  LogoMark,
} from './icons';
import { Badge, buttonStyles, Dot } from './ui';

interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  end?: boolean;
}

const workspaceNav: NavItem[] = [
  { to: '/', label: 'Overview', icon: IconGrid, end: true },
  { to: '/repositories', label: 'Repositories', icon: IconRepository },
  { to: '/compare', label: 'New analysis', icon: IconCompare },
  { to: '/history', label: 'History', icon: IconHistory },
];

function sectionFor(pathname: string): string {
  if (pathname.startsWith('/analysis/')) return 'Analysis';
  if (pathname.startsWith('/repositories')) return 'Repositories';
  if (pathname.startsWith('/compare')) return 'New analysis';
  if (pathname.startsWith('/history')) return 'History';
  if (pathname === '/') return 'Overview';
  return 'Not found';
}

function NavItems({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Primary navigation" className="space-y-1">
      {workspaceNav.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={onNavigate}
          className={({ isActive }) =>
            `group relative flex items-center gap-2.5 rounded-[10px] px-3 py-2 text-[13px] font-medium transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-accent/40 ${
              isActive
                ? 'bg-surface text-ink shadow-card'
                : 'text-muted hover:bg-surface/70 hover:text-ink'
            }`
          }
        >
          {({ isActive }) => (
            <>
              <span
                aria-hidden="true"
                className={`absolute left-0 top-1/2 h-4 w-[3px] -translate-y-1/2 rounded-full transition-all duration-200 ${
                  isActive ? 'scale-y-100 bg-accent opacity-100' : 'scale-y-50 opacity-0'
                }`}
              />
              <Icon
                className={`h-4 w-4 shrink-0 ${
                  isActive ? 'text-accent' : 'text-muted group-hover:text-ink'
                }`}
              />
              {label}
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );
}

function SidebarFooter() {
  return (
    <div className="space-y-3">
      <div className="rounded-[12px] border border-line bg-surface p-3 shadow-card">
        <div className="flex items-center gap-2 text-xs font-medium text-ink">
          <IconTerminal className="h-3.5 w-3.5 text-accent" />
          API endpoint
        </div>
        <p className="mt-1 truncate font-mono text-[11px] text-muted" title={apiBaseUrl}>
          {apiBaseUrl}
        </p>
      </div>
      <p className="flex items-center gap-1.5 text-[11px] leading-relaxed text-muted">
        <IconShield className="h-3.5 w-3.5 shrink-0 text-risk-low" />
        Static analysis only — code is never executed.
      </p>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [connState, setConnState] = useState<'connecting' | 'ready' | 'offline'>('connecting');
  const [mlActive, setMlActive] = useState(false);

  const closePalette = useCallback(() => setPaletteOpen(false), []);
  const closeDrawer = useCallback(() => setMobileOpen(false), []);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      Promise.resolve(apiClient.getHealth(controller.signal)).catch(() => null),
      Promise.resolve(apiClient.getMlStatus(controller.signal)).catch(() => null),
    ]).then(([health, ml]) => {
      if (controller.signal.aborted) return;
      if (health && health.status === 'ok') {
        setConnState('ready');
      } else if (ml !== null) {
        setConnState('ready');
      } else {
        setConnState('offline');
      }
      setMlActive(Boolean(ml?.available));
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    setMobileOpen(false);
    document.title = `${sectionFor(location.pathname)} · IMPACTMIND`;
    try {
      window.scrollTo({ top: 0 });
    } catch {
      // jsdom does not implement scrolling.
    }
  }, [location.pathname]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setPaletteOpen((value) => !value);
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    if (!mobileOpen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = previous;
    };
  }, [mobileOpen]);

  return (
    <div className="relative min-h-screen overflow-x-clip bg-canvas text-ink">
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 overflow-hidden"
      >
        <div className="animate-float absolute -right-24 -top-24 h-80 w-80 rounded-full bg-[#8EB8F5]/15 blur-3xl" />
        <div
          className="animate-float absolute bottom-0 left-[220px] h-72 w-72 rounded-full bg-[#B6A6F5]/12 blur-3xl"
          style={{ animationDelay: '2.5s' }}
        />
      </div>
      <a
        href="#main-content"
        className="sr-only rounded-[10px] bg-accent px-3 py-2 text-sm text-white focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[80]"
      >
        Skip to content
      </a>

      <aside className="fixed inset-y-0 left-0 z-30 hidden w-[252px] animate-slide-in flex-col overflow-y-auto border-r border-line bg-sidebar px-4 py-5 lg:flex">
        <Link
          to="/"
          className="flex items-center gap-2.5 rounded-[10px] px-2 focus-visible:ring-2 focus-visible:ring-accent/40"
        >
          <LogoMark className="h-8 w-8" />
          <span className="leading-tight">
            <span className="block text-[14px] font-semibold tracking-tight text-ink">
              IMPACTMIND
            </span>
            <span className="block text-[11px] text-muted">Developer intelligence</span>
          </span>
        </Link>

        <div className="mt-7 flex-1">
          <p className="mb-2 px-3 text-[11px] font-medium text-muted">Workspace</p>
          <NavItems />
        </div>

        <SidebarFooter />
      </aside>

      <div className="lg:pl-[252px]">
        <header className="sticky top-0 z-20 animate-header-drop border-b border-line bg-surface/95 backdrop-blur-sm">
          <div className="flex h-14 items-center gap-3 px-4 sm:px-6 lg:px-8">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
              aria-expanded={mobileOpen}
              className="rounded-[10px] border border-line bg-surface p-2 text-ink transition-colors hover:bg-raised focus-visible:ring-2 focus-visible:ring-accent/40 lg:hidden"
            >
              <IconMenu className="h-4 w-4" />
            </button>

            <Link to="/" className="flex items-center gap-2 lg:hidden">
              <LogoMark className="h-7 w-7" />
              <span className="text-[13px] font-semibold tracking-tight text-ink">IMPACTMIND</span>
            </Link>

            <p className="hidden items-center gap-2 text-xs text-muted lg:flex">
              <span>Workspace</span>
              <span aria-hidden="true">/</span>
              <span className="font-medium text-ink">{sectionFor(location.pathname)}</span>
            </p>

            <div className="ml-auto flex items-center gap-2">
              <Link
                to="/"
                title="System readiness & risk engine"
                className="hidden items-center md:inline-flex"
              >
                <Badge
                  tone={
                    connState === 'ready'
                      ? mlActive
                        ? 'lavender'
                        : 'mint'
                      : connState === 'connecting'
                        ? 'accent'
                        : 'warning'
                  }
                  className="transition-all duration-200 hover:brightness-95"
                >
                  <Dot
                    tone={
                      connState === 'ready'
                        ? 'success'
                        : connState === 'connecting'
                          ? 'accent'
                          : 'warning'
                    }
                    pulse={connState === 'connecting'}
                  />
                  {connState === 'connecting'
                    ? 'Connecting…'
                    : connState === 'ready'
                      ? mlActive
                        ? 'API Ready · ML Active'
                        : 'API Ready · Heuristic'
                      : 'API Offline'}
                </Badge>
              </Link>
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                className="hidden h-8 items-center gap-2 rounded-[10px] border border-line bg-raised px-2.5 text-xs text-muted transition-colors hover:border-line-strong hover:text-ink focus-visible:ring-2 focus-visible:ring-accent/40 sm:flex"
              >
                <IconSearch className="h-3.5 w-3.5" />
                Search
                <kbd className="ml-1 rounded border border-line bg-surface px-1.5 py-0.5 font-sans text-[10px] text-muted">
                  Ctrl K
                </kbd>
              </button>
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                aria-label="Search workspace"
                className="grid h-8 w-8 place-items-center rounded-[10px] border border-line bg-surface text-muted transition-colors hover:text-ink focus-visible:ring-2 focus-visible:ring-accent/40 sm:hidden"
              >
                <IconSearch className="h-4 w-4" />
              </button>
              <Link to="/compare" className={buttonStyles('primary', 'sm', 'hidden sm:inline-flex')}>
                <IconPlus className="h-3.5 w-3.5" />
                New analysis
              </Link>
            </div>
          </div>
        </header>

        <main
          id="main-content"
          className="mx-auto w-full max-w-[1320px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8"
        >
          <div key={location.pathname} className="animate-page-enter">
            {children}
          </div>
          <footer className="mt-12 flex flex-col gap-1 border-t border-line pt-5 text-xs text-muted sm:flex-row sm:items-center sm:justify-between">
            <span>IMPACTMIND · heuristic &amp; ML regression risk</span>
            <span>Findings are advisory. Review results before merging.</span>
          </footer>
        </main>
      </div>

      {mobileOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button
            type="button"
            aria-label="Close navigation"
            tabIndex={-1}
            onClick={closeDrawer}
            className="absolute inset-0 cursor-default bg-[#273149]/30 backdrop-blur-[2px] animate-fade-in"
          />
          <div className="absolute inset-y-0 left-0 flex w-[82%] max-w-[300px] animate-slide-in flex-col border-r border-line bg-sidebar px-4 py-5">
            <div className="flex items-center justify-between">
              <Link to="/" onClick={closeDrawer} className="flex items-center gap-2.5">
                <LogoMark className="h-8 w-8" />
                <span className="text-[13px] font-semibold tracking-tight text-ink">
                  IMPACTMIND
                </span>
              </Link>
              <button
                type="button"
                onClick={closeDrawer}
                aria-label="Close navigation"
                className="rounded-[10px] border border-line bg-surface p-1.5 text-muted hover:text-ink focus-visible:ring-2 focus-visible:ring-accent/40"
              >
                <IconX className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-7 flex-1">
              <p className="mb-2 px-3 text-xs font-medium text-muted">Workspace</p>
              <NavItems onNavigate={closeDrawer} />
            </div>
            <Link
              to="/compare"
              onClick={closeDrawer}
              className={buttonStyles('primary', 'md', 'w-full')}
            >
              <IconPlus className="h-4 w-4" />
              New analysis
            </Link>
            <div className="mt-4">
              <SidebarFooter />
            </div>
          </div>
        </div>
      ) : null}

      <CommandPalette open={paletteOpen} onClose={closePalette} />
    </div>
  );
}
