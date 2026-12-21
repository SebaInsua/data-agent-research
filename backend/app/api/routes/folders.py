from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.api.dependencies import get_current_user
from app.schemas.folder import (
    CreateFolderRequest,
    FolderResponse,
)
from app.services.folder_service import (
    create_folder_for_user,
    delete_folder_for_user,
    list_folders_for_user,
    rename_folder_for_user,
)

router = APIRouter(
    prefix="/folders",
    tags=["Folders"],
    dependencies=[Depends(get_current_user)]
)


@router.get("", response_model=list[FolderResponse])
def get_all_folders(
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return list_folders_for_user(
        db_pool=request.app.state.db_pool,
        user_id=current_user["id"],
    )


@router.post("", response_model=FolderResponse, status_code=status.HTTP_201_CREATED)
def create_folder(
    payload: CreateFolderRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return create_folder_for_user(
        db_pool=request.app.state.db_pool,
        user_id=current_user["id"],
        name=payload.name,
    )


@router.patch("/{folder_id}", response_model=FolderResponse)
def rename_folder(
    folder_id: UUID,
    payload: CreateFolderRequest,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    return rename_folder_for_user(
        db_pool=request.app.state.db_pool,
        folder_id=folder_id,
        user_id=current_user["id"],
        name=payload.name,
    )


@router.delete("/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_folder(
    folder_id: UUID,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    delete_folder_for_user(
        db_pool=request.app.state.db_pool,
        folder_id=folder_id,
        user_id=current_user["id"],
    )