from django.urls import path

from . import auth_views

urlpatterns = [
    path("register", auth_views.RegisterView.as_view()),
    path("login", auth_views.LoginView.as_view()),
    path("refresh", auth_views.RefreshView.as_view()),
    path("logout", auth_views.LogoutView.as_view()),
    path("change-password", auth_views.ChangePasswordView.as_view()),
    path("switch-business/<uuid:business_uuid>", auth_views.SwitchBusinessView.as_view()),
]
