from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.template import Template
from app.models.user import User

router = APIRouter()


class TemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    type: str
    config: dict
    created_at: datetime


class TemplateList(BaseModel):
    items: list[TemplateResponse]
    total: int
    limit: int
    offset: int


@router.get("", response_model=TemplateList)
async def list_templates(
    db: Annotated[AsyncSession, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TemplateList:
    total = await db.scalar(select(func.count()).select_from(Template))
    result = await db.scalars(select(Template).order_by(Template.name, Template.id).limit(limit).offset(offset))
    return TemplateList(items=list(result), total=total or 0, limit=limit, offset=offset)
