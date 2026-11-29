// GitHub-topics-style input for MESA semantic tags. Each chip is one atomic
// canonical tag (namespace.qualifier) displayed dot-free. Entry is canonical-only:
// only tags present in the registry can be committed.
import React, { useId, useMemo, useRef, useState } from "react";
import { foldForSearch, t } from "../i18n";
import { isImeKey } from "../utils/ime";

const MAX_DEFAULT = 6;

function splitTag(tag: string): { ns: string; qual: string } {
  const i = tag.indexOf(".");
  return i < 0 ? { ns: "", qual: tag } : { ns: tag.slice(0, i), qual: tag.slice(i + 1) };
}

interface Props {
  value: string[];
  onChange: (tags: string[]) => void;
  canonicalTags: string[];
  recommended?: string[];
  showRecommended?: boolean;
  max?: number;
  /** The field's id, for a label outside it. */
  id?: string;
}

export function TagInput({
  value, onChange, canonicalTags, recommended = [], showRecommended = false, max = MAX_DEFAULT, id,
}: Props) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const chipsRef = useRef<HTMLDivElement>(null);
  const listboxId = useId();
  const noteId = useId();

  const atMax = value.length >= max;

  // Match on the START of any word (namespace or qualifier, split on . and _),
  // and only after at least one character is typed. Case and accents fold, so "kuche" finds "küche".
  const matches = useMemo(() => {
    const terms = foldForSearch(query.trim()).split(/[\s._]+/).filter(Boolean);
    if (terms.length === 0) return [];
    const selected = new Set(value);
    return canonicalTags
      .filter((tag) => !selected.has(tag))
      .filter((tag) => {
        const words = foldForSearch(tag).split(/[._]/).filter(Boolean);
        return terms.every((term) => words.some((w) => w.startsWith(term)));
      })
      .slice(0, 10);
  }, [query, canonicalTags, value]);

  // The list is shown, expanded and named by the field only while it has something to choose.
  const listShown = open && matches.length > 0;

  function add(tag: string) {
    if (!canonicalTags.includes(tag) || value.includes(tag) || value.length >= max) return;
    onChange([...value, tag]);
    setQuery("");
    setActive(0);
    // The last tag allowed removes the field, with focus in it: the new tag's remove button takes focus.
    if (value.length + 1 >= max && inputRef.current && inputRef.current === (inputRef.current.getRootNode() as Document | ShadowRoot).activeElement) {
      requestAnimationFrame(() => [...(chipsRef.current?.querySelectorAll<HTMLElement>(".tag-chip-x") ?? [])].pop()?.focus());
    }
  }

  function removeAt(i: number) {
    onChange(value.filter((_, idx) => idx !== i));
  }

  function commit() {
    if (matches.length > 0) { add(matches[Math.min(active, matches.length - 1)]); return; }
    const exact = query.trim().toLowerCase();
    if (canonicalTags.includes(exact)) add(exact);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (isImeKey(e)) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setActive((a) => Math.min(a + 1, matches.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === "Enter" || e.key === ",") {
      if (query.trim() || matches.length) { e.preventDefault(); commit(); }
    }
    else if (e.key === "Escape") {
      // An open list takes the key for itself: the field keeps its text, a dialog around it stays.
      if (open && matches.length > 0) e.stopPropagation();
      else setQuery("");
      setOpen(false);
    }
    else if (e.key === "Backspace" && query === "" && value.length > 0) { removeAt(value.length - 1); }
  }

  const recoToShow = recommended.filter((tag) => !value.includes(tag) && canonicalTags.includes(tag)).slice(0, 8);

  return (
    <div className="tag-input-wrap">
      {showRecommended && recoToShow.length > 0 && (
        <div className="tag-reco">
          {recoToShow.map((tag) => {
            const { ns, qual } = splitTag(tag);
            return (
              <button type="button" key={tag} className="tag-reco-chip" onClick={() => add(tag)} title={tag}>
                {ns && <span className="tag-chip-ns">{ns}</span>}
                <span className="tag-chip-qual">{qual}</span>
              </button>
            );
          })}
        </div>
      )}

      <div ref={chipsRef} className="tag-input" onClick={() => inputRef.current?.focus()}>
        {value.map((tag, i) => {
          const { ns, qual } = splitTag(tag);
          return (
            <span key={tag} className="tag-chip" title={tag}>
              {ns && <span className="tag-chip-ns">{ns}</span>}
              <span className="tag-chip-qual">{qual}</span>
              <button type="button" className="tag-chip-x" aria-label={t("mesa.tagRemove", { tag })} aria-describedby={atMax ? noteId : undefined} data-help="mesa.tagRemoveHelp"
                onClick={(e) => { e.stopPropagation(); removeAt(i); }}>&times;</button>
            </span>
          );
        })}
        {!atMax && (
          <input
            ref={inputRef}
            id={id}
            className="tag-input-field"
            value={query}
            placeholder={value.length === 0 ? t("mesa.tagSearchPlaceholder") : ""}
            onChange={(e) => { setQuery(e.target.value); setOpen(true); setActive(0); }}
            onFocus={() => setOpen(true)}
            onBlur={() => setTimeout(() => setOpen(false), 120)}
            onKeyDown={onKeyDown}
            role="combobox"
            aria-expanded={listShown}
            aria-autocomplete="list"
            aria-label={t("mesa.semanticTags")}
            aria-controls={listShown ? listboxId : undefined}
            aria-activedescendant={listShown ? `${listboxId}-option-${Math.min(active, matches.length - 1)}` : undefined}
          />
        )}

        {listShown && (
          <ul className="tag-suggest" role="listbox" id={listboxId}>
            {matches.map((tag, i) => {
              const { ns, qual } = splitTag(tag);
              return (
                <li key={tag} id={`${listboxId}-option-${i}`} role="option" aria-selected={i === active}
                  className={`tag-suggest-item${i === active ? " active" : ""}`}
                  onMouseDown={(e) => { e.preventDefault(); add(tag); }}
                  onMouseEnter={() => setActive(i)}>
                  <span className="tag-suggest-ns">{ns}</span>
                  <span className="tag-suggest-qual">{qual}</span>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div id={noteId} className={atMax ? "tag-input-note" : "sr-only"} role="status">{atMax ? t("mesa.tagMax", { max }) : ""}</div>
    </div>
  );
}
