from rest_framework.settings import api_settings
from rest_framework.throttling import UserRateThrottle


class FriendRequestRateThrottle(UserRateThrottle):
    scope = 'friend_request'

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)

    def allow_request(self, request, view):
        # The write endpoint is throttled; read-only request listings use the
        # same URL collection without consuming the send-request allowance.
        if request.method == 'GET':
            return True
        return super().allow_request(request, view)
