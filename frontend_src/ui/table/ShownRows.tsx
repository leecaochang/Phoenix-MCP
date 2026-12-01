/**
 * The footer of a list that holds every row already and shows a page of them at a time (Health Findings,
 * MESA Profiles, Suggested Profiles): how many show of how many, and Load More while some are hidden.
 * Only a list longer than one page has it.
 */

import { localeNumber, t } from "../../i18n";
import { ActionButton } from "../ActionButton";
import { shownCount, type RowLimit } from "./rowLimit";

export function ShownRows({ count, rowLimit, guide }: { count: number; rowLimit: RowLimit; guide?: string }) {
  if (rowLimit.step === null || count <= rowLimit.step) return null;
  return (
    <div className="phx-table-footer">
      <span className="conversation-secondary">{t("conversations.showing", { shown: localeNumber(shownCount(count, rowLimit.limit)), total: localeNumber(count) })}</span>
      {rowLimit.hidden(count) && (
        <ActionButton icon="loadMore" label={t("common.loadMore")} guide={guide}
          helpText={t("help.healthScopeMore", { count: localeNumber(rowLimit.step) })} onClick={rowLimit.more} />
      )}
    </div>
  );
}
