"""
Idempotent demo data seeding, run once at startup.

Creates the subunit registry (from subunits_config.json), a handful of
demo employee/customer accounts, and one example SLL project already
linked across all real subunits (NGI, NBIS, Clinical Genomics, and the
xlsx-backed demo facility) so the merge/priority logic is visible the
moment you log in. The "custom notes" subunit is deliberately left
unlinked - it's only ever linked via its own edit panel on the project
page.
"""

from sqlalchemy.orm import Session

from . import config
from .models import Project, ProjectCustomer, ProjectLink, Role, Subunit, User
from .security import hash_password

DEMO_PASSWORD = config.DEMO_PASSWORD


def seed(db: Session) -> None:
    _seed_subunits(db)
    db.flush()
    users = _seed_users(db)
    db.flush()
    _seed_demo_project(db, users)
    db.commit()


def _seed_subunits(db: Session) -> None:
    for key, info in config.SUBUNITS_CONFIG.items():
        existing = db.query(Subunit).filter_by(key=key).first()
        if existing:
            # Keep base_url/api_key in sync with config in case it changed.
            existing.display_name = info["display_name"]
            existing.base_url = info["base_url"]
            existing.api_key = info["api_key"]
        else:
            db.add(
                Subunit(
                    key=key,
                    display_name=info["display_name"],
                    base_url=info["base_url"],
                    api_key=info["api_key"],
                )
            )


def _get_or_create_user(db: Session, username: str, display_name: str, role: str, subunit: Subunit | None) -> User:
    user = db.query(User).filter_by(username=username).first()
    if user:
        # Keep the demo password in sync with DEMO_PASSWORD on every
        # startup, so changing it in docker-compose.yml and restarting
        # reliably takes effect even against an existing database volume.
        user.password_hash = hash_password(DEMO_PASSWORD)
        return user
    user = User(
        username=username,
        password_hash=hash_password(DEMO_PASSWORD),
        display_name=display_name,
        role=role,
        subunit_id=subunit.id if subunit else None,
    )
    db.add(user)
    return user


def _seed_users(db: Session) -> dict:
    ngi = db.query(Subunit).filter_by(key="ngi").first()
    nbis = db.query(Subunit).filter_by(key="nbis").first()
    cg = db.query(Subunit).filter_by(key="cg").first()
    xlsx = db.query(Subunit).filter_by(key="xlsx").first()

    users = {
        "alice": _get_or_create_user(db, "alice", "Alice Nilsson (NGI)", Role.EMPLOYEE.value, ngi),
        "bob": _get_or_create_user(db, "bob", "Bob Karlsson (NBIS)", Role.EMPLOYEE.value, nbis),
        "carol": _get_or_create_user(db, "carol", "Carol Lindqvist (Clinical Genomics)", Role.EMPLOYEE.value, cg),
        "dana": _get_or_create_user(db, "dana", "Dana Ahl (Demo Facility)", Role.EMPLOYEE.value, xlsx),
        "dave": _get_or_create_user(db, "dave", "Dave Customer", Role.CUSTOMER.value, None),
        "erin": _get_or_create_user(db, "erin", "Erin Customer", Role.CUSTOMER.value, None),
    }
    return users


def _seed_demo_project(db: Session, users: dict) -> None:
    existing = db.query(Project).filter_by(sllid="SLL-0001").first()
    if existing:
        return

    ngi = db.query(Subunit).filter_by(key="ngi").first()
    nbis = db.query(Subunit).filter_by(key="nbis").first()
    cg = db.query(Subunit).filter_by(key="cg").first()
    xlsx = db.query(Subunit).filter_by(key="xlsx").first()

    project = Project(sllid="SLL-0001", created_by_id=users["alice"].id)
    db.add(project)
    db.flush()

    db.add_all(
        [
            ProjectLink(
                project_id=project.id, subunit_id=ngi.id, local_id="P12345",
                priority=0, added_by_id=users["alice"].id,
            ),
            ProjectLink(
                project_id=project.id, subunit_id=nbis.id, local_id="NBIS-2024-033",
                priority=1, added_by_id=users["bob"].id,
            ),
            ProjectLink(
                project_id=project.id, subunit_id=cg.id, local_id="CG-881",
                priority=2, added_by_id=users["carol"].id,
            ),
            ProjectLink(
                project_id=project.id, subunit_id=xlsx.id, local_id="XLSX-1001",
                priority=3, added_by_id=users["dana"].id,
            ),
        ]
    )
    db.add(ProjectCustomer(project_id=project.id, user_id=users["dave"].id))


def next_sllid(db: Session) -> str:
    count = db.query(Project).count()
    return f"SLL-{count + 1:04d}"
