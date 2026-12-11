/**
 * The Your Guardrails window: every guardrail set, at whatever level, in one table. A row's
 * control changes or removes its guardrail, and choosing a row shows it in the Guardrails
 * window, where it can be seen with what it covers.
 */

import { useMemo, useState } from "react";
import { ErrorMsg, Loading } from "../components/common";
import { RuleSelector, RulesLockedContext } from "../components/RuleSelector";
import { t } from "../i18n";
import { GuardrailsDataProvider, useGuardrailsData, type GuardrailsData } from "../shell/guardrails";
import { useEnsureOpen } from "../shell/windowTools";
import type { RuleLevel, RuleMode } from "../types";
import { ConfigTable, type Column } from "../ui/table/ConfigTable";
import { RULE_LABEL_KEYS, RULE_MODES } from "../utils/guardrails";

interface SetRule {
  level: RuleLevel;
  key: string;
  mode: RuleMode;
  name: string;
}

/** What each level is called in the Type column. */
export const LEVEL_LABEL_KEYS: Record<RuleLevel, string> = {
  entities: "perms.typeEntity",
  devices: "perms.typeDevice",
  areas: "rules.levelArea",
  integrations: "rules.levelIntegration",
  domains: "perms.typeDomain",
};

/** Most specific first, the order the levels are checked in. */
const LEVEL_ORDER: Record<RuleLevel, number> = { entities: 0, devices: 1, areas: 2, integrations: 3, domains: 4 };

const keyOf = (row: SetRule) => `${row.level}:${row.key}`;
const BY_TYPE = { column: "type", dir: "asc" } as const;

export function GuardrailListWindow() {
  const shared = useGuardrailsData();
  if (shared) return <GuardrailList data={shared} />;
  // Outside the shell, such as in a test, the window keeps its own copy.
  return <GuardrailsDataProvider><OwnData /></GuardrailsDataProvider>;
}

function OwnData() {
  const data = useGuardrailsData();
  return data ? <GuardrailList data={data} /> : null;
}

function GuardrailList({ data }: { data: GuardrailsData }) {
  const { model, rules, table, unreadable, error, saveError, change, nameOf, reveal } = data;
  const ensureOpen = useEnsureOpen();
  const [chosen, setChosen] = useState<string | null>(null);

  const rows = useMemo<SetRule[]>(() => {
    const out: SetRule[] = [];
    for (const level of Object.keys(LEVEL_ORDER) as RuleLevel[]) {
      for (const [key, mode] of Object.entries(table[level] ?? {})) {
        out.push({ level, key, mode, name: nameOf(level, key) });
      }
    }
    return out;
  }, [table, nameOf]);

  if (error) return <ErrorMsg msg={error} />;
  if (!model || !rules) return <Loading />;

  // The name over what it is and its ID, so the table fits beside the Guardrails window; a
  // domain is known by its ID alone. The Type column, hidden at first, still sorts the rows.
  const typeOf = (row: SetRule) => t(LEVEL_LABEL_KEYS[row.level]);
  const columns: Column<SetRule>[] = [
    { id: "type", label: t("perms.colType"), width: 90, hidden: true, sortValue: (row) => LEVEL_ORDER[row.level], cell: typeOf },
    { id: "name", label: t("perms.colName"), width: 180, maxWidth: 260, sortValue: (row) => row.name,
      title: (row) => (row.name !== row.key ? `${row.name} (${row.key})` : row.key),
      cell: (row) => (
        <span className="rule-list-name">
          <span className="tree-friendly">{row.name}</span>
          <span className="tree-entity-id">{row.name !== row.key ? `${typeOf(row)} · ${row.key}` : typeOf(row)}</span>
        </span>
      ) },
    { id: "guardrail", label: t("rules.colGuardrail"), width: 140, sortValue: (row) => RULE_MODES.indexOf(row.mode),
      title: (row) => t(RULE_LABEL_KEYS[row.mode]),
      // The control acts on its own: choosing a button doesn't also choose the row.
      cell: (row) => (
        <span className="rule-list-control" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
          <RuleSelector value={row.mode} label={t("rules.ruleFor", { name: row.name })}
            onChange={(mode) => { void change(row.level, row.key, mode); }} />
        </span>
      ) },
  ];

  return (
    <RulesLockedContext.Provider value={unreadable}>
    <div className="guardrail-list" data-guide="window.guardrailList">
      {unreadable && <div className="banner banner-error" role="alert">{t("rules.unreadableBanner")}</div>}
      {saveError && <ErrorMsg msg={saveError} />}
      {/* Empty, the table says so in its own row, as the other lists do. An unreadable file reads as empty
          too, though its guardrails still hide everything, so only the banner shows. */}
      {(!unreadable || rows.length > 0) && <ConfigTable
        id="guardrailList"
        label={t("workspace.guardrailList")}
        defaultSort={BY_TYPE}
        columns={columns}
        rows={rows}
        rowKey={keyOf}
        selectedKey={chosen}
        empty={t("rules.listEmpty")}
        rowHelp="help.ruleListRow"
        onSelect={(row) => {
          setChosen(keyOf(row));
          reveal(row.level, row.key);
          ensureOpen("guardrails");
        }}
      />}
    </div>
    </RulesLockedContext.Provider>
  );
}
