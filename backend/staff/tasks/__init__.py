# Celery autodiscovery imports this package only: import each task module so it registers.
from .collection_month_end_summary import send_collection_month_end_summary_task
