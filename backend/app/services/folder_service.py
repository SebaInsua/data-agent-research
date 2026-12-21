from uuid import UUID, uuid4

from psycopg_pool import ConnectionPool

from app.core.exceptions import ResourceNotFoundError
from app.repositories.folder_repository import (
    create_folder,
    delete_folder,
    list_folders,
    rename_folder,
)
from app.schemas.folder import FolderResponse


def create_folder_for_user(
    db_pool: ConnectionPool,
    user_id: UUID,
    name: str,
) -> FolderResponse:
    folder = create_folder(
        pool=db_pool,
        folder_id=uuid4(),
        user_id=user_id,
        name=name,
    )
    return FolderResponse(**folder)


def list_folders_for_user(
    db_pool: ConnectionPool,
    user_id: UUID,
) -> list[FolderResponse]:
    folders = list_folders(pool=db_pool, user_id=user_id)
    return [FolderResponse(**folder) for folder in folders]


def rename_folder_for_user(
    db_pool: ConnectionPool,
    folder_id: UUID,
    user_id: UUID,
    name: str,
) -> FolderResponse:
    folder = rename_folder(
        pool=db_pool,
        folder_id=folder_id,
        user_id=user_id,
        name=name,
    )
    if folder is None:
        raise ResourceNotFoundError("No se encontró la carpeta.")
    return FolderResponse(**folder)


def delete_folder_for_user(
    db_pool: ConnectionPool,
    folder_id: UUID,
    user_id: UUID,
) -> None:
    """Elimina la carpeta; sus conversaciones quedan sin carpeta."""
    if not delete_folder(pool=db_pool, folder_id=folder_id, user_id=user_id):
        raise ResourceNotFoundError("No se encontró la carpeta.")