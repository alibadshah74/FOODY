"""Move existing local profile images into the configured durable storage."""

from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, default_storage
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User


class Command(BaseCommand):
    help = (
        'Copy profile images from backend/media into the configured storage and '
        'update their database names. Existing files are removed only after a '
        'successful database update.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--delete-local',
            action='store_true',
            help='Delete the local source file after it has been migrated.',
        )

    def handle(self, *args, **options):
        if not getattr(settings, 'CLOUDINARY_ENABLED', False):
            raise CommandError(
                'Enable DJANGO_CLOUDINARY_ENABLED before migrating existing profile images.'
            )

        local_storage = FileSystemStorage(location=settings.MEDIA_ROOT)
        migrated = 0
        skipped = 0

        for user in User.objects.exclude(profile_image='').exclude(profile_image__isnull=True):
            old_name = user.profile_image.name
            if old_name.startswith('foody/profile_photos/'):
                skipped += 1
                continue

            if not local_storage.exists(old_name):
                self.stdout.write(self.style.WARNING(f'Skipping missing local image for {user.pk}.'))
                skipped += 1
                continue

            source_path = Path(old_name)
            with local_storage.open(old_name, 'rb') as source_file:
                target_name = default_storage.save(
                    f'foody/profile_photos/{source_path.stem}.webp',
                    ContentFile(source_file.read()),
                )
            user.profile_image.name = target_name
            user.save(update_fields=['profile_image'])
            if options['delete_local']:
                local_storage.delete(old_name)
            migrated += 1

        self.stdout.write(
            self.style.SUCCESS(f'Migrated {migrated} profile image(s); skipped {skipped}.')
        )
