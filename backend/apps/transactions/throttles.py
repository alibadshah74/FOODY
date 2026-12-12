"""Rate limits for transaction endpoints."""

from rest_framework.throttling import UserRateThrottle


class PaymentConfirmationRateThrottle(UserRateThrottle):
    """Limit state-changing confirmations while allowing normal retries."""

    scope = 'payment_confirmation'

    def allow_request(self, request, view):
        # GET history is read-only and must not consume the confirmation
        # throttle. POST retains the dedicated state-changing limit.
        if request.method == 'GET':
            return True
        return super().allow_request(request, view)
