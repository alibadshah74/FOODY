"""URL routes for the accounts application."""

from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register, name='register'),
    path('login/', views.login, name='login'),
    path('password/forgot/', views.password_forgot, name='password-forgot'),
    path('password/reset/', views.password_reset, name='password-reset'),
    path('password/change/', views.password_change, name='password-change'),
    # Friendly aliases for clients that prefer action-oriented names.
    path('forgot-password/', views.password_forgot_alias, name='forgot-password'),
    path('reset-password/', views.password_reset_alias, name='reset-password'),
    path('change-password/', views.password_change_alias, name='change-password'),
    path('profile/', views.profile, name='profile'),
    path('refresh/', views.refresh, name='refresh'),
    path('verify/', views.verify, name='verify'),
    path('logout/', views.logout, name='logout'),
    path('csrf/', views.csrf, name='csrf'),
]
