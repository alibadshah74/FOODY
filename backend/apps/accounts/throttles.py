"""Throttles for account authentication endpoints."""

from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.settings import api_settings


class LoginRateThrottle(AnonRateThrottle):
    scope = 'login'

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)


class PasswordRecoveryRateThrottle(AnonRateThrottle):
    scope = 'password_recovery'

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)


class PasswordResetRateThrottle(AnonRateThrottle):
    scope = 'password_reset'

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)


class PasswordChangeRateThrottle(UserRateThrottle):
    scope = 'password_change'

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)


class UserSearchRateThrottle(UserRateThrottle):
    scope = 'user_search'

    def get_rate(self):
        return api_settings.DEFAULT_THROTTLE_RATES.get(self.scope)
