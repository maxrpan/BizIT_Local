"""Authenticated endpoints for allowlisted pilot templates."""
from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import models as m, schemas as s
from app.db import get_db
from app.services import acquisition_template as acquisition, invoice_template as invoice
from app.services.auth import digest, get_user

router = APIRouter()
PAGE = Path(__file__).parent / 'templates' / 'sandbox.html'
MAX_DOCUMENTS = 100


def access(db,sid,user,*,owner_only=False,write=False):
    sandbox = db.get(m.Sandbox,sid)
    if not sandbox:
        raise HTTPException(404,'Песочница не найдена')
    if write:
        db.execute(update(m.Sandbox).where(m.Sandbox.id == sid).values(project_version=m.Sandbox.project_version))
    project = db.get(m.Project,sandbox.project_id)
    owner = project.owner_id == user.id
    if not owner:
        grant = db.get(m.SandboxGrant,(sid,user.id))
        if owner_only or not grant or grant.expires_at <= m.now():
            raise HTTPException(404,'Песочница не найдена')
    return sandbox, project, owner


def config_version(db,sid,version=None):
    query = select(m.SandboxVersion).where(m.SandboxVersion.sandbox_id == sid)
    if version is not None:
        query = query.where(m.SandboxVersion.version == version)
    row = db.scalar(query.order_by(m.SandboxVersion.version.desc()).limit(1))
    if not row:
        raise HTTPException(404,'Версия шаблона не найдена')
    return row


def allowed_recipients(db,project):
    return db.execute(select(m.User.id,m.User.name).join(m.Deal,m.Deal.provider_id == m.User.id).where(
        m.Deal.project_id == project.id,m.Deal.chat_id.is_not(None),
    ).order_by(m.User.name)).all()


def document_out(document):
    return {'id':document.id,'version':document.version,
            'extraction':document.extraction,'reviewed':document.reviewed}


def documents(db,sid,version,reviewed_only=False):
    query = select(m.SandboxDocument).where(m.SandboxDocument.sandbox_id == sid,m.SandboxDocument.version == version)
    if reviewed_only:
        query = query.where(m.SandboxDocument.reviewed.is_not(None))
    return db.scalars(query.order_by(m.SandboxDocument.created_at.desc(),m.SandboxDocument.id)).all()


@router.post('/api/projects/{pid}/sandbox',status_code=201)
def create_sandbox(pid:str,body:s.SandboxCreate,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    project = db.get(m.Project,pid)
    if not project or project.owner_id != user.id or user.role != 'customer':
        raise HTTPException(404,'Задача не найдена')
    db.execute(update(m.Chat).where(m.Chat.id == project.chat_id).values(title=m.Chat.title))
    db.refresh(project)
    if project.version != body.project_version or project.status != 'confirmed':
        raise HTTPException(409,'Подтвердите текущую версию паспорта')
    sandbox = db.scalar(select(m.Sandbox).where(
        m.Sandbox.project_id == pid,m.Sandbox.project_version == body.project_version,
    ))
    if not sandbox:
        if not db.get(m.ProjectVersion,(pid,project.version)):
            db.add(m.ProjectVersion(project_id=pid,version=project.version,passport=project.passport))
            db.flush()
        sandbox = m.Sandbox(project_id=pid,project_version=project.version)
        db.add(sandbox)
        db.flush()
        db.add(m.SandboxVersion(sandbox_id=sandbox.id,version=1,config=body.config.model_dump()))
        db.commit()
    elif 'config' in body.model_fields_set:
        db.execute(update(m.Sandbox).where(m.Sandbox.id == sandbox.id).values(project_version=m.Sandbox.project_version))
        versions = db.scalars(select(m.SandboxVersion).where(m.SandboxVersion.sandbox_id == sandbox.id)
                              .order_by(m.SandboxVersion.version.desc())).all()
        selected = next((row for row in versions if row.config.get('template','text_invoice_v1') == body.config.template), None)
        if selected is None:
            selected = m.SandboxVersion(sandbox_id=sandbox.id,version=versions[0].version+1,config=body.config.model_dump())
            db.add(selected)
            db.commit()
        return {'id':sandbox.id,'url':f'/sandbox/{sandbox.id}?version={selected.version}'}
    return {'id':sandbox.id,'url':'/sandbox/'+sandbox.id}


@router.get('/sandbox/{sid}')
def sandbox_page(sid:str,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    access(db,sid,user)
    return FileResponse(PAGE,headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})


@router.get('/api/sandboxes/{sid}')
def read_sandbox(sid:str,version:int|None=None,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    sandbox,project,owner = access(db,sid,user)
    row = config_version(db,sid,version)
    versions = db.scalars(select(m.SandboxVersion.version).where(m.SandboxVersion.sandbox_id == sid)
                          .order_by(m.SandboxVersion.version.desc())).all()
    notes = db.scalars(select(m.SandboxFeedback).where(m.SandboxFeedback.sandbox_id == sid)
                       .order_by(m.SandboxFeedback.created_at.desc()).limit(30)).all()
    view = {
        'owner':owner,'version':row.version,'versions':versions,'project_version':sandbox.project_version,
        'config':row.config,
        'feedback':[{'author':'Заказчик' if note.author_id == project.owner_id else 'Специалист','text':note.text}
                    for note in notes],
    }
    if is_acquisition(row):
        view['acquisition'] = acquisition.report()
    else:
        view.update({
            'field_labels':invoice.LABELS,'sample':invoice.SAMPLE,
            'documents':[document_out(doc) if owner else {'id':doc.id,'reviewed':doc.reviewed}
                         for doc in documents(db,sid,row.version,reviewed_only=not owner)],
        })
    if owner:
        view['recipients'] = [{'id':uid,'name':name} for uid,name in allowed_recipients(db,project)]
        view['grants'] = [{
            'provider_id':grant.provider_id,'expires_at':grant.expires_at.isoformat()+'Z',
        } for grant in db.scalars(select(m.SandboxGrant).where(
            m.SandboxGrant.sandbox_id == sid,m.SandboxGrant.expires_at > m.now(),
        ))]
    return view


@router.post('/api/sandboxes/{sid}/versions',status_code=201)
def revise_sandbox(sid:str,body:s.SandboxRevision,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    access(db,sid,user,owner_only=True,write=True)
    current = config_version(db,sid)
    if body.base_version != current.version:
        raise HTTPException(409,'Откройте актуальную версию шаблона')
    config = body.config.model_dump()
    if config == current.config:
        return {'version':current.version}
    row = m.SandboxVersion(sandbox_id=sid,version=current.version+1,config=config)
    db.add(row)
    db.commit()
    return {'version':row.version}


@router.post('/api/sandboxes/{sid}/extract',status_code=201)
def extract_invoice(sid:str,body:s.InvoiceExtract,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    access(db,sid,user,owner_only=True,write=True)
    row = config_version(db,sid,body.version)
    if is_acquisition(row):
        raise HTTPException(422,'Этот шаблон использует встроенную синтетическую выборку')
    key = str(body.request_id)
    input_hash = digest(body.text)
    document = db.get(m.SandboxDocument,key)
    if document:
        if document.sandbox_id != sid or document.version != body.version or document.input_hash != input_hash:
            raise HTTPException(409,'Идентификатор извлечения уже использован')
        return document_out(document)
    if any(ord(char)<32 and char not in '\n\r\t' for char in body.text) or '\ufffd' in body.text:
        raise HTTPException(422,'Загрузите читаемый текст в UTF-8')
    count = db.scalar(select(func.count()).select_from(m.SandboxDocument).where(m.SandboxDocument.sandbox_id == sid))
    if count >= MAX_DOCUMENTS:
        raise HTTPException(409,'В одной песочнице можно обработать до 100 накладных')
    document = m.SandboxDocument(id=key,sandbox_id=sid,version=row.version,input_hash=input_hash,
                                 extraction=invoice.extract(body.text,row.config['fields']))
    db.add(document)
    db.commit()
    return document_out(document)


@router.post('/api/sandboxes/{sid}/documents/{doc_id}/review')
def review_document(sid:str,doc_id:str,body:s.InvoiceReview,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    access(db,sid,user,owner_only=True,write=True)
    doc = db.get(m.SandboxDocument,doc_id)
    if not doc or doc.sandbox_id != sid:
        raise HTTPException(404,'Накладная не найдена')
    fields = config_version(db,sid,doc.version).config['fields']
    if set(fields) != set(body.values):
        raise HTTPException(422,'Проверьте все выбранные поля')
    try:
        cleaned = {field:invoice.normalize(field,body.values[field]) for field in fields}
    except ValueError as error:
        raise HTTPException(422,str(error)) from error
    if not any(value is not None for value in cleaned.values()):
        raise HTTPException(422,'Укажите хотя бы одно проверенное значение')
    if doc.reviewed is not None and doc.reviewed != cleaned:
        raise HTTPException(409,'Строка уже подтверждена. Для новой проверки извлеките накладную снова')
    doc.reviewed = cleaned
    db.commit()
    return document_out(doc)


@router.post('/api/sandboxes/{sid}/grants')
def grant_access(sid:str,body:s.SandboxGrant,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    _,project,_ = access(db,sid,user,owner_only=True,write=True)
    if body.provider_id not in {uid for uid,_ in allowed_recipients(db,project)}:
        raise HTTPException(404,'Специалист должен быть участником проектного чата')
    expires_at = m.now()+timedelta(hours=body.hours)
    db.merge(m.SandboxGrant(sandbox_id=sid,provider_id=body.provider_id,expires_at=expires_at))
    db.commit()
    return {'url':'/sandbox/'+sid,'expires_at':expires_at.isoformat()+'Z'}


@router.delete('/api/sandboxes/{sid}/grants/{provider_id}')
def revoke_access(sid:str,provider_id:str,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    access(db,sid,user,owner_only=True,write=True)
    grant = db.get(m.SandboxGrant,(sid,provider_id))
    if grant:
        db.delete(grant)
        db.commit()
    return {'ok':True}


@router.post('/api/sandboxes/{sid}/feedback',status_code=201)
def add_feedback(sid:str,body:s.SandboxFeedback,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    access(db,sid,user,write=True)
    db.add(m.SandboxFeedback(sandbox_id=sid,author_id=user.id,text=body.text))
    db.commit()
    return {'ok':True}


@router.get('/api/sandboxes/{sid}/checks')
def run_checks(sid:str,version:int|None=None,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    access(db,sid,user)
    return template_checks(config_version(db,sid,version))


def is_acquisition(row):
    return row.config.get('template') == 'acquisition_v1'


def template_checks(row):
    if is_acquisition(row):
        return acquisition.run_fixture()
    return invoice.run_fixture(row.config['fields'])


def download(payload,filename,media_type):
    return Response(payload,media_type=media_type,headers={'Content-Disposition':f'attachment; filename="{filename}"'})


def reviewed_csv(db,sid,row):
    return invoice.to_csv(row.config['fields'],row.config.get('labels',{}),
                          [doc.reviewed for doc in documents(db,sid,row.version,reviewed_only=True)])


@router.get('/api/sandboxes/{sid}/csv')
def export_csv(sid:str,version:int|None=None,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    access(db,sid,user)
    row = config_version(db,sid,version)
    if is_acquisition(row):
        return download(acquisition.to_csv(),'synthetic-acquisition.csv','text/csv')
    return download(reviewed_csv(db,sid,row),'reviewed-invoices.csv','text/csv')


@router.get('/api/sandboxes/{sid}/handoff')
def handoff(sid:str,version:int|None=None,user:m.User=Depends(get_user),db:Session=Depends(get_db)):
    sandbox,_,_ = access(db,sid,user)
    row = config_version(db,sid,version)
    passport = db.get(m.ProjectVersion,(sandbox.project_id,sandbox.project_version)).passport
    archive = BytesIO()
    with ZipFile(archive,'w',ZIP_DEFLATED) as package:
        for name, data in (
            ('passport.json',{'version':sandbox.project_version,'passport':passport}),
            ('requirements.json',{'requirements':passport.get('requirements',[]),'metrics':passport.get('metrics',[])}),
            ('config.json',{'version':row.version,'config':row.config}),
            ('test-results.json',template_checks(row)),
        ):
            package.writestr(name,json.dumps(data,ensure_ascii=False,indent=2))
        if is_acquisition(row):
            package.write(Path(acquisition.__file__),'acquisition_template.py')
            package.writestr('synthetic-acquisition.csv',acquisition.to_csv())
            package.writestr('summary.json',json.dumps(acquisition.report(),ensure_ascii=False,indent=2))
            package.writestr('README.md',(
                '# Пакет передачи AI Pilot\n\n'
                'Данные синтетические и покрывают 14 дней. Они не подтверждают KPI реального бизнеса.\n'
                'Для повторной проверки запустите python acquisition_template.py.\n'
                'CSV содержит агрегаты по каналам. summary.json содержит также сводные показатели.\n'
            ))
            return_package = 'acquisition-pilot-handoff.zip'
        else:
            write_invoice_package(package, db, sid, row)
            return_package = 'invoice-pilot-handoff.zip'
    return download(archive.getvalue(),return_package,'application/zip')


def write_invoice_package(package, db, sid, row):
    package.write(Path(invoice.__file__),'invoice_template.py')
    package.writestr('reviewed-invoices.csv',reviewed_csv(db,sid,row))
    package.writestr('README.md',(
        '# Пакет передачи AI Pilot\n\n'
        'Для повторной проверки шаблона запустите python invoice_template.py. '
        'Отчёт test-results.json сформирован на встроенной синтетической выборке для полей выбранной версии.\n\n'
        'Поддерживаются только размеченные текстовые накладные. Исходный текст не входит в пакет. '
        'CSV содержит вручную подтверждённые строки. Показатели выборки не являются производственными KPI. '
        'OCR, внешние запросы и интеграция с 1С в этом шаблоне отсутствуют.\n'
    ))
