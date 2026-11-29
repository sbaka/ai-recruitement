import time
from fastapi import APIRouter, Depends

from backend.dependencies.auth import require_key
from backend.models.actions import ApproveIn
from backend.models.workflows import WorkflowIn, DryRunIn
from backend.repositories.DAL import connect
from backend.services.workflows import workflow, list_workflows, save_workflow, runs, dry_run, send_message

router = APIRouter(prefix='/api/workflows', dependencies=[Depends(require_key)])


@router.get('')
def index():
    return list_workflows()


@router.post('', status_code=201)
def create(data: WorkflowIn):
    return save_workflow(data)


# Static paths must precede the workflow ID route.
@router.get('/runs')
def recent_runs():
    return runs()


@router.post('/messages/{message_id}/approve')
def approve_message(message_id: str, data: ApproveIn):
    return send_message(message_id, data.body)


@router.get('/{workflow_id}')
def get(workflow_id: str):
    return workflow(workflow_id)


@router.put('/{workflow_id}')
def update(workflow_id: str, data: WorkflowIn):
    return save_workflow(data, workflow_id)


@router.delete('/{workflow_id}')
def delete(workflow_id: str):
    workflow(workflow_id)
    with connect() as db:
        db.execute('UPDATE workflows SET enabled=0,deleted_at=?,updated_at=? WHERE id=?', (time.time(),time.time(),workflow_id))
    return {'status': 'deleted'}


@router.get('/{workflow_id}/runs')
def history(workflow_id: str):
    workflow(workflow_id)
    return runs(workflow_id)


@router.post('/{workflow_id}/dry-run')
def test(workflow_id: str, data: DryRunIn):
    return dry_run(workflow_id, data.application_id)
