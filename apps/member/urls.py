from django.urls import path

from .views import MemberDetailView, MemberListCreateView, MemberPermissionsView

urlpatterns = [
    path("members", MemberListCreateView.as_view()),
    path("members/<uuid:id>", MemberDetailView.as_view()),
    path("members/<uuid:id>/permissions", MemberPermissionsView.as_view()),
]
