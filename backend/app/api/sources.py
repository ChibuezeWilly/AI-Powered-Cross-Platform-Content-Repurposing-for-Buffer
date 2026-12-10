"""First-party source uploads, existing brand content import, and public source inspection."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import brand_in_workspace, get_membership
from app.models import (
    BrandContentItem,
    FirstPartySource,
    Integration,
    Membership,
    ResearchSource,
)
from app.present import iso, source_out
from app.services.repurpose import fetch_buffer_posts
from app.textutil import trim_text

router = APIRouter(prefix="/sources", tags=["sources"])


class BrandContentIn(BaseModel):
    brand_id: str
    title: str = Field(min_length=2, max_length=400)
    url: str = ""
    platform: str = "website"
    source_kind: str = "imported"
    content_text: str = Field(min_length=10, max_length=50000)
    topics: list[str] = Field(default_factory=list)


class FirstPartyTextIn(BaseModel):
    brand_id: str
    title: str = Field(min_length=2, max_length=300)
    source_kind: str = "feedback"
    content: str = Field(min_length=5, max_length=100000)


def _parse_first_party_text(raw: str, filename: str = "") -> list[dict[str, str]]:
    text = raw.strip()
    if not text:
        return []
    if filename.lower().endswith(".csv") or ("," in text.splitlines()[0] and len(text.splitlines()) > 1):
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames:
            entries: list[dict[str, str]] = []
            for idx, row in enumerate(reader):
                parts = [f"{k}: {v}".strip() for k, v in row.items() if v and str(v).strip()]
                joined = " | ".join(parts)
                if joined:
                    entries.append({"id": f"row-{idx + 1}", "text": trim_text(joined, 600)})
                if len(entries) >= 100:
                    break
            if entries:
                return entries
    paragraphs = [p.strip() for p in text.replace("\r\n", "\n").split("\n\n") if p.strip()]
    if len(paragraphs) <= 1:
        paragraphs = [line.strip() for line in text.splitlines() if line.strip()]
    return [{"id": f"entry-{idx + 1}", "text": trim_text(p, 600)} for idx, p in enumerate(paragraphs[:100])]


def first_party_out(row: FirstPartySource) -> dict[str, Any]:
    return {
        "id": row.id,
        "brand_id": row.brand_id,
        "title": row.title,
        "source_kind": row.source_kind,
        "filename": row.filename,
        "entry_count": row.entry_count,
        "entries": list(row.entries or [])[:20],
        "created_at": iso(row.created_at),
    }


def brand_content_out(row: BrandContentItem) -> dict[str, Any]:
    return {
        "id": row.id,
        "brand_id": row.brand_id,
        "title": row.title,
        "url": row.url,
        "source_kind": row.source_kind,
        "platform": row.platform,
        "published_at": iso(row.published_at),
        "excerpt": row.excerpt,
        "topics": list(row.topics or []),
        "is_demo": row.is_demo,
        "created_at": iso(row.created_at),
    }


@router.get("")
def list_sources(
    brand_id: str | None = None,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    target_brand = brand_id or membership.active_brand_id
    if target_brand:
        brand_in_workspace(db, membership, target_brand)

    pub_q = db.query(ResearchSource).filter(ResearchSource.workspace_id == membership.workspace_id)
    fp_q = db.query(FirstPartySource).filter(FirstPartySource.workspace_id == membership.workspace_id)
    bc_q = db.query(BrandContentItem).filter(BrandContentItem.workspace_id == membership.workspace_id)

    if target_brand:
        pub_q = pub_q.filter(ResearchSource.brand_id == target_brand)
        fp_q = fp_q.filter(FirstPartySource.brand_id == target_brand)
        bc_q = bc_q.filter(BrandContentItem.brand_id == target_brand)

    return {
        "public_sources": [source_out(s) for s in pub_q.order_by(ResearchSource.retrieved_at.desc()).limit(60).all()],
        "first_party_sources": [first_party_out(s) for s in fp_q.order_by(FirstPartySource.created_at.desc()).all()],
        "brand_content": [brand_content_out(b) for b in bc_q.order_by(BrandContentItem.created_at.desc()).all()],
    }


@router.post("/upload")
async def upload_first_party_file(
    brand_id: str = Form(...),
    title: str = Form(...),
    source_kind: str = Form("csv_feedback"),
    file: UploadFile = File(...),
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand_in_workspace(db, membership, brand_id)
    raw_bytes = await file.read()
    if len(raw_bytes) > 2_000_000:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 2 MB limit.")
    raw_text = raw_bytes.decode("utf-8", errors="replace")
    entries = _parse_first_party_text(raw_text, file.filename or "")
    if not entries:
        raise HTTPException(status_code=422, detail="No readable entries found in the uploaded file.")

    row = FirstPartySource(
        workspace_id=membership.workspace_id,
        brand_id=brand_id,
        title=title.strip()[:300],
        source_kind=source_kind.strip()[:48] or "csv_feedback",
        filename=(file.filename or "")[:300],
        raw_text=raw_text[:100_000],
        entries=entries,
        entry_count=len(entries),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"source": first_party_out(row)}


@router.post("/first-party")
def create_first_party_text(
    payload: FirstPartyTextIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand_in_workspace(db, membership, payload.brand_id)
    entries = _parse_first_party_text(payload.content, "")
    if not entries:
        raise HTTPException(status_code=422, detail="Provide at least one feedback item or line.")
    row = FirstPartySource(
        workspace_id=membership.workspace_id,
        brand_id=payload.brand_id,
        title=payload.title.strip(),
        source_kind=payload.source_kind.strip()[:48] or "feedback",
        filename="",
        raw_text=payload.content[:100_000],
        entries=entries,
        entry_count=len(entries),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"source": first_party_out(row)}


@router.delete("/first-party/{source_id}")
def delete_first_party_source(
    source_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    row = db.get(FirstPartySource, source_id)
    if row is None or row.workspace_id != membership.workspace_id:
        raise HTTPException(status_code=404, detail="First-party source not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True}


@router.post("/brand-content")
def add_brand_content(
    payload: BrandContentIn,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand_in_workspace(db, membership, payload.brand_id)
    url = payload.url.strip()
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=422, detail="URL must start with http:// or https://")
    row = BrandContentItem(
        workspace_id=membership.workspace_id,
        brand_id=payload.brand_id,
        title=payload.title.strip(),
        url=url,
        source_kind=payload.source_kind.strip()[:48] or "imported",
        platform=payload.platform.strip()[:48] or "website",
        excerpt=trim_text(payload.content_text, 400),
        content_text=payload.content_text.strip(),
        topics=[t.strip() for t in payload.topics if t.strip()][:10],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"item": brand_content_out(row)}


@router.post("/brand-content/sync-buffer")
def sync_buffer_brand_content(
    brand_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    brand_in_workspace(db, membership, brand_id)
    integration = (
        db.query(Integration)
        .filter(Integration.workspace_id == membership.workspace_id, Integration.provider == "buffer")
        .one_or_none()
    )
    if integration is None or integration.status != "connected":
        raise HTTPException(status_code=400, detail="Buffer is not connected in this workspace.")
    posts = fetch_buffer_posts(db, membership.workspace_id, statuses=["sent"], limit=30)
    existing_urls = {
        row.excerpt
        for row in db.query(BrandContentItem)
        .filter(BrandContentItem.workspace_id == membership.workspace_id, BrandContentItem.brand_id == brand_id)
        .all()
    }
    added = 0
    for post in posts:
        text = (post.get("text") or "").strip()
        excerpt = trim_text(text, 400)
        if not text or excerpt in existing_urls:
            continue
        db.add(
            BrandContentItem(
                workspace_id=membership.workspace_id,
                brand_id=brand_id,
                title=trim_text(text, 100),
                url="",
                source_kind="buffer_post",
                platform=post.get("platform") or "social",
                excerpt=excerpt,
                content_text=text,
                topics=[],
            )
        )
        added += 1
    db.commit()
    return {"added": added}


@router.delete("/brand-content/{item_id}")
def delete_brand_content(
    item_id: str,
    membership: Membership = Depends(get_membership),
    db: Session = Depends(get_db),
):
    row = db.get(BrandContentItem, item_id)
    if row is None or row.workspace_id != membership.workspace_id:
        raise HTTPException(status_code=404, detail="Brand content item not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True}
