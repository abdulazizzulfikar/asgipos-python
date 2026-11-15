from django.urls import path

from .views import (
    AvailableTeamMembersView,
    CommissionRateDetailView,
    CommissionRateListCreateView,
    TeamMemberDetailView,
    TeamMemberListCreateView,
    TimeOffDetailView,
    TimeOffListCreateView,
)

urlpatterns = [
    path("team/members", TeamMemberListCreateView.as_view()),
    path("team/members/<uuid:id>", TeamMemberDetailView.as_view()),
    path("team/available", AvailableTeamMembersView.as_view()),
    path("team/members/<uuid:team_member_id>/commission-rates", CommissionRateListCreateView.as_view()),
    path("commission-rates/<uuid:id>", CommissionRateDetailView.as_view()),
    path("team/time-off", TimeOffListCreateView.as_view()),
    path("team/time-off/<uuid:id>", TimeOffDetailView.as_view()),
]
