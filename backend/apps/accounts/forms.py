from django.contrib.auth.forms import UserChangeForm as DjangoUserChangeForm
from django.contrib.auth.forms import UserCreationForm as DjangoUserCreationForm

from .models import User


class UserCreationForm(DjangoUserCreationForm):
    class Meta:
        model = User
        fields = ('email', 'name', 'profile_image')


class UserChangeForm(DjangoUserChangeForm):
    class Meta:
        model = User
        fields = (
            'email',
            'name',
            'profile_image',
            'is_active',
            'is_staff',
            'is_superuser',
            'groups',
            'user_permissions',
        )
