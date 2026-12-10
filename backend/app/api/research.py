from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import brand_in_workspace, get_membership
from app.jobs import enqueue_research, run_research_job
from app.models import (
    ContentIdea,
    ContentOpportunity,
    GapRecommendation,
    JobRecord,
    Membership,
    OpportunitySource,
    ResearchReport,
    ResearchRun,
    ResearchSource,
    SearchQueryRecord,
    utcnow,
)
from app.present import opportunity_out, report_out, run_out, source_out
from app.schemas import ResearchStart

router = APIRouter(tags=["research"])


@router.delete("/research/runs/{run_id}")
def delete_run(run_id: str, membership: Membership = Depends(get_membership), db: Session = Depends(get_db)):
    run = _run(db, membership.workspace_id, run_id)
    if run.status in {"queued", "running", "pausing", "stopping"}:
        raise HTTPException(status_code=409, detail="Stop the research run and wait for it to finish before deleting it.")

    opportunity_ids = [row[0] for row in db.query(ContentOpportunity.id).filter(ContentOpportunity.run_id == run.id).all()]
    source_ids = [row[0] for row in db.query(ResearchSource.id).filter(ResearchSource.run_id == run.id).all()]
    if opportunity_ids:
        db.query(ContentIdea).filter(ContentIdea.opportunity_id.in_(opportunity_ids)).update(
            {ContentIdea.opportunity_id: None}, synchronize_session=False
        )
        db.query(GapRecommendation).filter(GapRecommendation.opportunity_id.in_(opportunity_ids)).update(
            {GapRecommendation.opportunity_id: None}, synchronize_session=False
        )
        db.query(OpportunitySource).filter(OpportunitySource.opportunity_id.in_(opportunity_ids)).delete(
            synchronize_session=False
        )
    if source_ids:
        db.query(OpportunitySource).filter(OpportunitySource.source_id.in_(source_ids)).delete(
            synchronize_session=False
        )
    db.query(ResearchReport).filter(ResearchReport.run_id == run.id).delete(synchronize_session=False)
    db.query(SearchQueryRecord).filter(SearchQueryRecord.run_id == run.id).delete(synchronize_session=False)
    db.query(JobRecord).filter(JobRecord.research_run_id == run.id).delete(synchronize_session=False)
    db.query(ContentOpportunity).filter(ContentOpportunity.run_id == run.id).delete(synchronize_session=False)
    db.query(ResearchSource).filter(ResearchSource.run_id == run.id).delete(synchronize_session=False)
    db.delete(run)
    db.commit()
    return {"deleted": True}


@router.post("/research/runs/{run_id}/{action}")
async def control_run(
    run_id: str,
    action: str,
    background: BackgroundTasks,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    if action not in {"pause", "restart", "stop"}:
        raise HTTPException(status_code=404, detail="Research action not found.")
    run = _run(db, membership.workspace_id, run_id)
    job = db.query(JobRecord).filter(JobRecord.research_run_id == run.id).one_or_none()
    if action == "pause":
        if run.status == "queued":
            run.status = "paused"
            if job: job.status = "paused"
        elif run.status == "running":
            run.status = "pausing"
        else:
            raise HTTPException(status_code=409, detail="Only queued or running research can be paused.")
    elif action == "stop":
        if run.status in {"queued", "paused"}:
            run.status = "stopped"
            run.finished_at = utcnow()
            if job: job.status = "stopped"
        elif run.status == "running":
            run.status = "stopping"
        else:
            raise HTTPException(status_code=409, detail="This research run cannot be stopped in its current state.")
    else:
        if run.status not in {"paused", "interrupted"}:
            raise HTTPException(status_code=409, detail="Only paused or interrupted research can be restarted.")
        run.status = "queued"
        run.stage = "queued"
        run.finished_at = None
        if job:
            job.status = "queued"
            job.error = None
        db.commit()
        run.execution = await enqueue_research(run.id)
        db.commit()
        if run.execution == "inline":
            background.add_task(run_research_job, run.id, "inline")
        db.refresh(run)
        return run_out(run)
    db.commit()
    db.refresh(run)
    return run_out(run)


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
        background.add_task(run_research_job, run.id, "inline")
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
    from app.models import AudienceSignal, ConversationTheme, ResearchFinding, ResearchStageRecord
    from app.present import iso

    run = _run(db, membership.workspace_id, run_id)
    queries = db.query(SearchQueryRecord).filter(SearchQueryRecord.run_id == run.id).all()
    sources = db.query(ResearchSource).filter(ResearchSource.run_id == run.id).all()
    opportunities = db.query(ContentOpportunity).filter(ContentOpportunity.run_id == run.id).all()
    signals = db.query(AudienceSignal).filter(AudienceSignal.run_id == run.id).all()
    themes = db.query(ConversationTheme).filter(ConversationTheme.run_id == run.id).all()
    stages = db.query(ResearchStageRecord).filter(ResearchStageRecord.run_id == run.id).order_by(ResearchStageRecord.started_at.asc()).all()
    findings = db.query(ResearchFinding).filter(ResearchFinding.run_id == run.id).all()
    report = db.query(ResearchReport).filter(ResearchReport.run_id == run.id).one_or_none()
    return {
        "run": run_out(run),
        "stages": [
            {
                "id": st.id,
                "stage_name": st.stage_name,
                "status": st.status,
                "input_count": st.input_count,
                "output_count": st.output_count,
                "rejected_count": st.rejected_count,
                "retry_count": st.retry_count,
                "error": st.error,
                "started_at": iso(st.started_at),
                "finished_at": iso(st.finished_at),
            }
            for st in stages
        ],
        "findings": [
            {
                "id": f.id,
                "finding_type": f.finding_type,
                "title": f.title,
                "description": f.description,
                "source_ids": list(f.source_ids or []),
                "excerpts": list(f.excerpts or []),
                "confidence": f.confidence,
                "first_observed_at": iso(f.first_observed_at),
                "last_observed_at": iso(f.last_observed_at),
            }
            for f in findings
        ],
        "queries": [{"id": q.id, "query": q.query, "rationale": q.rationale} for q in queries],
        "sources": [source_out(source) for source in sources],
        "signals": [
            {
                "id": s.id,
                "signal_type": s.signal_type,
                "summary": s.summary,
                "source_title": s.source_title,
                "source_url": s.source_url,
                "source_excerpt": s.source_excerpt,
                "source_type": s.source_type,
                "published_at": iso(s.published_at),
            }
            for s in signals
        ],
        "themes": [
            {
                "id": t.id,
                "title": t.title,
                "problem_statement": t.problem_statement,
                "why_it_matters": t.why_it_matters,
                "audience_segment": t.audience_segment,
                "recurrence": t.recurrence,
                "signal_count": t.signal_count,
                "independent_source_count": t.independent_source_count,
                "coverage_status": t.coverage_status,
                "coverage_explanation": t.coverage_explanation,
                "matched_brand_content": list(t.matched_brand_content or []),
            }
            for t in themes
        ],
        "opportunities": [opportunity_out(item) for item in opportunities],
        "report": report_out(report) if report else None,
    }


@router.post("/research/runs/{run_id}/retry-stage")
async def retry_failed_stage(
    run_id: str,
    background: BackgroundTasks,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    from sqlalchemy.orm.attributes import flag_modified

    run = _run(db, membership.workspace_id, run_id)
    if run.status not in {"failed", "interrupted", "partially_completed"}:
        raise HTTPException(status_code=409, detail="Only failed or interrupted runs can retry a stage.")
    run.status = "queued"
    run.error = None
    run.finished_at = None
    run.retry_count = (run.retry_count or 0) + 1
    run.config = {**(run.config or {}), "allow_retry": True}
    flag_modified(run, "config")
    job = db.query(JobRecord).filter(JobRecord.research_run_id == run.id).one_or_none()
    if job is not None:
        job.status = "queued"
        job.error = None
    execution = await enqueue_research(run.id)
    run.execution = execution
    db.commit()
    if execution == "inline":
        background.add_task(run_research_job, run.id, "inline")
    db.refresh(run)
    return run_out(run)


@router.get("/research/findings")
def list_findings(
    brand_id: str,
    finding_type: str = "",
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    from app.models import ResearchFinding
    from app.present import iso

    brand_in_workspace(db, membership, brand_id)
    q = db.query(ResearchFinding).filter(
        ResearchFinding.workspace_id == membership.workspace_id,
        ResearchFinding.brand_id == brand_id,
    )
    if finding_type.strip():
        q = q.filter(ResearchFinding.finding_type == finding_type.strip().lower())
    rows = q.order_by(ResearchFinding.created_at.desc()).limit(60).all()
    return {
        "findings": [
            {
                "id": f.id,
                "run_id": f.run_id,
                "finding_type": f.finding_type,
                "title": f.title,
                "description": f.description,
                "source_ids": list(f.source_ids or []),
                "excerpts": list(f.excerpts or []),
                "confidence": f.confidence,
                "first_observed_at": iso(f.first_observed_at),
                "last_observed_at": iso(f.last_observed_at),
            }
            for f in rows
        ]
    }


@router.get("/research/signals")
def list_signals(
    brand_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    from app.models import AudienceSignal
    from app.present import iso

    brand_in_workspace(db, membership, brand_id)
    rows = (
        db.query(AudienceSignal)
        .filter(AudienceSignal.workspace_id == membership.workspace_id, AudienceSignal.brand_id == brand_id)
        .order_by(AudienceSignal.created_at.desc())
        .limit(60)
        .all()
    )
    return {
        "signals": [
            {
                "id": s.id,
                "run_id": s.run_id,
                "signal_type": s.signal_type,
                "summary": s.summary,
                "source_title": s.source_title,
                "source_url": s.source_url,
                "source_excerpt": s.source_excerpt,
                "source_type": s.source_type,
                "published_at": iso(s.published_at),
            }
            for s in rows
        ]
    }


@router.get("/research/themes")
def list_themes(
    brand_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    from app.models import ConversationTheme

    brand_in_workspace(db, membership, brand_id)
    rows = (
        db.query(ConversationTheme)
        .filter(ConversationTheme.workspace_id == membership.workspace_id, ConversationTheme.brand_id == brand_id)
        .order_by(ConversationTheme.created_at.desc())
        .limit(30)
        .all()
    )
    return {
        "themes": [
            {
                "id": t.id,
                "run_id": t.run_id,
                "title": t.title,
                "problem_statement": t.problem_statement,
                "why_it_matters": t.why_it_matters,
                "audience_segment": t.audience_segment,
                "recurrence": t.recurrence,
                "signal_count": t.signal_count,
                "independent_source_count": t.independent_source_count,
                "coverage_status": t.coverage_status,
                "coverage_explanation": t.coverage_explanation,
                "matched_brand_content": list(t.matched_brand_content or []),
            }
            for t in rows
        ]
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


@router.post("/opportunities/{opportunity_id}/status")
def set_opportunity_status(
    opportunity_id: str,
    payload: dict,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    row = db.get(ContentOpportunity, opportunity_id)
    if row is None or row.workspace_id != membership.workspace_id:
        raise HTTPException(status_code=404, detail="Opportunity not found.")
    status = str(payload.get("status") or "").strip().lower()
    if status not in {"discovered", "saved", "dismissed"}:
        raise HTTPException(status_code=422, detail="Status must be discovered, saved, or dismissed.")
    row.status = status
    db.commit()
    db.refresh(row)
    return opportunity_out(row)


def _run(db: Session, workspace_id: str, run_id: str) -> ResearchRun:
    run = db.get(ResearchRun, run_id)
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status_code=404, detail="Research run not found.")
    return run
