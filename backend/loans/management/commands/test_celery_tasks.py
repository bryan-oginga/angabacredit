from django.core.management.base import BaseCommand
from loans.tasks.repayment_reminders import send_loan_repayment_reminders
from loans.tasks.penalties import recalculate_loan_penalties
from loans.tasks.mark_overdue import mark_overdue_loans_task


class Command(BaseCommand):
    help = "Test Celery beat tasks manually (synchronous by default)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--task",
            type=str,
            choices=["reminders", "penalties", "overdue", "all"],
            default="all",
            help="Which task to run",
        )
        parser.add_argument(
            "--async",
            action="store_true",
            help="Run async via Celery (requires a worker to be running)",
        )

    def handle(self, *args, **options):
        task = options["task"]
        use_async = options["async"]

        tasks = {
            "reminders": send_loan_repayment_reminders,
            "penalties": recalculate_loan_penalties,
            "overdue":   mark_overdue_loans_task,
        }

        tasks_to_run = tasks.items() if task == "all" else [(task, tasks[task])]

        for name, task_func in tasks_to_run:
            self.stdout.write(f"\nRunning {name}...")
            try:
                if use_async:
                    result = task_func.delay()
                    self.stdout.write(self.style.SUCCESS(f"✓ {name} queued: {result.id}"))
                else:
                    result = task_func()
                    self.stdout.write(self.style.SUCCESS(f"✓ {name} completed: {result}"))
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"✗ {name} failed: {str(e)}"))
