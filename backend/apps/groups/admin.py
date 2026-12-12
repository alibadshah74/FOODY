from django.contrib import admin

from .models import (
    Group,
    GroupLifecycleApproval,
    GroupLifecycleRequest,
    GroupMembership,
)


@admin.register(Group)
class GroupAdmin(admin.ModelAdmin):
    list_display = (
        'group_key',
        'created_by',
        'status',
        'created_at',
        'updated_at',
        'archived_at',
    )
    list_filter = ('status',)
    search_fields = ('group_key', 'created_by__email', 'created_by__name')
    ordering = ('-created_at', '-id')

    def get_readonly_fields(self, request, obj=None):
        identity_fields = ('id', 'group_key', 'created_by')
        if obj is not None and self._has_initialized_rotation(obj):
            identity_fields += ('first_payer',)
        lifecycle_fields = ('created_at', 'updated_at', 'archived_at')
        return identity_fields + lifecycle_fields if obj else ('id',) + lifecycle_fields

    @staticmethod
    def _has_initialized_rotation(obj):
        try:
            return obj.rotation is not None
        except AttributeError:
            return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions


@admin.register(GroupMembership)
class GroupMembershipAdmin(admin.ModelAdmin):
    list_display = ('group', 'user', 'status', 'joined_at', 'exited_at')
    list_filter = ('status',)
    search_fields = ('group__group_key', 'user__email', 'user__name')
    ordering = ('-joined_at', '-id')
    raw_id_fields = ('group', 'user')

    def get_readonly_fields(self, request, obj=None):
        identity_fields = ('id', 'group', 'user')
        history_fields = ('joined_at',)
        return identity_fields + history_fields if obj else ('id',) + history_fields

    def has_delete_permission(self, request, obj=None):
        return False

    def get_actions(self, request):
        actions = super().get_actions(request)
        actions.pop('delete_selected', None)
        return actions


@admin.register(GroupLifecycleRequest)
class GroupLifecycleRequestAdmin(admin.ModelAdmin):
    list_display = (
        'group',
        'operation',
        'status',
        'requested_by_membership',
        'created_at',
        'expires_at',
        'resolved_at',
        'executed_at',
    )
    list_filter = ('operation', 'status')
    search_fields = ('group__group_key', 'requested_by_membership__user__name')
    ordering = ('-created_at', '-id')
    raw_id_fields = ('group', 'requested_by_membership')
    readonly_fields = (
        'id',
        'group',
        'requested_by_membership',
        'operation',
        'status',
        'created_at',
        'expires_at',
        'resolved_at',
        'executed_at',
        'resolution_reason',
    )
    fields = readonly_fields
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(GroupLifecycleApproval)
class GroupLifecycleApprovalAdmin(admin.ModelAdmin):
    list_display = (
        'request',
        'membership',
        'display_name_snapshot',
        'decision',
        'created_at',
        'decided_at',
    )
    list_filter = ('decision',)
    search_fields = (
        'request__group__group_key',
        'display_name_snapshot',
        'user_id_snapshot',
    )
    ordering = ('-created_at', '-id')
    raw_id_fields = ('request', 'membership')
    readonly_fields = (
        'id',
        'request',
        'membership',
        'user_id_snapshot',
        'display_name_snapshot',
        'decision',
        'created_at',
        'decided_at',
    )
    fields = readonly_fields
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
