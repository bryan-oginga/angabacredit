from celery import shared_task

from .indexnow import submit_urls


@shared_task(ignore_result=True)
def submit_indexnow(urls):
    submit_urls(urls)
