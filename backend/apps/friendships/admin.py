from django.contrib import admin

from .models import Friendship


@admin.register(Friendship)
class FriendshipAdmin(admin.ModelAdmin):
    list_display = ('sender', 'receiver', 'status', 'created_at', 'updated_at')
    list_filter = ('status',)
    search_fields = ('sender__email', 'sender__name', 'receiver__email', 'receiver__name')
    readonly_fields = ('id', 'created_at', 'updated_at')
    raw_id_fields = ('sender', 'receiver')
