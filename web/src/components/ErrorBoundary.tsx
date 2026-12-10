import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Button } from './ui';

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Uncaught UI error', error, info);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
        <div className="w-full max-w-md rounded-[16px] border border-[#FECACA] bg-surface p-6 text-center shadow-card">
          <p className="text-xs font-medium text-risk-high">Render error</p>
          <h1 className="mt-2 text-lg font-semibold text-ink">The view could not render</h1>
          <p className="mt-2 text-xs leading-relaxed text-muted">{this.state.error.message}</p>
          <div className="mt-5 flex justify-center gap-2">
            <Button size="sm" onClick={() => this.setState({ error: null })}>
              Retry
            </Button>
            <Button variant="secondary" size="sm" onClick={() => window.location.assign('/')}>
              Overview
            </Button>
          </div>
        </div>
      </div>
    );
  }
}
