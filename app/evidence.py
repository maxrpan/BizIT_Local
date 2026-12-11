"""Private evidence submission and explicit expert review."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, UUID4, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config, models as m
from app.db import get_db
from app.schemas import Description, EVIDENCE_BASE64_LIMIT, Label, StructuredEntry
from app.services import matching, private_files
from app.services.auth import get_user

router = APIRouter()
BODY_LIMIT = EVIDENCE_BASE64_LIMIT + 16 * 1024
LEVELS = {'portfolio':2,'demo':3,'case':4}


class EvidenceInput(StructuredEntry):
    request_id: UUID4
    title: Label
    skill: Label
    kind: Literal['portfolio','demo','case']
    description: Description
    media_type: Literal['text/plain','application/pdf']
    file_base64: str = Field(min_length=1,max_length=EVIDENCE_BASE64_LIMIT)
    synthetic_ack: Literal[True]


class ReviewInput(StructuredEntry):
    outcome: Literal['verified','rejected']
    note: Description


def can_review(user):
    return user.email.casefold() in config.EVIDENCE_REVIEWER_EMAILS


def owner_or_reviewer(db, evidence_id, user):
    item = db.get(m.ProviderEvidence,evidence_id)
    if not item or (item.provider_id != user.id and not can_review(user)):
        raise HTTPException(404,'Доказательство не найдено')
    return item


def summarize(item,review):
    return {
        'id':item.id,'title':item.title,'skill':item.skill,'kind':item.kind,'description':item.description,
        'media_type':item.media_type,'status':review.outcome if review else 'pending',
        'level':LEVELS[item.kind] if review and review.outcome == 'verified' else None,
        'note':review.note if review else None,
    }


def evidence_rows():
    return select(m.ProviderEvidence,m.EvidenceReview).outerjoin(m.EvidenceReview).order_by(
        m.ProviderEvidence.created_at.desc(),m.ProviderEvidence.id,
    )


@router.get('/api/me/evidence')
def my_evidence(user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    if user.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    rows = db.execute(evidence_rows().where(m.ProviderEvidence.provider_id == user.id))
    return [summarize(item,review) for item,review in rows]


@router.post('/api/me/evidence',status_code=201)
async def upload_evidence(request:Request,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    if user.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    data = await private_files.bounded_json_body(request,BODY_LIMIT)
    try:
        body = EvidenceInput.model_validate_json(data)
    except ValidationError as error:
        raise HTTPException(422,'Заполните карточку и приложите корректный TXT или PDF') from error
    contents = private_files.decode_file(body.file_base64,body.media_type)
    db.execute(update(m.User).where(m.User.id == user.id).values(name=m.User.name))
    db.refresh(user)
    if user.role != 'provider':
        raise HTTPException(403,'Выберите роль исполнителя')
    key = str(body.request_id)
    item = db.get(m.ProviderEvidence,key)
    values = body.model_dump(include={'title','skill','kind','description','media_type'})
    if item:
        if item.provider_id != user.id or any(getattr(item,name) != value for name,value in values.items()) or item.file_data != contents:
            raise HTTPException(409,'Идентификатор материала уже использован')
        return summarize(item,db.get(m.EvidenceReview,key))
    count = db.scalar(select(func.count()).select_from(m.ProviderEvidence).where(m.ProviderEvidence.provider_id == user.id))
    if count >= 10:
        raise HTTPException(409,'На аккаунт можно загрузить до 10 материалов')
    item = m.ProviderEvidence(id=key,provider_id=user.id,file_data=contents,**values)
    db.add(item)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if db.get(m.ProviderEvidence,key):
            raise HTTPException(409,'Идентификатор материала уже использован') from error
        raise
    return summarize(item,None)


@router.get('/api/evidence/{evidence_id}/file')
def evidence_file(evidence_id:str,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    item = owner_or_reviewer(db,evidence_id,user)
    return private_files.download_file(item.file_data,item.media_type,'evidence')


@router.get('/api/review/evidence')
def review_queue(offset:int=Query(default=0,ge=0),user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    if not can_review(user):
        raise HTTPException(403,'Доступно только назначенному эксперту')
    rows = db.execute(evidence_rows().where(
        m.ProviderEvidence.provider_id != user.id,m.EvidenceReview.evidence_id.is_(None),
    ).offset(offset).limit(21)).all()
    return {'items':[summarize(item,None) for item,_ in rows[:20]],'has_more':len(rows)>20}


@router.post('/api/review/evidence/{evidence_id}')
def review_evidence(evidence_id:str,body:ReviewInput,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    if not can_review(user):
        raise HTTPException(403,'Доступно только назначенному эксперту')
    item = owner_or_reviewer(db,evidence_id,user)
    if item.provider_id == user.id:
        raise HTTPException(403,'Нельзя проверять собственные материалы')
    db.execute(update(m.ProviderEvidence).where(m.ProviderEvidence.id == evidence_id).values(title=m.ProviderEvidence.title))
    review = db.get(m.EvidenceReview,evidence_id)
    if review:
        if (review.reviewer_id,review.outcome,review.note) != (user.id,body.outcome,body.note):
            raise HTTPException(409,'Материал уже проверен')
        return summarize(item,review)
    review = m.EvidenceReview(evidence_id=evidence_id,reviewer_id=user.id,**body.model_dump())
    db.add(review)
    db.commit()
    return summarize(item,review)


def scoring_inputs(db,profiles):
    if not profiles:
        return
    by_id = {profile['id']:profile for profile in profiles}
    records = db.execute(select(m.ProviderEvidence.provider_id,m.ProviderEvidence.skill,m.ProviderEvidence.kind).join(
        m.EvidenceReview,m.EvidenceReview.evidence_id == m.ProviderEvidence.id,
    ).where(m.ProviderEvidence.provider_id.in_(by_id),m.EvidenceReview.outcome == 'verified'))
    for provider_id,skill,kind in records:
        levels = by_id[provider_id].setdefault('verified_skill_evidence',{})
        key = matching.tag(skill)
        levels[key] = max(levels.get(key,0),LEVELS[kind])
    outcomes = db.execute(select(m.Deal.provider_id,m.Pilot.status,func.count()).join(
        m.Pilot,m.Pilot.deal_id == m.Deal.id,
    ).where(m.Deal.provider_id.in_(by_id),m.Pilot.status.in_(('accepted','rejected')))
      .group_by(m.Deal.provider_id,m.Pilot.status))
    for provider_id,status,count in outcomes:
        by_id[provider_id].setdefault('reviewed_pilot_outcomes',{})[status] = count
