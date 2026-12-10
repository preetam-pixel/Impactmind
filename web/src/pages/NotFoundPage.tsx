import { Link } from 'react-router-dom';
import { IconArrowLeft, IconSearch } from '../components/icons';
import { buttonStyles } from '../components/ui';

export function NotFoundPage() {
  return (
    <div className="mx-auto flex min-h-[60vh] max-w-xl flex-col items-center justify-center text-center">
      <span className="rounded-full border border-line bg-surface px-3 py-1 font-mono text-xs font-semibold text-accent shadow-card">
        404
      </span>
      <h1 className="mt-4 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
        Page not found
      </h1>
      <p className="mt-2 max-w-sm text-sm leading-relaxed text-muted">
        The link may be stale, or the analysis was never stored. Use search to find a repository or
        a previous run.
      </p>
      <div className="mt-6 flex flex-wrap items-center justify-center gap-2">
        <Link to="/" className={buttonStyles('primary', 'md')}>
          <IconArrowLeft className="h-4 w-4" />
          Back to overview
        </Link>
        <Link to="/history" className={buttonStyles('secondary', 'md')}>
          <IconSearch className="h-4 w-4" />
          Search history
        </Link>
      </div>
    </div>
  );
}
