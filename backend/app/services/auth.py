from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.models.project import Project
from app.models.class_folder import ClassFolder
from app.models.topic_folder import TopicFolder
from app.repositories.users import get_by_email
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse


async def register(db: AsyncSession, data: RegisterRequest) -> User:
    email = data.email.lower()
    if await get_by_email(db, email):
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(email=email, password_hash=hash_password(data.password), name=data.name)
    db.add(user)
    try:
        await db.flush()
        class_folder = ClassFolder(user_id=user.id, name="Без класса", is_default=True)
        db.add(class_folder)
        await db.flush()
        project = Project(user_id=user.id, class_folder_id=class_folder.id, name="Без названия", is_default=True)
        db.add(project)
        await db.flush()
        db.add(TopicFolder(user_id=user.id, project_id=project.id, name="Общие материалы", is_default=True))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from None
    await db.refresh(user)
    return user


async def login(db: AsyncSession, data: LoginRequest) -> TokenResponse:
    user = await get_by_email(db, data.email.lower())
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password", headers={"WWW-Authenticate": "Bearer"})
    return TokenResponse(access_token=create_access_token(user.id))
