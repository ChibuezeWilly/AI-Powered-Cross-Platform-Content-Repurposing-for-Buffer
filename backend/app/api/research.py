from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import brand_in_workspace, get_membership
from app.jobs import enqueue_research, run_research_job
from app.models import ContentOpportunity, JobRecord, Membership, ResearchReport, ResearchRun, ResearchSource
from app.present import opportunity_out, report_out, run_out, source_out
from app.schemas import ResearchStart

router = APIRouter(tags=["research"])


@router.post("/research/runs")
async def start_run(
    payload: ResearchStart,
    background: BackgroundTasks,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand = brand_in_workspace(db, membership, payload.brand_id)
    config = {"focus_topics": [topic.strip() for topic in payload.focus_topics if topic.strip()]}
    if payload.time_window_hours is not None:
        config["time_window_hours"] = payload.time_window_hours
    run = ResearchRun(
        workspace_id=membership.workspace_id,
        brand_id=brand.id,
        status="queued",
        stage="queued",
        config=config,
        execution="inline",
    )
    db.add(run)
    db.flush()
    db.add(
        JobRecord(
            workspace_id=membership.workspace_id,
            research_run_id=run.id,
            task_name="research_run",
            status="queued",
        )
    )
    db.commit()
    db.refresh(run)
    execution = await enqueue_research(run.id)
    run.execution = execution
    db.commit()
    if execution == "inline":
        background.add_task(run_research_job, run.id)
    db.refresh(run)
    return run_out(run)


@router.get("/research/runs")
def list_runs(
    brand_id: str | None = None,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    query = db.query(ResearchRun).filter(ResearchRun.workspace_id == membership.workspace_id)
    if brand_id:
        brand_in_workspace(db, membership, brand_id)
        query = query.filter(ResearchRun.brand_id == brand_id)
    runs = query.order_by(ResearchRun.created_at.desc()).limit(30).all()
    return {"runs": [run_out(run) for run in runs]}


@router.get("/research/runs/{run_id}")
def get_run(run_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    run = _run(db, membership.workspace_id, run_id)
    sources = db.query(ResearchSource).filter(ResearchSource.run_id == run.id).all()
    opportunities = db.query(ContentOpportunity).filter(ContentOpportunity.run_id == run.id).all()
    report = db.query(ResearchReport).filter(ResearchReport.run_id == run.id).one_or_none()
    return {
        "run": run_out(run),
        "sources": [source_out(source) for source in sources],
        "opportunities": [opportunity_out(item) for item in opportunities],
        "report": report_out(report) if report else None,
    }


@router.get("/opportunities")
def list_opportunities(
    brand_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand_in_workspace(db, membership, brand_id)
    rows = (
        db.query(ContentOpportunity)
        .filter(ContentOpportunity.workspace_id == membership.workspace_id, ContentOpportunity.brand_id == brand_id)
        .order_by(ContentOpportunity.research_date.desc())
        .limit(50)
        .all()
    )
    return {"opportunities": [opportunity_out(row) for row in rows]}


@router.get("/opportunities/{opportunity_id}")
def get_opportunity(opportunity_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    row = db.get(ContentOpportunity, opportunity_id)
    if row is None or row.workspace_id != membership.workspace_id:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    return opportunity_out(row)


def _run(db: Session, workspace_id: str, run_id: str) -> ResearchRun:
    run = db.get(ResearchRun, run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found.")
    return run
