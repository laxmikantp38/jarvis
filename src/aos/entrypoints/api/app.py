"""The local interface.

Bound to loopback and nowhere else (AD-5). Every section exists so the
navigation does not lie about what the system has; the ones with no data yet
say so plainly rather than rendering a zero (NFR-18).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI

from aos.entrypoints.api.activity_api import register_activity_api
from aos.entrypoints.api.ai_api import register_ai_api
from aos.entrypoints.api.alarms_api import register_alarms_api
from aos.entrypoints.api.approvals_api import register_approvals
from aos.entrypoints.api.automations_api import register_automations_api
from aos.entrypoints.api.budget_api import register_budget_api
from aos.entrypoints.api.calendar_api import register_calendar_api
from aos.entrypoints.api.chiku_api import register_chiku_api
from aos.entrypoints.api.command_api import register_command_api
from aos.entrypoints.api.companion_api import register_companion_api
from aos.entrypoints.api.computer_api import register_computer_api
from aos.entrypoints.api.conversation_live import register_conversation_live
from aos.entrypoints.api.creator_api import register_creator_api
from aos.entrypoints.api.dev_api import register_dev_api
from aos.entrypoints.api.devices_api import register_devices_api
from aos.entrypoints.api.escalation_api import register_escalation_api
from aos.entrypoints.api.eval_api import register_eval_api
from aos.entrypoints.api.event_pages import register_events
from aos.entrypoints.api.feedback_api import register_feedback_api
from aos.entrypoints.api.floor import register_floor
from aos.entrypoints.api.growth_api import register_growth_api
from aos.entrypoints.api.guard import OwnWindowOnly
from aos.entrypoints.api.identity_api import register_identity_api
from aos.entrypoints.api.media_api import register_media_api
from aos.entrypoints.api.meeting_api import register_meeting_api
from aos.entrypoints.api.notifications_api import register_notifications_api
from aos.entrypoints.api.overview_pages import register_interface, register_overview
from aos.entrypoints.api.project_pages import register_project_pages
from aos.entrypoints.api.pwa_api import register_pwa
from aos.entrypoints.api.reports_api import register_reports_api
from aos.entrypoints.api.settings_api import register_settings_api
from aos.entrypoints.api.social_api import register_social_api
from aos.entrypoints.api.social_insight_api import register_social_insight_api
from aos.entrypoints.api.social_review_api import register_social_review_api
from aos.entrypoints.api.studio_api import register_studio_api
from aos.entrypoints.api.system_api import register_system_api
from aos.entrypoints.api.talking_api import register_talking_api
from aos.entrypoints.api.tasks_api import register_tasks_api
from aos.entrypoints.api.team_api import register_team_api
from aos.entrypoints.api.today_api import register_today_api
from aos.entrypoints.api.voice_live_api import register_voice_live_api
from aos.entrypoints.api.workforce_api import register_workforce_api
from aos.entrypoints.api.workspace_api import register_workspace_api
from aos.entrypoints.api.youtube_oauth_api import register_youtube_oauth_api

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime


def create_app(runtime: Runtime) -> FastAPI:
    app = FastAPI(title="Personal agent", docs_url=None, redoc_url=None)
    app.add_middleware(OwnWindowOnly, port=runtime.settings.server.port)

    register_project_pages(app, runtime)
    register_floor(app, runtime)
    register_events(app, runtime)
    register_overview(app, runtime)
    register_approvals(app, runtime)
    register_escalation_api(app, runtime)
    register_ai_api(app, runtime)
    register_budget_api(app, runtime)
    register_voice_live_api(app, runtime)  # before /api/voice/... of the media routes
    register_companion_api(app, runtime)
    register_identity_api(app, runtime)
    register_media_api(app, runtime)
    register_workspace_api(app, runtime)
    register_social_api(app, runtime)
    register_social_review_api(app, runtime)
    register_social_insight_api(app, runtime)
    register_chiku_api(app, runtime)
    register_youtube_oauth_api(app, runtime)
    register_creator_api(app, runtime)
    register_calendar_api(app, runtime)
    register_tasks_api(app, runtime)
    register_command_api(app, runtime)
    register_computer_api(app, runtime)
    register_devices_api(app, runtime)
    register_conversation_live(app, runtime)
    register_today_api(app, runtime)
    register_workforce_api(app, runtime)  # before /api/team/{key}/{verb}
    register_team_api(app, runtime)
    register_meeting_api(app, runtime)
    register_notifications_api(app, runtime)
    register_settings_api(app, runtime)
    register_alarms_api(app, runtime)
    register_automations_api(app, runtime)
    register_reports_api(app, runtime)
    register_growth_api(app, runtime)
    register_feedback_api(app, runtime)
    register_activity_api(app, runtime)
    register_eval_api(app, runtime)
    register_dev_api(app, runtime)
    register_studio_api(app, runtime)
    register_system_api(app, runtime)
    register_talking_api(app, runtime)
    register_pwa(app, runtime)
    register_interface(app, runtime)
    return app
