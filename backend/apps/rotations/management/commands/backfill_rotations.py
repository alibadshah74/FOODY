import json

from django.core.management.base import BaseCommand, CommandError

from apps.groups.models import Group

from ...services import (
    RotationInitializationError,
    initialize_group_rotation,
)


class Command(BaseCommand):
    help = 'Initialize safe historical rotation snapshots for existing groups.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Validate and report without creating rotation records.',
        )
        parser.add_argument(
            '--batch-size',
            type=int,
            default=100,
            help='Number of groups loaded per iterator batch (default: 100).',
        )

    def handle(self, *args, **options):
        batch_size = options['batch_size']
        if batch_size < 1:
            raise CommandError('--batch-size must be at least 1.')

        summary = {
            'dry_run': options['dry_run'],
            'groups_inspected': 0,
            'rotations_initialized': 0,
            'already_initialized_groups': 0,
            'archived_snapshots_initialized': 0,
            'groups_skipped': 0,
            'integrity_failures': 0,
            'failure_reasons': {},
        }

        try:
            groups = Group.objects.order_by('id').iterator(chunk_size=batch_size)
            for group in groups:
                summary['groups_inspected'] += 1
                try:
                    result = initialize_group_rotation(
                        group,
                        dry_run=options['dry_run'],
                    )
                except RotationInitializationError as exc:
                    if exc.reason in {
                        'rotation_inconsistency',
                        'group_key_mismatch',
                        'membership_inconsistency',
                    }:
                        summary['integrity_failures'] += 1
                    else:
                        summary['groups_skipped'] += 1
                    reason = exc.reason
                    summary['failure_reasons'][reason] = (
                        summary['failure_reasons'].get(reason, 0) + 1
                    )
                    continue

                if result.status == 'already_initialized':
                    summary['already_initialized_groups'] += 1
                    continue

                if result.status in {'initialized', 'would_initialize'}:
                    summary['rotations_initialized'] += 1
                    if group.status == Group.Status.ARCHIVED:
                        summary['archived_snapshots_initialized'] += 1

        except Exception as exc:
            raise CommandError(f'Rotation backfill failed unexpectedly: {exc}') from exc

        self.stdout.write(json.dumps(summary, sort_keys=True))
