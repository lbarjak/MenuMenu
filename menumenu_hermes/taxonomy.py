"""Task-oriented default taxonomy for the declared Hermes read-only actions.

Presentation data only: every placement refers to an action ID in commands.json.
"""

_CATEGORIES = [
    ("hermes-status", "Status", None),
    ("hermes-activity", "Agent / Activity", None),
    ("hermes-models", "Models", None),
    ("hermes-usage", "Usage & Context", None),
    ("hermes-jobs", "Scheduled Jobs", None),
    ("hermes-sessions", "Sessions", None),
    ("hermes-profiles", "Profiles", None),
    ("hermes-gateway", "Gateway", None),
    ("hermes-diagnostics", "Diagnostics", None),
]

_PLACEMENTS = [
    ("p-check-version-status", "hermes-status", "hermes.checkVersion"),
    ("p-check-version-diagnostics", "hermes-diagnostics", "hermes.checkVersion"),
    ("p-refresh-status-status", "hermes-status", "hermes.refreshStatus"),
    ("p-refresh-status-gateway", "hermes-gateway", "hermes.refreshStatus"),
    ("p-refresh-activity-activity", "hermes-activity", "hermes.refreshActivity"),
    ("p-refresh-models-models", "hermes-models", "hermes.refreshModels"),
    ("p-refresh-models-status", "hermes-status", "hermes.refreshModels"),
    ("p-choose-default-models", "hermes-models", "hermes.chooseDefaultModel"),
    ("p-choose-favorite-models", "hermes-models", "hermes.chooseFavoriteModel"),
    ("p-refresh-usage-usage", "hermes-usage", "hermes.refreshUsage"),
    ("p-refresh-jobs-jobs", "hermes-jobs", "hermes.refreshJobs"),
    ("p-enable-job-jobs", "hermes-jobs", "hermes.enableScheduledJob"),
    ("p-disable-job-jobs", "hermes-jobs", "hermes.disableScheduledJob"),
    ("p-run-job-jobs", "hermes-jobs", "hermes.runScheduledJobNow"),
    ("p-new-session-sessions", "hermes-sessions", "hermes.newSession"),
    ("p-resume-session-sessions", "hermes-sessions", "hermes.resumeSession"),
    ("p-refresh-sessions-sessions", "hermes-sessions", "hermes.refreshSessions"),
    ("p-select-session-sessions", "hermes-sessions", "hermes.selectSession"),
    ("p-new-session-profiles", "hermes-profiles", "hermes.newSession"),
    ("p-refresh-profiles-profiles", "hermes-profiles", "hermes.refreshProfiles"),
    ("p-select-profile-profiles", "hermes-profiles", "hermes.selectProfile"),
]

HERMES_TAXONOMY = {
    "schema": "menumenu_taxonomy_v1",
    "adapter_id": "hermes",
    "categories": [{"id": cid, "label": label, "parent_id": parent}
                   for cid, label, parent in _CATEGORIES],
    "placements": [{"id": pid, "category_id": category, "action_id": action}
                   for pid, category, action in _PLACEMENTS],
}
