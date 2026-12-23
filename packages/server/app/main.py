from contextlib import asynccontextmanager
import anyio

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.auth import DbSession
from app.articles import router as articles_router
from app.auth import router as auth_router
from app.chat import router as chat_router
from app.comments import router as comments_router
from app.notifications import router as notifications_router
from app.accounts import router as accounts_router
from app.admin import router as admin_router
from app.admin_content import router as admin_content_router
from app.config import settings
from app.feed import router as feed_router
from app.event_management import router as event_management_router
from app.errors import install_error_handlers
from app.posts import router as posts_router
from app.media import router as media_router
from app.friends import router as friends_router
from app.realtime import router as realtime_router
from app.profiles import router as profiles_router
from app.marketplace import router as marketplace_router
from app.events import router as events_router
from app.oauth import router as oauth_router
from app.communities import router as communities_router
from app.search import router as search_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.media_lifecycle import cleanup_loop
    async with anyio.create_task_group() as tasks:
        tasks.start_soon(cleanup_loop)
        try:
            yield
        finally:
            tasks.cancel_scope.cancel()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
install_error_handlers(app)
app.include_router(feed_router)
app.include_router(event_management_router)
app.include_router(chat_router)
app.include_router(articles_router)
app.include_router(comments_router)
app.include_router(notifications_router)
app.include_router(media_router)
app.include_router(auth_router)
app.include_router(accounts_router)
app.include_router(admin_content_router)
app.include_router(admin_router)
app.include_router(posts_router)
app.include_router(friends_router)
app.include_router(realtime_router)
app.include_router(profiles_router)
app.include_router(marketplace_router)
app.include_router(events_router)
app.include_router(oauth_router)
app.include_router(communities_router)
app.include_router(search_router)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "service": settings.app_name,
    }


@app.get("/api/status")
def status(db: DbSession):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(503, "Database unavailable.") from exc
    return {"status": "ok", "database": "ok"}


def _register_frontend() -> None:
    """Serve the built SPA in the combined deployment image, if configured.

    Registered last so every API/WebSocket route above wins. Unknown
    non-API paths fall back to index.html for client-side routing.
    """
    dist = settings.frontend_dist
    if dist is None:
        return
    dist = dist.resolve()
    index = dist / "index.html"
    if not index.is_file():
        return

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_frontend(full_path: str):
        if (
            full_path == "api"
            or full_path.startswith(("api/", "ws", "docs", "redoc"))
            or full_path == "openapi.json"
        ):
            raise HTTPException(404, "Not found.")
        candidate = (dist / full_path).resolve() if full_path else index
        if candidate.is_file() and candidate.is_relative_to(dist):
            return FileResponse(candidate)
        return FileResponse(index)


_register_frontend()
