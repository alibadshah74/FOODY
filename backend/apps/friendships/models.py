import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Greatest, Least


class Friendship(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        REJECTED = 'rejected', 'Rejected'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_friendships',
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='received_friendships',
    )
    status = models.CharField(
        max_length=10,
        choices=Status,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-created_at',)
        constraints = [
            models.CheckConstraint(
                condition=~Q(sender=F('receiver')),
                name='friendships_sender_not_receiver',
            ),
            models.UniqueConstraint(
                Least('sender', 'receiver'),
                Greatest('sender', 'receiver'),
                name='friendships_unique_user_pair',
            ),
        ]
        indexes = [
            models.Index(
                fields=('sender', 'status'),
                name='friendships_sender_status',
            ),
            models.Index(
                fields=('receiver', 'status'),
                name='friendships_receiver_status',
            ),
        ]

    def __str__(self):
        return f'{self.sender} -> {self.receiver} ({self.get_status_display()})'
