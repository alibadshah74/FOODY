"""Version one API routes."""

from django.conf import settings
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView


urlpatterns = [
    *([
        path('schema/', SpectacularAPIView.as_view(), name='schema'),
        path('docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
        path('redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
    ] if settings.API_DOCS_ENABLED else []),
    path('accounts/', include('apps.accounts.urls')),
    path('users/', include('apps.accounts.user_urls')),
    path('friends/', include('apps.friendships.friends_urls')),
    path('friend-requests/', include('apps.friendships.request_urls')),
    path('friendships/', include('apps.friendships.urls')),
    path('groups/', include('apps.groups.urls')),
    path('rotations/', include('apps.rotations.urls')),
    path('transactions/', include('apps.transactions.urls')),
    path('dashboard/', include('apps.dashboard.urls')),
    path('', include('apps.common.urls')),
]
