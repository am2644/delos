import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import require_admin
from ..database import get_db
from ..models import Lead
from ..schemas import LeadOut, LeadStats, LeadUpdateRequest

router = APIRouter(prefix="/leads", tags=["leads"])

_TEMPERATURES = ("hot", "warm", "cold")
_STATUSES = ("new", "contacted", "booked", "won", "lost")
_SORTS = ("newest", "oldest", "score_desc")

_CSV_COLUMNS = [
    "id",
    "created_at",
    "customer_name",
    "phone",
    "city",
    "cities",
    "nearest_showroom",
    "space_type",
    "interests",
    "area_sqm",
    "preferred_style",
    "estimated_budget",
    "budget_tier",
    "intent_score",
    "temperature",
    "pipeline_status",
    "ai_status",
    "labels",
    "notes",
    "ai_summary",
    "session_id",
]


def _parse_filter_value(
    value: Optional[str], allowed: tuple[str, ...], name: str
) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned or cleaned == "all":
        return None
    if cleaned not in allowed:
        raise HTTPException(status_code=422, detail=f"Invalid {name}: {value}")
    return cleaned


def _matches_search(lead: Lead, needle: str) -> bool:
    haystacks = [
        lead.customer_name,
        lead.phone,
        lead.city,
        " ".join(lead.cities or []),
        lead.space_type,
        " ".join(lead.interests or []),
        lead.preferred_style,
        lead.ai_summary,
        lead.notes,
        " ".join(lead.labels or []),
        lead.nearest_showroom.city if lead.nearest_showroom else None,
    ]
    return any(needle in (value or "").lower() for value in haystacks)


def _matches_city(lead: Lead, city_value: str) -> bool:
    if (lead.city or "").strip().lower() == city_value:
        return True
    return any(str(city).strip().lower() == city_value for city in (lead.cities or []))


def _filter_leads(
    db: Session,
    *,
    temperature: Optional[str] = None,
    status: Optional[str] = None,
    city: Optional[str] = None,
    q: Optional[str] = None,
    sort: Optional[str] = "newest",
) -> list[Lead]:
    temperature_value = _parse_filter_value(temperature, _TEMPERATURES, "temperature")
    status_value = _parse_filter_value(status, _STATUSES, "status")
    sort_value = (sort or "newest").strip().lower()
    if sort_value not in _SORTS:
        raise HTTPException(status_code=422, detail=f"Invalid sort: {sort}")
    city_value = (city or "").strip().lower()
    if city_value == "all":
        city_value = ""
    needle = (q or "").strip().lower()

    leads = list(
        db.scalars(select(Lead).order_by(Lead.created_at.desc(), Lead.id.desc())).all()
    )
    filtered: list[Lead] = []
    for lead in leads:
        if temperature_value and lead.temperature != temperature_value:
            continue
        if status_value and (lead.pipeline_status or "new").lower() != status_value:
            continue
        if city_value and not _matches_city(lead, city_value):
            continue
        if needle and not _matches_search(lead, needle):
            continue
        filtered.append(lead)

    if sort_value == "oldest":
        filtered.reverse()
    elif sort_value == "score_desc":
        filtered.sort(key=lambda lead: (-int(lead.intent_score or 0), -lead.id))
    return filtered


@router.get("/stats", response_model=LeadStats)
def lead_stats(
    db: Session = Depends(get_db),
    _admin: str = Depends(require_admin),
):
    leads = list(db.scalars(select(Lead)).all())
    stats = LeadStats(total=len(leads))
    for lead in leads:
        temperature = lead.temperature
        setattr(stats, temperature, getattr(stats, temperature) + 1)
        pipeline = (lead.pipeline_status or "new").lower()
        if pipeline in _STATUSES:
            setattr(stats, pipeline, getattr(stats, pipeline) + 1)
    return stats


@router.get("/export")
def export_leads(
    temperature: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    sort: str = Query(default="newest"),
    db: Session = Depends(get_db),
    _admin: str = Depends(require_admin),
):
    leads = _filter_leads(
        db, temperature=temperature, status=status, city=city, q=q, sort=sort
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(_CSV_COLUMNS)
    for lead in leads:
        writer.writerow(
            [
                lead.id,
                lead.created_at.isoformat() if lead.created_at else "",
                lead.customer_name or "",
                lead.phone or "",
                lead.city or "",
                ", ".join(lead.cities or []),
                lead.nearest_showroom.city if lead.nearest_showroom else "",
                lead.space_type or "",
                ", ".join(lead.interests or []),
                lead.area_sqm if lead.area_sqm is not None else "",
                lead.preferred_style or "",
                lead.estimated_budget if lead.estimated_budget is not None else "",
                lead.budget_tier or "",
                lead.intent_score,
                lead.temperature,
                lead.pipeline_status or "new",
                lead.status or "",
                ", ".join(lead.labels or []),
                lead.notes or "",
                (lead.ai_summary or "").replace("\n", " "),
                lead.session_id,
            ]
        )
    payload = ("\ufeff" + buffer.getvalue()).encode("utf-8")
    return Response(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="delos-leads.csv"'},
    )


@router.get("", response_model=list[LeadOut])
def list_leads(
    temperature: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    sort: str = Query(default="newest"),
    db: Session = Depends(get_db),
    _admin: str = Depends(require_admin),
):
    leads = _filter_leads(
        db, temperature=temperature, status=status, city=city, q=q, sort=sort
    )
    return [LeadOut.model_validate(lead) for lead in leads]


@router.get("/{lead_id}", response_model=LeadOut)
def get_lead(
    lead_id: int,
    db: Session = Depends(get_db),
    _admin: str = Depends(require_admin),
):
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    return LeadOut.model_validate(lead)


@router.patch("/{lead_id}", response_model=LeadOut)
def update_lead(
    lead_id: int,
    payload: LeadUpdateRequest,
    db: Session = Depends(get_db),
    _admin: str = Depends(require_admin),
):
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="Lead not found")
    new_status = payload.pipeline_status or payload.status
    if new_status is not None:
        lead.pipeline_status = new_status
    if "notes" in payload.model_fields_set:
        lead.notes = (payload.notes or "").strip() or None
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return LeadOut.model_validate(lead)
