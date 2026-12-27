import React from "react";

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || "Unexpected rendering error.",
    };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error("[Apriori ErrorBoundary]", error, info.componentStack);
  }

  render(): React.ReactNode {
    if (!this.state.hasError) {
      return this.props.children;
    }

    return (
      <main className="memo-column" style={{ maxWidth: 680, paddingTop: 64 }}>
        <section className="card" role="alert">
          <div className="section-label">Workspace Recovery</div>
          <h1 className="serif-title" style={{ margin: "0 0 8px", fontSize: 28 }}>
            Something interrupted this view.
          </h1>
          <p style={{ color: "var(--ink-secondary)", margin: "0 0 16px" }}>
            Your backend budget and saved campaign records remain intact. You can retry this view or
            return to the planner.
          </p>
          <div
            className="mono"
            style={{
              fontSize: 11,
              padding: "8px 10px",
              background: "var(--bg-subtle)",
              border: "1px solid var(--border-hairline)",
              marginBottom: 16,
            }}
          >
            {this.state.message}
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className="btn btn-primary"
              onClick={() => this.setState({ hasError: false, message: "" })}
            >
              Try Again
            </button>
            <button
              className="btn"
              onClick={() => {
                window.location.href = "/plan";
              }}
            >
              Reload Planner
            </button>
            <button
              className="btn"
              onClick={() => {
                window.location.href = "/trust";
              }}
            >
              Open Trust Center
            </button>
          </div>
        </section>
      </main>
    );
  }
}
