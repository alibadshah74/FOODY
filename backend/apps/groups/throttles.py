from rest_framework.throttling import UserRateThrottle


class GroupResolutionRateThrottle(UserRateThrottle):
    scope = 'group_resolution'


class GroupLifecycleRateThrottle(UserRateThrottle):
    scope = 'group_lifecycle'
