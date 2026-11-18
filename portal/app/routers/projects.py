import asyncio

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_employee, require_user
from ..merge import build_merged_project
from ..models import Project, ProjectCustomer, ProjectLink, User
from ..seed import next_sllid

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _visible_projects(db: Session, user: User) -> list[Project]:
    if user.is_employee():
        return db.query(Project).order_by(Project.sllid).all()
    return (
        db.query(Project)
        .join(ProjectCustomer)
        .filter(ProjectCustomer.user_id == user.id)
        .order_by(Project.sllid)
        .all()
    )


def _get_visible_project_or_404(db: Session, user: User, sllid: str) -> Project:
    project = db.query(Project).filter_by(sllid=sllid).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    if user.is_customer():
        grant = (
            db.query(ProjectCustomer)
            .filter_by(project_id=project.id, user_id=user.id)
            .first()
        )
        if grant is None:
            raise HTTPException(status_code=403, detail="you do not have access to this project")
    return project


@router.get("/projects", response_class=HTMLResponse)
async def project_list(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    projects = _visible_projects(db, user)
    merged = await asyncio.gather(*(build_merged_project(p) for p in projects))
    rows = list(zip(projects, merged))
    return templates.TemplateResponse(
        request, "projects_list.html", {"user": user, "rows": rows}
    )


@router.get("/projects/new", response_class=HTMLResponse)
def project_new_form(request: Request, user: User = Depends(require_employee)):
    return templates.TemplateResponse(request, "project_new.html", {"user": user, "error": None})


@router.post("/projects/new", response_class=HTMLResponse)
def project_new_submit(
    request: Request,
    local_id: str = Form(...),
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    local_id = local_id.strip()
    if not local_id:
        return templates.TemplateResponse(
            request, "project_new.html", {"user": user, "error": "Local id is required."}, status_code=400
        )

    sllid = next_sllid(db)
    project = Project(sllid=sllid, created_by_id=user.id)
    db.add(project)
    db.flush()
    db.add(
        ProjectLink(
            project_id=project.id,
            subunit_id=user.subunit_id,
            local_id=local_id,
            priority=0,
            added_by_id=user.id,
        )
    )
    db.commit()
    return RedirectResponse(url=f"/projects/{sllid}", status_code=303)


@router.get("/projects/{sllid}", response_class=HTMLResponse)
async def project_detail(
    sllid: str, request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)
):
    project = _get_visible_project_or_404(db, user, sllid)
    merged = await build_merged_project(project)
    all_subunits = []
    if user.is_employee():
        from ..models import Subunit

        all_subunits = db.query(Subunit).order_by(Subunit.display_name).all()
    return templates.TemplateResponse(
        request,
        "project_detail.html",
        {
            "user": user,
            "project": project,
            "merged": merged,
            "all_subunits": all_subunits,
        },
    )


@router.post("/projects/{sllid}/links", response_class=HTMLResponse)
def add_link(
    sllid: str,
    request: Request,
    local_id: str = Form(...),
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter_by(sllid=sllid).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    if user.subunit_id is None:
        raise HTTPException(status_code=403, detail="your account is not associated with a subunit")

    existing = (
        db.query(ProjectLink)
        .filter_by(project_id=project.id, subunit_id=user.subunit_id)
        .first()
    )
    if existing is not None:
        raise HTTPException(status_code=400, detail="your subunit is already linked to this project")

    max_priority = max((link.priority for link in project.links), default=-1)
    db.add(
        ProjectLink(
            project_id=project.id,
            subunit_id=user.subunit_id,
            local_id=local_id.strip(),
            priority=max_priority + 1,
            added_by_id=user.id,
        )
    )
    db.commit()
    return RedirectResponse(url=f"/projects/{sllid}", status_code=303)


@router.post("/projects/{sllid}/links/{link_id}/delete")
def delete_link(
    sllid: str,
    link_id: int,
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    link = db.get(ProjectLink, link_id)
    if link is None or link.project.sllid != sllid:
        raise HTTPException(status_code=404, detail="link not found")
    if link.subunit_id != user.subunit_id:
        raise HTTPException(status_code=403, detail="only the owning subunit can remove its own link")
    db.delete(link)
    db.commit()
    return RedirectResponse(url=f"/projects/{sllid}", status_code=303)


@router.post("/projects/{sllid}/links/{link_id}/move")
def move_link(
    sllid: str,
    link_id: int,
    direction: str = Form(...),
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter_by(sllid=sllid).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    links = sorted(project.links, key=lambda l: l.priority)
    idx = next((i for i, l in enumerate(links) if l.id == link_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="link not found")

    swap_idx = idx - 1 if direction == "up" else idx + 1 if direction == "down" else None
    if swap_idx is None or not (0 <= swap_idx < len(links)):
        return RedirectResponse(url=f"/projects/{sllid}", status_code=303)

    links[idx].priority, links[swap_idx].priority = links[swap_idx].priority, links[idx].priority
    db.commit()
    return RedirectResponse(url=f"/projects/{sllid}", status_code=303)


@router.post("/projects/{sllid}/customers")
def grant_customer(
    sllid: str,
    customer_username: str = Form(...),
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter_by(sllid=sllid).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    customer = db.query(User).filter_by(username=customer_username.strip(), role="customer").first()
    if customer is None:
        raise HTTPException(status_code=404, detail="no such customer account")

    existing = (
        db.query(ProjectCustomer).filter_by(project_id=project.id, user_id=customer.id).first()
    )
    if existing is None:
        db.add(ProjectCustomer(project_id=project.id, user_id=customer.id))
        db.commit()
    return RedirectResponse(url=f"/projects/{sllid}", status_code=303)
