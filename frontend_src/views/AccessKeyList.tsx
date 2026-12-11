import { useState, useEffect, useId, useMemo, useRef, type ReactNode } from "react";
import type { AccessKeyRecord, ArchivedAccessKeyRecord, OAuthSummary } from "../types";
import { AccessKeyCreateForm } from "../components/AccessKeyCreate";
import { ArchivedAccessKeyTable } from "../components/ArchivedAccessKeyTable";
import { api } from "../api";
import { Loading, ErrorMsg, ResultCount } from "../components/common";
import { formatDate, accessKeyStatus, accessKeyStatusLabel } from "../utils";
import { displayedLanguage, foldForSearch, localeDateTime, t, tn } from "../i18n";
import { useToolbarTools, type ToolGroup } from "../shell/tools";
import { InlineTools } from "../shell/windowTools";
import { useWindowVisible } from "../shell/visibility";
import { ConfigTable, type Column } from "../ui/table/ConfigTable";
import { Icon } from "../ui/Icon";
import { AccessKeyStatus } from "../components/AccessKeyStatus";
import { useOAuthChanges } from "../components/AccessKeyOAuth";
import { EditableAccessKeyName } from "./AccessKeyDetail";
import { FilterInput } from "../components/FilterInput";
import { ActionButton } from "../ui/ActionButton";

const MAX_ACTIVE_ACCESS_KEYS_WARNING = 50;
/** How often the list is read again while it is on screen, so Last Used and keys made elsewhere stay current. */
const UPDATE_MS = 30_000;

function relativeTime(iso: string | null): string {
  if (!iso) return t("common.never");
  const diff = Date.now() - new Date(iso).getTime();
  const s = Math.floor(diff / 1000);
  if (s < 60) return t("accessKeys.justNow");
  const m = Math.floor(s / 60);
  if (m < 60) return tn("accessKeys.minutesAgo", m);
  const h = Math.floor(m / 60);
  if (h < 24) return tn("accessKeys.hoursAgo", h);
  return tn("accessKeys.daysAgo", Math.floor(h / 24));
}

/** Scoped in plain words; Pass-Through marked, since it skips the Permissions tree. */
function AccessKeyMode({ passThrough }: { passThrough: boolean }) {
  if (!passThrough) return <>{t("accessKeys.scoped")}</>;
  return (
    <span className="phx-outcome access-key-mode-pass-through" data-help="accessKeys.passThroughModeHelp">
      <Icon name="warning" size={14} />
      {t("accessKeys.passThrough")}
    </span>
  );
}

type OAuthEntry = OAuthSummary["keys"][string];

/** How apps connect with the key: the key itself, and OAuth sign-in when it's on. */
function connectionText(k: AccessKeyRecord, entry: OAuthEntry | undefined): string {
  if (!k.oauth_enabled) return t("accessKeys.connKey");
  if (entry?.window_open_until && Date.parse(entry.window_open_until) > Date.now()) return t("accessKeys.connSignInOpen");
  const apps = entry?.sign_ins ?? 0;
  return apps > 0 ? tn("accessKeys.connOAuthApps", apps) : t("accessKeys.connOAuth");
}

/** Each OAuth key's signed-in apps and open window, refreshed with the list while it is on screen. */
function useOAuthSummary(accessKeys: AccessKeyRecord[], visible: boolean): OAuthSummary["keys"] {
  const [keys, setKeys] = useState<OAuthSummary["keys"]>({});
  // A window opened, stopped or used elsewhere on the page shows here at once.
  const [changes, setChanges] = useState(0);
  useOAuthChanges(() => setChanges((n) => n + 1));
  const anyOAuth = accessKeys.some((k) => k.oauth_enabled);
  useEffect(() => {
    if (!anyOAuth) { setKeys({}); return; }
    if (!visible) return;
    let live = true;
    const load = () => api.getOAuthSummary().then((s) => { if (live) setKeys(s.keys); }).catch(() => {});
    load();
    const timer = window.setInterval(() => { if (!document.hidden) load(); }, UPDATE_MS);
    return () => { live = false; window.clearInterval(timer); };
  }, [anyOAuth, accessKeys, changes, visible]);
  return keys;
}

const BY_NAME = { column: "name", dir: "asc" } as const;
const keyOf = (k: AccessKeyRecord): string => k.id;

/**
 * The revoked and expired keys, in a window of its own that Show Archived
 * opens below the key list. It is closed by default and
 * reads the archived keys when it opens.
 */
export function ArchivedAccessKeysWindow() {
  const [archived, setArchived] = useState<ArchivedAccessKeyRecord[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    // A failed read says so, rather than claiming there are no archived keys.
    api.listArchivedAccessKeys().then((keys) => { if (live) setArchived(keys); })
      .catch((e: unknown) => { if (live) setFailed(e instanceof Error ? e.message : t("accessKeys.loadFailed")); });
    return () => { live = false; };
  }, []);
  if (failed) return <ErrorMsg msg={failed} />;
  if (!archived) return <Loading />;
  return (
    <div className="phx-list-view access-keys-archived">
      <ArchivedAccessKeyTable accessKeys={archived} onDeleted={(id) => setArchived((prev) => prev?.filter((k) => k.id !== id) ?? null)} />
    </div>
  );
}

interface Props {
  accessKeys: AccessKeyRecord[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  /** Read the list again without a loading state; there is no Refresh button. */
  onUpdate?: () => void;
  /** Whether the Archived Access Keys window is open; the workspace keeps it so a reset can close it. */
  showArchived?: boolean;
  onShowArchived?: (show: boolean) => void;
  onOpenDetail: (id: string) => void;
  onLaunchWizard: () => void;
  showCreate: boolean;
  onOpenCreate: () => void;
  onCloseCreate: () => void;
  onOpenSettings: () => void;
  /** The key whose windows are shown below the list. */
  selectedId?: string | null;
  /** The key whose name is being edited in place, from Key Actions. */
  renamingId?: string | null;
  onRenamed?: (updated: AccessKeyRecord) => void;
  onRenameEnd?: () => void;
  /** Start renaming a key, as a double-click on its name does. */
  onStartRename?: (id: string) => void;
  /** Tools for the selected key, offered on the toolbar after the list's own. */
  selectedKeyTools?: ToolGroup | null;
  /** Notices about the selected key, shown above the list. */
  notices?: ReactNode;
}

export function AccessKeyListView({
  accessKeys, loading, error, onRefresh, onUpdate, showArchived: keptArchived, onShowArchived, onOpenDetail, onLaunchWizard, showCreate, onOpenCreate, onCloseCreate, onOpenSettings,
  selectedId = null, renamingId = null, onRenamed, onRenameEnd, onStartRename, selectedKeyTools = null, notices = null,
}: Props) {
  const [filter, setFilter] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);
  // A key is being created, or its secret is shown: the form must stay open.
  const [createBusy, setCreateBusy] = useState(false);
  const [ownArchived, setOwnArchived] = useState(false);
  const showArchived = keptArchived ?? ownArchived;
  const setShowArchived = onShowArchived ?? setOwnArchived;

  const visible = useWindowVisible();
  useEffect(() => {
    if (!visible || !onUpdate) return;
    const timer = window.setInterval(() => { if (!document.hidden) onUpdate(); }, UPDATE_MS);
    return () => clearInterval(timer);
  }, [visible, onUpdate]);

  const oauth = useOAuthSummary(accessKeys, visible);

  // The headings and statuses are translated, so a change of language rebuilds them.
  const language = displayedLanguage();
  const filtered = useMemo(() => accessKeys.filter((k) => {
    const q = foldForSearch(filter);
    if (!q) return true;
    const status = accessKeyStatus(k);
    return [k.name, status, accessKeyStatusLabel(status)]
      .some((value) => foldForSearch(value).includes(q));
  }), [accessKeys, filter, language]); // eslint-disable-line react-hooks/exhaustive-deps

  // My Workspace can show this list too, so the refused name's id is this copy's own.
  const renameErrorId = useId();
  // Read when used: the handlers are new on every render, and new columns make the table sort and measure again.
  const rename = useRef({ onRenamed, onRenameEnd, onStartRename });
  rename.current = { onRenamed, onRenameEnd, onStartRename };
  const canRename = !!onRenamed;
  const canStartRename = !!onStartRename;
  // The list as a configurable table like the other workspaces' lists.
  const columns = useMemo((): Column<AccessKeyRecord>[] => [
    // Up to 16 characters of a name show; a longer one is cut off.
    { id: "name", label: t("accessKeys.colName"), width: 160, maxWidth: 320, maxChars: 16, sortValue: (k) => k.name.toLowerCase(), title: (k) => k.name,
      cell: (k) => (k.id === renamingId && canRename
        ? <EditableAccessKeyName accessKey={k} onRenamed={(updated) => rename.current.onRenamed?.(updated)} onDone={() => rename.current.onRenameEnd?.()} onError={setRenameError} errorId={renameErrorId} />
        // A double-click on a name renames it; the second press does not select the text.
        : <span className="access-key-name" onDoubleClick={canStartRename ? () => rename.current.onStartRename?.(k.id) : undefined}
          onMouseDown={(e) => { if (e.detail > 1 && canStartRename) e.preventDefault(); }}>{k.name}</span>) },
    { id: "mode", label: t("accessKeys.colMode"), width: 130, sortValue: (k) => (k.pass_through ? 1 : 0), cell: (k) => <AccessKeyMode passThrough={k.pass_through} /> },
    { id: "connection", label: t("accessKeys.colConnection"), width: 170,
      sortValue: (k) => (k.oauth_enabled ? 1 + (oauth[k.id]?.sign_ins ?? 0) : 0),
      cell: (k) => <span data-help="accessKeys.connectionHelp">{connectionText(k, oauth[k.id])}</span> },
    { id: "status", label: t("accessKeys.colStatus"), width: 120, sortValue: (k) => accessKeyStatusLabel(accessKeyStatus(k)), cell: (k) => <AccessKeyStatus status={accessKeyStatus(k)} /> },
    { id: "created", label: t("accessKeys.colCreated"), width: 120, sortValue: (k) => k.created_at ?? "",
      title: (k) => (k.created_at ? localeDateTime(k.created_at) : undefined), cell: (k) => formatDate(k.created_at) },
    { id: "updated", label: t("accessKeys.colUpdated"), width: 130, sortValue: (k) => k.updated_at ?? "",
      title: (k) => (k.updated_at ? localeDateTime(k.updated_at) : undefined), cell: (k) => relativeTime(k.updated_at) },
    { id: "expires", label: t("accessKeys.colExpires"), width: 120, sortValue: (k) => k.expires_at ?? "9999", cell: (k) => formatDate(k.expires_at) },
    { id: "lastUsed", label: t("accessKeys.colLastUsed"), width: 120, sortValue: (k) => k.last_used_at ?? "",
      title: (k) => (k.last_used_at ? localeDateTime(k.last_used_at) : undefined), cell: (k) => relativeTime(k.last_used_at) },
  ], [renamingId, canRename, canStartRename, renameErrorId, oauth, language]); // eslint-disable-line react-hooks/exhaustive-deps

  // In the workspace shell the list's buttons and the selected key's actions sit on the toolbar.
  const groups: ToolGroup[] = [
    {
      id: "accessKeys",
      label: t("shell.tabAccessKeys"),
      tools: [
        { id: "setUpAgent", label: t("accessKeys.setUpAgent"), icon: "setupAgent", help: "help.setUpAgent", onSelect: onLaunchWizard },
        // Opens and closes the form, except while a key is being created or its
        // one-time secret is shown: closing then would lose the secret.
        { id: "create", label: t("accessKeys.createAccessKey"), icon: "add", help: "help.createAccessKey", pressed: showCreate,
          onSelect: () => { if (!showCreate) onOpenCreate(); else if (!createBusy) onCloseCreate(); } },
        { id: "archived", label: showArchived ? t("accessKeys.hideArchived") : t("accessKeys.showArchived"), icon: "archive", help: "help.showArchived", pressed: showArchived, onSelect: () => setShowArchived(!showArchived) },
      ],
    },
    ...(selectedKeyTools ? [selectedKeyTools] : []),
  ];
  const onToolbar = useToolbarTools(groups);

  function handleCreated(record: AccessKeyRecord) {
    onRefresh();
    onCloseCreate();
    onOpenDetail(record.id);
  }

  // Create Access Key opens its form in place, at the top of the window.
  const createForm = showCreate && (
    <AccessKeyCreateForm
      existingNames={accessKeys.map((k) => k.name)}
      onCreated={handleCreated}
      onClose={onCloseCreate}
      onOpenSettings={onOpenSettings}
      onBusyChange={setCreateBusy}
    />
  );

  // First run: no access keys and no filter. Show an onboarding hero that launches
  // the wizard instead of the empty table. The create form still opens here so
  // the Create Access Key tool works in the empty state.
  if (!loading && !error && accessKeys.length === 0 && !filter) {
    return (
      <div className="view-root">
        {createForm}
        <div className="card wizard-hero">
          <h3 className="wizard-hero-title">{t("accessKeys.heroTitle")}</h3>
          <p className="wizard-hero-sub">
            {t("accessKeys.heroSub")}
          </p>
          <div className="wizard-hero-actions">
            <ActionButton icon="setupAgent" label={t("accessKeys.setUpFirstAgent")} className="btn btn-primary" help="help.setUpAgent" onClick={onLaunchWizard} />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="phx-list-view access-keys-list">
      {!onToolbar && <InlineTools groups={groups} />}
      {accessKeys.length >= MAX_ACTIVE_ACCESS_KEYS_WARNING && (
        <div className="banner banner-warn">
          {t("accessKeys.maxWarning", { max: MAX_ACTIVE_ACCESS_KEYS_WARNING })}
        </div>
      )}

      {notices}
      {createForm}

      <div className="phx-filters"><div className="filter-row">
        <FilterInput onClear={() => setFilter("")} type="search" className="input" data-guide="window.accessKeys#key-list" data-help="help.accessKeyFilter" aria-label={t("accessKeys.filterAria")} placeholder={t("accessKeys.filterPlaceholder")}
          value={filter} onChange={(e) => setFilter(e.target.value)} />
        <ResultCount count={filtered.length} query={filter} />
      </div></div>
      {/* Reading the list again keeps the table in place; only a first load shows the loading state. */}
      {error && accessKeys.length > 0 && <ErrorMsg msg={error} />}
      {loading && accessKeys.length === 0 ? <Loading /> : error && accessKeys.length === 0 ? <ErrorMsg msg={error} /> : (
        <ConfigTable
          id="accessKeys"
          label={t("shell.tabAccessKeys")}
          defaultSort={BY_NAME}
          columns={columns}
          rows={filtered}
          rowKey={keyOf}
          selectedKey={selectedId}
          rowHelp="help.accessKeyRow"
          // Choosing an active key hides the archived ones.
          onSelect={(k) => { setShowArchived(false); onOpenDetail(k.id); }}
          rowLabel={(k) => [k.name, k.pass_through ? t("accessKeys.passThrough") : t("accessKeys.scoped"), accessKeyStatusLabel(accessKeyStatus(k))].join(t("common.listSeparator"))}
          // A refused new name reads under the row being renamed, not squeezed into it.
          detail={(k) => (k.id === renamingId && renameError
            ? <div id={renameErrorId} className="banner banner-error access-key-rename-error" role="alert">{renameError}</div> : null)}
          empty={<p className="audit-empty">{filter ? t("accessKeys.emptyFiltered") : t("accessKeys.empty")}</p>}
        />
      )}

    </div>
  );
}
