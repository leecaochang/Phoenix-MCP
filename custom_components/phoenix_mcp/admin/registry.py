"""The ordered list of admin views the integration registers."""

from __future__ import annotations

from ..view_base import PhoenixView
from .access_keys import (
    PhoenixAdminAccessKeyConnectionView, PhoenixAdminAccessKeyPresetApplyView,
    PhoenixAdminAccessKeyPresetView, PhoenixAdminAccessKeyPresetsView,
    PhoenixAdminAccessKeyRotateView, PhoenixAdminAccessKeyStatsView, PhoenixAdminAccessKeyToolsView,
    PhoenixAdminAccessKeyView,
    PhoenixAdminAccessKeysView, PhoenixAdminArchivedAccessKeyView,
    PhoenixAdminArchivedAccessKeysView,
)
from .approvals import (
    PhoenixAdminApprovalApproveView, PhoenixAdminApprovalBatchApproveView,
    PhoenixAdminApprovalRejectView, PhoenixAdminApprovalView, PhoenixAdminApprovalsView,
)
from .changes import (
    PhoenixAdminAttentionReviewView, PhoenixAdminAttentionView,
    PhoenixAdminConfigurationRecoveryRecordView, PhoenixAdminConfigurationRecoveryView,
    PhoenixAdminVersionRestoreView, PhoenixAdminVersionView, PhoenixAdminVersionsView,
)
from .health import HEALTH_VIEWS
from .logs import (
    PhoenixAdminAccessKeyAuditView, PhoenixAdminAuditView, PhoenixAdminConversationView,
    PhoenixAdminConversationsView,
)
from .oauth import (
    PhoenixAdminAccessKeyOAuthSignInView, PhoenixAdminAccessKeyOAuthView,
    PhoenixAdminAccessKeyOAuthWindowView, PhoenixAdminOAuthRequestApproveView,
    PhoenixAdminOAuthRequestDenyView, PhoenixAdminOAuthRequestView, PhoenixAdminOAuthSummaryView,
)
from .rules import PhoenixAdminRuleEffectiveView, PhoenixAdminRulesView, PhoenixAdminRuleView
from .permissions import (
    PhoenixAdminEntityHintView, PhoenixAdminEntityHintsView, PhoenixAdminEntityTreeView,
    PhoenixAdminPermissionBulkSelectView, PhoenixAdminPermissionDeviceView,
    PhoenixAdminPermissionDomainView, PhoenixAdminPermissionEntityView,
    PhoenixAdminPermissionIntegrationOptionsView, PhoenixAdminPermissionsView,
    PhoenixAdminResolveView, PhoenixAdminScopeView,
)
from .settings import (
    PhoenixAdminAiEvaluatePreferredView, PhoenixAdminAiImagePreferredView, PhoenixAdminAiTaskPreferredView, PhoenixAdminCardCatalogView,
    PhoenixAdminCatalogView,
    PhoenixAdminCommandPreviewView, PhoenixAdminInfoView, PhoenixAdminKeepSettingsView, PhoenixAdminRoutingStatisticsView,
    PhoenixAdminSettingsView, PhoenixAdminVoiceAgentPipelineView,
    PhoenixAdminVoiceAgentPreferredView, PhoenixAdminWipeView,
)


ALL_ADMIN_VIEWS: list[type[PhoenixView]] = [
    PhoenixAdminInfoView,
    PhoenixAdminCatalogView,
    PhoenixAdminArchivedAccessKeysView,
    PhoenixAdminArchivedAccessKeyView,
    PhoenixAdminAccessKeysView,
    PhoenixAdminAccessKeyView,
    PhoenixAdminAccessKeyPresetsView,
    PhoenixAdminAccessKeyPresetView,
    PhoenixAdminAccessKeyPresetApplyView,
    PhoenixAdminPermissionsView,
    PhoenixAdminPermissionIntegrationOptionsView,
    PhoenixAdminPermissionBulkSelectView,
    PhoenixAdminPermissionDomainView,
    PhoenixAdminPermissionDeviceView,
    PhoenixAdminPermissionEntityView,
    PhoenixAdminResolveView,
    PhoenixAdminAccessKeyRotateView,
    PhoenixAdminScopeView,
    PhoenixAdminEntityTreeView,
    PhoenixAdminEntityHintsView,
    PhoenixAdminEntityHintView,
    PhoenixAdminAccessKeyStatsView,
    PhoenixAdminAccessKeyToolsView,
    PhoenixAdminAccessKeyConnectionView,
    PhoenixAdminAccessKeyOAuthView,
    PhoenixAdminAccessKeyOAuthWindowView,
    PhoenixAdminAccessKeyOAuthSignInView,
    PhoenixAdminOAuthRequestView,
    PhoenixAdminOAuthRequestApproveView,
    PhoenixAdminOAuthRequestDenyView,
    PhoenixAdminOAuthSummaryView,
    PhoenixAdminAccessKeyAuditView,
    PhoenixAdminAuditView,
    PhoenixAdminConversationsView,
    PhoenixAdminConversationView,
    PhoenixAdminSettingsView,
    PhoenixAdminCommandPreviewView,
    PhoenixAdminRoutingStatisticsView,
    PhoenixAdminVoiceAgentPipelineView,
    PhoenixAdminVoiceAgentPreferredView,
    PhoenixAdminAiTaskPreferredView,
    PhoenixAdminAiEvaluatePreferredView,
    PhoenixAdminAiImagePreferredView,
    PhoenixAdminWipeView,
    PhoenixAdminKeepSettingsView,
    PhoenixAdminApprovalsView,
    PhoenixAdminApprovalView,
    PhoenixAdminApprovalApproveView,
    PhoenixAdminApprovalBatchApproveView,
    PhoenixAdminApprovalRejectView,
    PhoenixAdminAttentionView,
    PhoenixAdminAttentionReviewView,
    PhoenixAdminConfigurationRecoveryView,
    PhoenixAdminConfigurationRecoveryRecordView,
    PhoenixAdminVersionsView,
    PhoenixAdminVersionView,
    PhoenixAdminVersionRestoreView,
    PhoenixAdminRulesView,
    PhoenixAdminRuleView,
    PhoenixAdminRuleEffectiveView,
    PhoenixAdminCardCatalogView,
    *HEALTH_VIEWS,
]
