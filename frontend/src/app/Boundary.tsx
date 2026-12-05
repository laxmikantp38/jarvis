import { Component } from "react";
import type { ErrorInfo, ReactNode } from "react";

/** A render error shows a visible card instead of a blank or endless-loading page. */
export class Boundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("interface render error", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="glass m-6 max-w-xl p-5">
        <h2 className="font-display text-lg font-bold text-bad">Something went wrong showing this page</h2>
        <p className="mt-2 break-words text-sm text-ink-dim">{this.state.error.message}</p>
        <button className="mt-4 rounded-xl bg-cyan px-4 py-2 text-sm font-semibold text-navy-950" onClick={() => this.setState({ error: null })}>
          Try again
        </button>
      </div>
    );
  }
}
