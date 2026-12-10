"""URL routes for friend-request operations."""

from django.urls import path

from . import views


app_name = 'friend-requests'

urlpatterns = [
    path('', views.create_friend_request, name='create'),
    path('<uuid:pk>/accept/', views.accept_friend_request, name='accept'),
    path('<uuid:pk>/reject/', views.reject_friend_request, name='reject'),
]
