import uuid
import jwt
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import decode_access_token
from app.models.user import User
from app.services.publications import publish, read

router = APIRouter()


class PublishRequest(BaseModel):
    project_id: uuid.UUID
    topic_folder_id: uuid.UUID
    document_key: str = Field(min_length=1, max_length=100)
    html: str = Field(min_length=1, max_length=6_000_000)
    is_private: bool = False


@router.post("")
async def create(data: PublishRequest, db: Annotated[AsyncSession, Depends(get_db)], user: Annotated[User, Depends(get_current_user)]) -> dict[str, str]:
    item = await publish(db, user.id, data.project_id, data.topic_folder_id, data.document_key, data.html, data.is_private)
    return {"token": str(item.token)}


@router.get("/{token}/file")
async def file(token: uuid.UUID, db: Annotated[AsyncSession, Depends(get_db)], authorization: Annotated[str | None, Header()] = None) -> Response:
    user_id = None
    if authorization and authorization.startswith("Bearer "):
        try:
            user_id = decode_access_token(authorization[7:])
        except (jwt.PyJWTError, ValueError, TypeError):
            pass
    content = await read(db, token, user_id)
    return Response(content, media_type="text/html", headers={"Content-Security-Policy": "sandbox allow-scripts", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
