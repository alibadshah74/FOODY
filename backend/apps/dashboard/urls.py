from django.urls import path

from . import views


app_name = 'dashboard'

urlpatterns = [
    path('', views.retrieve_dashboard, name='retrieve'),
]
