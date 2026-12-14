from celery import Celery

from app.core.config import settings

celery_app = Celery("teacher_platform", broker=settings.redis_url, include=["app.tasks.generation", "app.tasks.file_deletions"])
celery_app.conf.update(task_serializer="json", accept_content=["json"], result_backend=None, task_default_queue=settings.celery_queue, task_acks_late=True, worker_prefetch_multiplier=1)
celery_app.conf.beat_schedule["cleanup-deleted-source-files"] = {
    "task": "app.tasks.file_deletions.run_file_deletions",
    "schedule": 30.0,
    "options": {"expires": 30},
}
