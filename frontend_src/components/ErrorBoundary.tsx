import { Component, type ReactNode } from "react";
import { t } from "../i18n";
import { ActionButton } from "../ui/ActionButton";

/** Isolate a failed view so navigation and administrator recovery stay usable. */
export class ErrorBoundary extends Component<{ children: ReactNode; onClose?: () => void }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (!this.state.failed) return this.props.children;
    return <div className="card" style={{ pointerEvents: "auto" }}>
      <p className="banner banner-error" role="alert">{t("shell.renderFailed")}</p>
      <ActionButton icon="refresh" label={t("common.refresh")} className="btn btn-outline" onClick={() => this.setState({ failed: false })} />
      {this.props.onClose && <ActionButton icon="close" label={t("common.close")} className="btn btn-text" onClick={this.props.onClose} />}
    </div>;
  }
}
