from django.contrib import admin

from .models import Group, GroupMembership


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
        lifecycle_fields = ('created_at', 'updated_at', 'archived_at')
        return identity_fields + lifecycle_fields if obj else ('id',) + lifecycle_fields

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
