from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.services.auth import login, register

router = APIRouter()


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(data: RegisterRequest, db: Annotated[AsyncSession, Depends(get_db)]) -> UserResponse:
    return await register(db, data)


@router.post("/login", response_model=TokenResponse)
async def login_user(data: LoginRequest, db: Annotated[AsyncSession, Depends(get_db)]) -> TokenResponse:
    return await login(db, data)
