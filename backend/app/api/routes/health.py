from fastapi import APIRouter
from app.core.exceptions import ServiceUnavailableError

router = APIRouter(
    prefix="/health",
    tags=["Health"]
)

@router.get("")
def health_check():
    return {
        "status": "ok",
        "application": "OfficeFlow AI"
    }