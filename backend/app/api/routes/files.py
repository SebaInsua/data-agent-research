from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import get_current_user
from app.repositories.file_repository import create_file
from app.schemas.file import FileUploadResponse
from app.services.file_service import inspect_file, save_upload


router = APIRouter(prefix="/files", tags=["Files"])


@router.post("/upload", response_model=FileUploadResponse)
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    uploaded = None

    try:
        uploaded = await save_upload(
            upload_file=file,
            user_id=current_user["id"],
        )

        inspection = await run_in_threadpool(inspect_file, uploaded["path"])

        # El registro se crea después de validar e inspeccionar el archivo.
        # Si falla la persistencia, el archivo físico se elimina en el except.
        saved_file = create_file(
            pool=request.app.state.db_pool,
            file_id=uploaded["file_id"],
            user_id=current_user["id"],
            filename=uploaded["filename"],
            extension=uploaded["extension"],
            size=uploaded["size"],
            storage_path=str(uploaded["path"].resolve()),
            inspection=inspection,
        )

        return {
            "file_id": saved_file["id"],
            "filename": saved_file["filename"],
            "extension": saved_file["extension"],
            "size": saved_file["size"],
            "inspection": saved_file["inspection"],
        }

    except ValueError as exc:
        if uploaded is not None:
            uploaded["path"].unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    except Exception:
        if uploaded is not None:
            uploaded["path"].unlink(missing_ok=True)
        raise
