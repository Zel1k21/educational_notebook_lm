import asyncio
import logging
from datetime import datetime, timedelta, timezone

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.celery_app import celery_app
from app.core.config import settings
from app.models.pending_file_deletion import PendingFileDeletion
from app.services.storage import storage


logger = logging.getLogger(__name__)


async def process_file_deletions() -> None:
    engine = create_async_engine(settings.database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine)
    try:
        async with sessions() as db:
            rows = await db.scalars(
                select(PendingFileDeletion)
                .where(PendingFileDeletion.retry_at <= func.now())
                .order_by(PendingFileDeletion.retry_at, PendingFileDeletion.file_path)
                .limit(10)
                .with_for_update(skip_locked=True)
            )
            for pending in rows:
                try:
                    await storage.delete(pending.file_path)
                except (BotoCoreError, ClientError, OSError):
                    pending.retry_at = datetime.now(timezone.utc) + timedelta(minutes=1)
                    logger.warning("MinIO file deletion failed; will retry")
                else:
                    await db.delete(pending)
            await db.commit()
    finally:
        await engine.dispose()


@celery_app.task(name="app.tasks.file_deletions.run_file_deletions", expires=60)
def run_file_deletions() -> None:
    asyncio.run(process_file_deletions())
