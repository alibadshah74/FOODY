from django.contrib import admin

from .models import Payment, PaymentParticipantSnapshot


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'group',
        'payer_display',
        'amount',
        'currency',
        'status',
        'rotation_version_before',
        'rotation_version_after',
        'created_at',
    )
    list_filter = ('currency', 'status')
    search_fields = (
        'id',
        'group__group_key',
        'payer_membership__user__name',
    )
    ordering = ('-created_at', '-id')
    readonly_fields = (
        'id',
        'group',
        'payer_membership',
        'amount',
        'currency',
        'notes',
        'status',
        'rotation_version_before',
        'rotation_version_after',
        'created_at',
    )
    fields = readonly_fields
    actions = None

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'group',
            'payer_membership__user',
        )

    @admin.display(description='Payer', ordering='payer_membership__user__name')
    def payer_display(self, obj):
        return obj.payer_membership.user.name

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PaymentParticipantSnapshot)
class PaymentParticipantSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        'payment',
        'membership',
        'user_id_snapshot',
        'display_name_snapshot',
        'rotation_position',
    )
    search_fields = (
        'payment__group__group_key',
        'membership__user__name',
        'display_name_snapshot',
        'user_id_snapshot',
    )
    ordering = ('payment', 'rotation_position', 'id')
    readonly_fields = (
        'id',
        'payment',
        'membership',
        'user_id_snapshot',
        'display_name_snapshot',
        'rotation_position',
    )
    fields = readonly_fields
    actions = None

    def get_queryset(self, request):
        return super().get_queryset(request).select_related(
            'payment__group',
            'membership__user',
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
