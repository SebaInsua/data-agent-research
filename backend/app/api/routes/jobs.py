from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import get_current_user
from app.schemas.job import (
    CreateJobRequest,
    JobResponse,
    RespondToInterventionRequest,
)
from app.services.job_service import (
    create_job_for_conversation,
    get_job_state,
    respond_to_job_intervention,
)

router = APIRouter(
    prefix="/jobs",
    tags=["Jobs"],
    dependencies=[Depends(get_current_user)],
)


@router.post("", response_model=JobResponse)
def create_job_endpoint(
    request: CreateJobRequest,
    http_request: Request,
    current_user: dict = Depends(get_current_user),
):
    return create_job_for_conversation(
        request,
        http_request.app.state.db_pool,
        http_request.app.state.data_agent_client,
        user_id=current_user["id"],
    )


@router.post(
    "/{job_id}/interventions/{intervention_id}/respond",
    response_model=JobResponse,
)
def respond_to_intervention_endpoint(
    job_id: UUID,
    intervention_id: UUID,
    request: RespondToInterventionRequest,
    http_request: Request,
    current_user: dict = Depends(get_current_user),
):
    return respond_to_job_intervention(
        job_id,
        intervention_id,
        request,
        http_request.app.state.db_pool,
        http_request.app.state.data_agent_client,
        user_id=current_user["id"],
    )


@router.get("/{job_id}", response_model=JobResponse)
def get_job_endpoint(
    job_id: UUID,
    http_request: Request,
    current_user: dict = Depends(get_current_user),
):
    return get_job_state(
        job_id,
        http_request.app.state.db_pool,
        http_request.app.state.data_agent_client,
        user_id=current_user["id"],
    )
