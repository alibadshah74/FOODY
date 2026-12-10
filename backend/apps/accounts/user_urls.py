"""URL routes for user discovery endpoints."""

from django.urls import path

from . import views


app_name = 'users'

urlpatterns = [
    path('search/', views.user_search, name='search'),
]
