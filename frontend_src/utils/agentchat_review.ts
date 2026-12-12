// The Phoenix panel and injected Agent Chat are separate frontend bundles, but
// they share the same browser Window. A DOM event is therefore the narrow,
// synchronous bridge for completing a review opened from Agent Chat without
// coupling either bundle to the other's React tree.
export const AGENTCHAT_REVIEW_OPENED_EVENT = "phx-agentchat-review-opened";
export const AGENTCHAT_REVIEW_DECIDED_EVENT = "phx-agentchat-review-decided";
export const AGENTCHAT_REVIEW_CLOSED_EVENT = "phx-agentchat-review-closed";

export function notifyAgentChatReviewOpened(approvalId: string): void {
  window.dispatchEvent(new CustomEvent(AGENTCHAT_REVIEW_OPENED_EVENT, {
    detail: { approvalId },
  }));
}

export function notifyAgentChatReviewDecided(approvalId: string): void {
  if (!approvalId) return;
  window.dispatchEvent(new CustomEvent(AGENTCHAT_REVIEW_DECIDED_EVENT, {
    detail: { approvalId },
  }));
}

export function notifyAgentChatReviewClosed(approvalId: string): void {
  if (!approvalId) return;
  window.dispatchEvent(new CustomEvent(AGENTCHAT_REVIEW_CLOSED_EVENT, {
    detail: { approvalId },
  }));
}

/** The agent queued a new request in answer to one the administrator asked to modify. */
export const AGENTCHAT_FOLLOW_UP_EVENT = "phx-agentchat-follow-up";

export function notifyAgentChatFollowUp(previousId: string, approvalId: string): void {
  if (!previousId || !approvalId) return;
  window.dispatchEvent(new CustomEvent(AGENTCHAT_FOLLOW_UP_EVENT, {
    detail: { previousId, approvalId },
  }));
}

export function followUpApprovalIds(event: Event): { previousId: string; approvalId: string } | null {
  const detail = (event as CustomEvent<{ previousId?: unknown; approvalId?: unknown }>).detail;
  const { previousId, approvalId } = detail ?? {};
  return typeof previousId === "string" && previousId && typeof approvalId === "string" && approvalId
    ? { previousId, approvalId } : null;
}

export function reviewDecisionApprovalId(event: Event): string | null {
  const id = (event as CustomEvent<{ approvalId?: unknown }>).detail?.approvalId;
  return typeof id === "string" && id ? id : null;
}
