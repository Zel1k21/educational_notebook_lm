from datetime import datetime

from sqlalchemy import DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class PendingFileDeletion(Base):
    __tablename__ = "pending_file_deletions"

    file_path: Mapped[str] = mapped_column(Text, primary_key=True)
    retry_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
