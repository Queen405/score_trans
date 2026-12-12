from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Query, UploadFile
from fastapi.responses import FileResponse, Response

from ..dependencies import get_file_actions
from ..responses import preview_image
from ...exec.files.actions import FileActions
from ...models.files.schemas import (
    FilesExistRequest,
    FilesExistResponse,
    RotateFileRequest,
    UploadResponse,
)

router = APIRouter(prefix="/files", tags=["files"])


@router.post("/upload", response_model=UploadResponse)
async def upload_file(
    file: UploadFile = ...,
    actions: FileActions = Depends(get_file_actions),
) -> UploadResponse:
    return await asyncio.to_thread(actions.upload_file, file)


@router.post("/exists", response_model=FilesExistResponse)
async def files_exist(
    req: FilesExistRequest,
    actions: FileActions = Depends(get_file_actions),
) -> FilesExistResponse:
    return await asyncio.to_thread(actions.files_exist, req.file_ids)


@router.get("/{file_id}/pdf-page")
async def preview_pdf_page(
    file_id: str,
    page_index: int = Query(ge=0),
    target_width: int = Query(default=1200, ge=64, le=16384),
    rotation: int = 0,
    actions: FileActions = Depends(get_file_actions),
) -> Response:
    content, width, height = await asyncio.to_thread(
        actions.render_pdf_page,
        file_id,
        page_index=page_index,
        target_width=target_width,
        rotation=rotation,
    )
    return preview_image(content, width, height)


@router.post("/{file_id}/rotate", response_model=UploadResponse)
async def rotate_file(
    file_id: str,
    req: RotateFileRequest,
    actions: FileActions = Depends(get_file_actions),
) -> UploadResponse:
    return await asyncio.to_thread(actions.rotate_file, file_id, req.direction)


@router.get(
    "/{file_id}/thumbnail",
    response_class=Response,
    responses={
        200: {
            "content": {"image/png": {"schema": {"type": "string", "format": "binary"}}}
        }
    },
)
async def preview_image_thumbnail(
    file_id: str,
    actions: FileActions = Depends(get_file_actions),
) -> Response:
    content = await asyncio.to_thread(actions.render_image_thumbnail, file_id)
    return Response(
        content, media_type="image/png", headers={"Cache-Control": "private, no-store"}
    )


@router.get("/{file_id}")
async def download_file(
    file_id: str,
    actions: FileActions = Depends(get_file_actions),
) -> FileResponse:
    path, media_type = await asyncio.to_thread(actions.download_file, file_id)
    return FileResponse(
        path,
        media_type=media_type,
        filename=path.name,
        headers={"Cache-Control": "private, no-store"},
    )


@router.delete("/{file_id}")
async def delete_file(
    file_id: str,
    actions: FileActions = Depends(get_file_actions),
) -> dict[str, str]:
    return await asyncio.to_thread(actions.delete_file, file_id)
