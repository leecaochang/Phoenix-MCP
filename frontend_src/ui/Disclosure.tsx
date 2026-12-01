/**
 * A Settings section folded into its title until opened; Find Setting opens it to reach a
 * setting inside. Its title names its Guide section and its Help says what it holds; the
 * settings inside name their own.
 */

import type { ReactNode } from "react";

export function Disclosure({ title, guide, help, children }: { title: string; guide: string; help?: string; children: ReactNode }) {
  return (
    <details className="phx-fold phx-disclosure">
      <summary data-guide={guide} data-help={help}>{title}</summary>
      <div className="phx-disclosure-body">{children}</div>
    </details>
  );
}
