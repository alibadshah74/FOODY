"""URL routes for shared backend functionality."""

from django.urls import path

from apps.common import views


app_name = 'common'

urlpatterns = [
    path('health/', views.health, name='health'),
    path('readiness/', views.readiness, name='readiness'),
]
