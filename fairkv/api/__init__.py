from fastapi import APIRouter

from fairkv.api.routes import router as generate_router

api_router = APIRouter()
api_router.include_router(generate_router, prefix="", tags=["generation"])

__all__ = ["api_router"]

