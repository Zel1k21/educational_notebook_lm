from contextlib import asynccontextmanager
import asyncio

from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from redis.asyncio import Redis
from sqlalchemy import text
from app.api.auth import router as auth_router
from app.api.users import router as users_router
from app.api.artifacts import router as artifacts_router
from app.api.templates import router as templates_router
from app.api.materials import router as materials_router
from app.api.generations import router as generations_router
from app.api.projects import router as projects_router
from app.api.artifact_chat import router as artifact_chat_router
from app.core.database import engine
from app.core.config import settings
from app.services.storage import storage
from app.api.teacher_chat import router as teacher_chat_router
from app.api.folders import router as folders_router
from app.api.publications import router as publications_router

@asynccontextmanager
async def lifespan(_: FastAPI):
    await storage.ensure_buckets()
    yield
    await engine.dispose()


app = FastAPI(title="Рокфор", lifespan=lifespan)
app.mount("/curriculum", StaticFiles(directory="/frontend/curriculum", check_dir=False), name="curriculum")
app.include_router(auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(users_router, prefix="/api/users", tags=["users"])
app.include_router(artifacts_router, prefix="/api/artifacts", tags=["artifacts"])
app.include_router(templates_router, prefix="/api/templates", tags=["templates"])
app.include_router(materials_router, prefix="/api/materials", tags=["materials"])
app.include_router(generations_router, prefix="/api/generations", tags=["generations"])
app.include_router(projects_router, prefix="/api/projects", tags=["projects"])
app.include_router(artifact_chat_router, prefix="/api/projects", tags=["chat"])
app.include_router(teacher_chat_router, prefix="/api/projects", tags=["chat"])
app.include_router(folders_router, prefix="/api", tags=["folders"])
app.include_router(publications_router, prefix="/api/publications", tags=["publications"])


@app.get("/", include_in_schema=False)
async def frontend() -> FileResponse:
    return FileResponse("/frontend/rokfor-documents.html")


@app.get("/health/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
async def ready() -> dict[str, str]:
    redis = Redis.from_url(settings.redis_url)
    try:
        async with engine.connect() as connection:
            version = await connection.scalar(text("SELECT version_num FROM alembic_version LIMIT 1"))
            if version is None:
                raise RuntimeError("Database migrations are not applied")
        await redis.ping()
        await asyncio.to_thread(storage.client.list_buckets)
    except Exception:
        raise HTTPException(status_code=503, detail="A required dependency is unavailable") from None
    finally:
        await redis.aclose()
    return {"status": "ok"}
