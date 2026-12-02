"""Check the live US models for input drift and accuracy on real outcomes (apps/assessments/monitoring.py)."""
import json

from django.core.management.base import BaseCommand

from apps.assessments.monitoring import run_model_monitoring


class Command(BaseCommand):
    help = 'Monitor the live fraud and repair-cost models on recent claims and store the results.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=30, help='How many days of claims to check (default 30)')
        parser.add_argument('--dry-run', action='store_true', help='Print the results without storing them')

    def handle(self, *args, **options):
        result = run_model_monitoring(days=options['days'], save=not options['dry_run'])
        self.stdout.write(json.dumps(result, indent=2, default=str))
        flagged = [name for name in ('fraud', 'repair_cost') if result[name].get('retrain_recommended')]
        if flagged:
            self.stdout.write(self.style.WARNING('Retraining recommended for: ' + ', '.join(flagged)))
        else:
            self.stdout.write(self.style.SUCCESS('No retraining needed.'))
