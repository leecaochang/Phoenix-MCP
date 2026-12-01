/**
 * The parts a details window is built from, in the shape Health's Finding Details set for every
 * workspace: a top row naming what kind of record it is, with Previous and Next Record at the right;
 * the record's name; one status block that carries the window's only colour; then sections, folds and
 * facts under small grey headings with their icons, all at the panel's prose size. Review and Log
 * Details draw with these, so the three windows read alike.
 */

import { useId, type ReactNode } from "react";
import { Icon, type IconName } from "../ui/Icon";

/** The status block's colour: red, amber, green, or the grey of a routine or unknown state. */
export type StatusTone = "error" | "warning" | "success" | "neutral";

/** The top row: what kind of record this is (with any tag) on the left, the record steps on the right. */
export function DetailBar({ head, nav, guide }: { head: ReactNode; nav: ReactNode; guide?: string }) {
  return (
    <div className="phx-detail-bar">
      <div className="phx-detail-head" data-guide={guide}>{head}</div>
      {nav}
    </div>
  );
}

/**
 * What the reader needs first, said once: the state with its icon and colour, its words on one line
 * (the state, then when), the headline under it, and quieter notes below. The only coloured box in a
 * details window.
 */
export function StatusBlock({ tone, icon, words, headline, notes = [], guide, live = false }: {
  tone: StatusTone; icon: IconName; words: ReactNode[]; headline?: ReactNode; notes?: ReactNode[]; guide?: string;
  /** Keep the headline mounted as a live region, so a new outcome is spoken the moment it replaces the old text. */
  live?: boolean;
}) {
  return (
    <div className={`phx-status-block is-${tone}`} data-guide={guide}>
      <Icon name={icon} size={24} className="phx-status-block-icon" />
      <div className="phx-status-block-text">
        <p className="phx-status-block-label">{words.filter(Boolean).map((word, i) => <span key={i}>{word}</span>)}</p>
        {live ? <p className="phx-status-block-headline" role="status">{headline}</p>
          : headline && <p className="phx-status-block-headline">{headline}</p>}
        {notes.filter(Boolean).map((note, i) => <p key={i} className="phx-status-block-note">{note}</p>)}
      </div>
    </div>
  );
}

/** One labelled part of a record, under a small grey heading with its icon; no box. Its heading names it as a region. */
export function DetailSection({ icon, label, children, guide, className }: {
  icon: IconName; label: ReactNode; children: ReactNode; guide?: string; className?: string;
}) {
  const id = useId();
  return (
    <section className={`phx-detail-section${className ? ` ${className}` : ""}`} data-guide={guide} aria-labelledby={id}>
      <h4 id={id} className="phx-detail-label"><Icon name={icon} size={14} />{label}</h4>
      <div className="phx-detail-body">{children}</div>
    </section>
  );
}

/**
 * A part folded under its heading until opened, drawn like a section's heading with a chevron that turns.
 * Given onToggle, the caller owns whether it is open (to keep a choice across records); a body that is
 * costly to build can be passed only while open.
 */
export function DetailFold({ icon, label, help, helpText, children, className, open, onToggle, guide, defaultOpen }: {
  icon: IconName; label: ReactNode; help?: string; helpText?: string; children: ReactNode; className?: string; open?: boolean;
  onToggle?: (open: boolean) => void; guide?: string; defaultOpen?: boolean;
}) {
  return (
    <details className={`phx-fold phx-detail-fold${className ? ` ${className}` : ""}`} open={open}
      data-default-open={defaultOpen ? "" : undefined} data-guide={guide}
      onToggle={onToggle ? (e) => onToggle(e.currentTarget.open) : undefined}>
      <summary data-help={help} data-help-text={helpText}><Icon name={icon} size={14} />{label}</summary>
      <div className="phx-detail-body">{children}</div>
    </details>
  );
}

/**
 * A caution about the record itself (something left out, something missing), said as a line of text with
 * the caution icon rather than a coloured box, so the status block stays the only coloured box.
 */
export function DetailNote({ children }: { children: ReactNode }) {
  return (
    <p className="phx-detail-note" role="note">
      <Icon name="warning" size={16} className="phx-detail-note-icon" /><span>{children}</span>
    </p>
  );
}

export type DetailFact = { key: string; label: ReactNode; value: ReactNode; mono?: boolean };

/** Labels and their values in two columns, as Finding Details lists its evidence. */
export function DetailFacts({ facts, label, className }: { facts: DetailFact[]; label?: string; className?: string }) {
  if (!facts.length) return null;
  return (
    <dl className={`phx-detail-facts${className ? ` ${className}` : ""}`} aria-label={label}>
      {facts.map((fact) => (
        <div key={fact.key}>
          <dt>{fact.label}</dt>
          <dd className={fact.mono ? "phx-detail-mono" : undefined}>{fact.value}</dd>
        </div>
      ))}
    </dl>
  );
}
