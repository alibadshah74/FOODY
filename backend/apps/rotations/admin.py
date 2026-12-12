from django.contrib import admin

from .models import GroupRotation, RotationMember


@admin.register(GroupRotation)
class GroupRotationAdmin(admin.ModelAdmin):
    list_display = (
        'group',
        'current_membership',
        'current_payer_display',
        'version',
        'initialized_at',
        'updated_at',
    )
    search_fields = (
        'group__group_key',
        'current_membership__user__email',
        'current_membership__user__name',
    )
    ordering = ('-initialized_at', '-id')
    raw_id_fields = ('group', 'current_membership')
    readonly_fields = (
        'id',
        'group',
        'current_membership',
        'version',
        'initialized_at',
        'updated_at',
    )

    @admin.display(description='Current payer', ordering='current_membership__user')
    def current_payer_display(self, obj):
        return obj.current_payer

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return True

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RotationMember)
class RotationMemberAdmin(admin.ModelAdmin):
    list_display = ('rotation', 'membership', 'position', 'created_at')
    search_fields = (
        'rotation__group__group_key',
        'membership__user__email',
        'membership__user__name',
    )
    ordering = ('rotation', 'position', 'id')
    raw_id_fields = ('rotation', 'membership')
    readonly_fields = ('id', 'rotation', 'membership', 'position', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return True

    def has_delete_permission(self, request, obj=None):
        return False
