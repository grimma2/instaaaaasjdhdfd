from bot.handlers.common import router as common_router
from bot.handlers.jobs import router as jobs_router
from bot.handlers.setup import router as setup_router
from bot.handlers.upload import router as upload_router

__all__ = ["common_router", "setup_router", "jobs_router", "upload_router"]
