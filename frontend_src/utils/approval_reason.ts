import { t } from "../i18n";

// Backend-owned reason slugs are data, not operator copy. Keep their labels in
// the catalog and use this helper on every surface that renders a reason.
export const APPROVAL_REASON_LABEL_KEYS: Readonly<Record<string, string>> = {
  access_key_inactive: "approvals.reason.access_key_inactive",
  capability_denied: "approvals.reason.capability_denied",
  target_out_of_scope: "approvals.reason.target_out_of_scope",
  target_missing: "approvals.reason.target_missing",
  rate_limited_at_execution: "approvals.reason.rate_limited_at_execution",
  kill_switch: "approvals.reason.kill_switch",
  admin_cancelled: "approvals.reason.admin_cancelled",
  access_key_revoked: "approvals.reason.access_key_revoked",
  access_key_expired: "approvals.reason.access_key_expired",
  execution_failed: "approvals.reason.execution_failed",
  execution_interrupted: "approvals.reason.execution_interrupted",
  approval_format_incompatible: "approvals.reason.approval_format_incompatible",
  agent_chat_ended: "approvals.reason.agent_chat_ended",
  agent_chat_wait_timed_out: "approvals.reason.agent_chat_wait_timed_out",
  phoenix_mcp_restarted: "approvals.reason.phoenix_mcp_restarted",
  phoenix_mcp_data_wiped: "approvals.reason.phoenix_mcp_data_wiped",
  integration_removed: "approvals.reason.integration_removed",
  recovery_review_replaced: "approvals.reason.recovery_review_replaced",
  access_key_rotated: "approvals.reason.access_key_rotated",
  oauth_sign_in_removed: "approvals.reason.oauth_sign_in_removed",
  oauth_turned_off: "approvals.reason.oauth_turned_off",
  oauth_sign_in_ended: "approvals.reason.oauth_sign_in_ended",
  health_grant_ended: "approvals.reason.health_grant_ended",
  health_finding_closed: "approvals.reason.health_finding_closed",
  health_disabled: "approvals.reason.health_disabled",
  health_grant_ending: "approvals.reason.health_grant_ending",
  left_out_of_plan: "approvals.planLeftOut",
  // Stored as English before the slug existed.
  "Configuration changed; replaced by a fresh review.": "approvals.reason.recovery_review_replaced",
};

/** A rejection carrying the operator's own words asks for a modification, and reads as that; the stored status stays "rejected". */
export function asksForModification(status: string, reason: string | null | undefined): boolean {
  return status === "rejected" && !!reason && !Object.prototype.hasOwnProperty.call(APPROVAL_REASON_LABEL_KEYS, reason);
}

/** Localize a backend reason slug; preserve free-form operator/tool text. */
export function localizedApprovalReason(reason: string): string {
  const key = APPROVAL_REASON_LABEL_KEYS[reason];
  return key ? t(key) : reason;
}
