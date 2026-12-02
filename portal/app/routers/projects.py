import asyncio

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_employee, require_user
from ..labdata import extract_lab_sections
from ..merge import MERGED_FIELDS, build_merged_project
from ..models import Project, ProjectCustomer, ProjectFieldSource, ProjectLink, Subunit, User
from ..seed import next_sllid
from ..subunit_client import push_subunit_project

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

# The "custom notes" subunit is backed by the portal's own writable
# adaptor rather than a real PMS. It's linked exclusively through the
# dedicated edit form below (local_id is always the project's own SLLID),
# so it's excluded from the generic "pick a subunit to link" lists.
CUSTOM_SUBUNIT_KEY = "custom"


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


def _field_sources_map(db: Session, project: Project) -> dict[str, str]:
    """field_name -> subunit_key for every field pinned on this project."""
    rows = db.query(ProjectFieldSource).filter_by(project_id=project.id).all()
    return {row.field_name: row.subunit.key for row in rows}


async def _build_merged(db: Session, project: Project):
    return await build_merged_project(project, db, field_sources=_field_sources_map(db, project))


@router.get("/projects", response_class=HTMLResponse)
async def project_list(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    projects = _visible_projects(db, user)
    merged = await asyncio.gather(*(_build_merged(db, p) for p in projects))
    rows = list(zip(projects, merged))
    return templates.TemplateResponse(
        request, "projects_list.html", {"user": user, "rows": rows}
    )


@router.get("/projects/new", response_class=HTMLResponse)
def project_new_form(request: Request, user: User = Depends(require_employee), db: Session = Depends(get_db)):
    subunits = (
        db.query(Subunit)
        .filter(Subunit.key != CUSTOM_SUBUNIT_KEY)
        .order_by(Subunit.display_name)
        .all()
    )
    return templates.TemplateResponse(
        request, "project_new.html", {"user": user, "error": None, "subunits": subunits}
    )


@router.post("/projects/new", response_class=HTMLResponse)
async def project_new_submit(
    request: Request,
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    form = await request.form()
    subunits = (
        db.query(Subunit)
        .filter(Subunit.key != CUSTOM_SUBUNIT_KEY)
        .order_by(Subunit.display_name)
        .all()
    )

    sllid = next_sllid(db)
    project = Project(sllid=sllid, created_by_id=user.id)
    db.add(project)
    db.flush()

    priority = 0
    for subunit in subunits:
        local_id = str(form.get(f"local_id_{subunit.key}", "")).strip()
        if not local_id:
            continue
        db.add(
            ProjectLink(
                project_id=project.id,
                subunit_id=subunit.id,
                local_id=local_id,
                priority=priority,
                added_by_id=user.id,
            )
        )
        priority += 1

    db.commit()
    return RedirectResponse(url=f"/projects/{sllid}", status_code=303)


@router.get("/projects/{sllid}", response_class=HTMLResponse)
async def project_detail(
    sllid: str, request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)
):
    project = _get_visible_project_or_404(db, user, sllid)
    merged = await _build_merged(db, project)
    custom_snapshot = next(
        (s for s in merged.snapshots if s.subunit_key == CUSTOM_SUBUNIT_KEY), None
    )

    unlinked_subunits = []
    if user.is_employee():
        linked_subunit_ids = {link.subunit_id for link in project.links}
        query = db.query(Subunit).filter(Subunit.key != CUSTOM_SUBUNIT_KEY)
        if linked_subunit_ids:
            query = query.filter(~Subunit.id.in_(linked_subunit_ids))
        unlinked_subunits = query.order_by(Subunit.display_name).all()

    lab_sections = extract_lab_sections(merged.snapshots)

    return templates.TemplateResponse(
        request,
        "project_detail.html",
        {
            "user": user,
            "project": project,
            "merged": merged,
            "unlinked_subunits": unlinked_subunits,
            "custom_snapshot": custom_snapshot,
            "lab_sections": lab_sections,
        },
    )


@router.post("/projects/{sllid}/links", response_class=HTMLResponse)
async def add_links(
    sllid: str,
    request: Request,
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    """Link one or more not-yet-linked subunits to this project in one go.
    Any employee may pick any subunit here, not just their own - removing a
    subunit's link later is still restricted to that subunit's own employees
    (see delete_link)."""
    project = db.query(Project).filter_by(sllid=sllid).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    form = await request.form()
    linked_subunit_ids = {link.subunit_id for link in project.links}
    query = db.query(Subunit).filter(Subunit.key != CUSTOM_SUBUNIT_KEY)
    if linked_subunit_ids:
        query = query.filter(~Subunit.id.in_(linked_subunit_ids))
    unlinked_subunits = query.order_by(Subunit.display_name).all()

    max_priority = max((link.priority for link in project.links), default=-1)
    added_any = False
    for subunit in unlinked_subunits:
        local_id = str(form.get(f"local_id_{subunit.key}", "")).strip()
        if not local_id:
            continue
        max_priority += 1
        db.add(
            ProjectLink(
                project_id=project.id,
                subunit_id=subunit.id,
                local_id=local_id,
                priority=max_priority,
                added_by_id=user.id,
            )
        )
        added_any = True

    if added_any:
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
    # The custom-notes link isn't "owned" by any one subunit's employees -
    # anyone can unlink it, same as anyone can edit its text.
    if link.subunit.key != CUSTOM_SUBUNIT_KEY and link.subunit_id != user.subunit_id:
        raise HTTPException(status_code=403, detail="only the owning subunit can remove its own link")

    # Any field pinned to this subunit has nothing left to point at.
    db.query(ProjectFieldSource).filter_by(
        project_id=link.project_id, subunit_id=link.subunit_id
    ).delete()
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
    # Rearranging priority is meant to recompute every field from scratch.
    db.query(ProjectFieldSource).filter_by(project_id=project.id).delete()
    db.commit()
    return RedirectResponse(url=f"/projects/{sllid}", status_code=303)


@router.post("/projects/{sllid}/fields/{field_name}/source")
def set_field_source(
    sllid: str,
    field_name: str,
    subunit_key: str = Form(""),
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    if field_name not in MERGED_FIELDS:
        raise HTTPException(status_code=404, detail="unknown field")
    project = db.query(Project).filter_by(sllid=sllid).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    existing = (
        db.query(ProjectFieldSource)
        .filter_by(project_id=project.id, field_name=field_name)
        .first()
    )
    subunit_key = subunit_key.strip()

    if not subunit_key or subunit_key == "__auto__":
        if existing is not None:
            db.delete(existing)
            db.commit()
        return RedirectResponse(url=f"/projects/{sllid}", status_code=303)

    linked_subunit_ids = {link.subunit_id for link in project.links}
    subunit = db.query(Subunit).filter_by(key=subunit_key).first()
    if subunit is None or subunit.id not in linked_subunit_ids:
        raise HTTPException(status_code=400, detail="subunit is not linked to this project")

    if existing is not None:
        existing.subunit_id = subunit.id
    else:
        db.add(ProjectFieldSource(project_id=project.id, field_name=field_name, subunit_id=subunit.id))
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


@router.post("/projects/{sllid}/custom/edit", response_class=HTMLResponse)
async def edit_custom_text(
    sllid: str,
    title: str = Form(""),
    description: str = Form(""),
    pi: str = Form(""),
    assignees: str = Form(""),
    status: str = Form(""),
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    """Save employee-authored text to the "custom notes" adaptor, linking
    it to this project first if it isn't already (local_id is always the
    project's own SLLID - there's nothing else to pick). Open to any
    employee, same as adding any other subunit's link."""
    project = db.query(Project).filter_by(sllid=sllid).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    custom_subunit = db.query(Subunit).filter_by(key=CUSTOM_SUBUNIT_KEY).first()
    if custom_subunit is None:
        raise HTTPException(status_code=500, detail="custom notes subunit is not configured")

    link = (
        db.query(ProjectLink)
        .filter_by(project_id=project.id, subunit_id=custom_subunit.id)
        .first()
    )
    if link is None:
        max_priority = max((l.priority for l in project.links), default=-1)
        link = ProjectLink(
            project_id=project.id,
            subunit_id=custom_subunit.id,
            local_id=project.sllid,
            priority=max_priority + 1,
            added_by_id=user.id,
        )
        db.add(link)
        db.flush()

    fields = {
        "title": title.strip() or None,
        "description": description.strip() or None,
        "pi": pi.strip() or None,
        "assignees": [a.strip() for a in assignees.split(",") if a.strip()],
        "status": status.strip() or None,
    }
    result = await push_subunit_project(custom_subunit, project.sllid, fields)
    if result is None:
        db.rollback()
        raise HTTPException(status_code=502, detail="custom notes adaptor is unavailable, try again")

    db.commit()
    return RedirectResponse(url=f"/projects/{sllid}", status_code=303)


@router.post("/projects/{sllid}/delete")
def delete_project(
    sllid: str,
    user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    project = db.query(Project).filter_by(sllid=sllid).first()
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    db.delete(project)
    db.commit()
    return RedirectResponse(url="/projects", status_code=303)
