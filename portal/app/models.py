"""
Data model for the portal.

The portal intentionally stores almost nothing about each project besides
the SLLID and the key:value mapping of subunit -> local id (ProjectLink).
Everything else (title, description, PI, status, assignees) is fetched live
from each subunit's adaptor API at request time - see services/merge.py.
"""

import datetime
import enum

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Role(str, enum.Enum):
    EMPLOYEE = "employee"
    CUSTOMER = "customer"


class Subunit(Base):
    """A SciLifeLab subunit known to the portal, and how to reach its adaptor API."""

    __tablename__ = "subunits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(128))
    base_url: Mapped[str] = mapped_column(String(256))
    api_key: Mapped[str] = mapped_column(String(128))

    links: Mapped[list["ProjectLink"]] = relationship(back_populates="subunit")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    display_name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))  # Role.EMPLOYEE / Role.CUSTOMER

    # Only set for employees: which subunit they belong to (and may write data for).
    subunit_id: Mapped[int | None] = mapped_column(ForeignKey("subunits.id"), nullable=True)
    subunit: Mapped["Subunit | None"] = relationship()

    def is_employee(self) -> bool:
        return self.role == Role.EMPLOYEE.value

    def is_customer(self) -> bool:
        return self.role == Role.CUSTOMER.value


class Project(Base):
    """A SciLifeLab-wide ('umbrella') project, identified by its SLLID."""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sllid: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow
    )
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_by: Mapped["User"] = relationship()

    links: Mapped[list["ProjectLink"]] = relationship(
        back_populates="project",
        order_by="ProjectLink.priority",
        cascade="all, delete-orphan",
    )
    customer_grants: Mapped[list["ProjectCustomer"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )
    field_sources: Mapped[list["ProjectFieldSource"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ProjectLink(Base):
    """One subunit's local identifier for a SLL project, with its merge priority.

    Lower `priority` wins: when building the merged view of a project, the
    portal walks links in ascending priority order and takes the first
    non-null value it finds for each field.
    """

    __tablename__ = "project_links"
    __table_args__ = (UniqueConstraint("project_id", "subunit_id", name="uq_project_subunit"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    subunit_id: Mapped[int] = mapped_column(ForeignKey("subunits.id"))
    local_id: Mapped[str] = mapped_column(String(128))
    priority: Mapped[int] = mapped_column(Integer, default=0)
    added_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    added_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow
    )

    project: Mapped["Project"] = relationship(back_populates="links")
    subunit: Mapped["Subunit"] = relationship(back_populates="links")
    added_by: Mapped["User"] = relationship()


class ProjectCustomer(Base):
    """Grants a customer user visibility into a given SLL project."""

    __tablename__ = "project_customers"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_customer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    project: Mapped["Project"] = relationship(back_populates="customer_grants")
    user: Mapped["User"] = relationship()


class SubunitDataCache(Base):
    """Last known-good `GET /projects/{local_id}` response from a subunit's
    adaptor, used as a fallback when the live fetch fails (see
    subunit_client.fetch_subunit_project) so a single subunit outage shows
    stale data instead of blanking that subunit out entirely.

    Not cleaned up when a ProjectLink is removed (same rough-edge tradeoff
    as the custom-notes adaptor's own unlink behaviour) - re-linking the
    same subunit/local_id will just overwrite it on the next live fetch.
    """

    __tablename__ = "subunit_data_cache"
    __table_args__ = (UniqueConstraint("subunit_id", "local_id", name="uq_subunit_cache"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subunit_id: Mapped[int] = mapped_column(ForeignKey("subunits.id"))
    local_id: Mapped[str] = mapped_column(String(128))
    data: Mapped[dict] = mapped_column(JSON)
    fetched_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=datetime.datetime.utcnow
    )

    subunit: Mapped["Subunit"] = relationship()


class ProjectFieldSource(Base):
    """Pins a single merged field (title, description, pi, assignees, status)
    on a project to one specific linked subunit, overriding the
    priority-order fallback for that field only.

    Cleared automatically whenever the project's subunit priority order is
    rearranged (see routers/projects.py move_link) - reordering is meant to
    recompute every field from scratch - and when the pinned subunit's link
    is removed from the project.
    """

    __tablename__ = "project_field_sources"
    __table_args__ = (UniqueConstraint("project_id", "field_name", name="uq_project_field"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    field_name: Mapped[str] = mapped_column(String(32))
    subunit_id: Mapped[int] = mapped_column(ForeignKey("subunits.id"))

    project: Mapped["Project"] = relationship(back_populates="field_sources")
    subunit: Mapped["Subunit"] = relationship()
