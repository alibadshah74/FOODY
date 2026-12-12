"""URL routes for the groups application."""

from django.urls import path

from apps.rotations import views as rotation_views
from apps.transactions import views as transaction_views

from . import views


app_name = 'groups'

urlpatterns = [
    path('', views.list_groups, name='list'),
    path('resolve/', views.resolve_group, name='resolve'),
    path('<uuid:group_id>/', views.retrieve_group_details, name='details'),
    path(
        '<uuid:group_id>/rotation/',
        rotation_views.retrieve_group_rotation,
        name='rotation',
    ),
    path(
        '<uuid:group_id>/sessions/',
        transaction_views.confirm_group_payment,
        name='confirm-payment',
    ),
]
