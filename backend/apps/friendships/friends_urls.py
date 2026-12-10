"""URL routes for accepted friendship listings."""

from django.urls import path

from . import views


app_name = 'friends'

urlpatterns = [
    path('', views.list_friends, name='list'),
    path('<uuid:pk>/', views.remove_friendship, name='remove'),
]
