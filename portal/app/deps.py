"""FastAPI dependencies for auth: current user lookup and role guards."""

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .database import get_db
from .models import User


class NotAuthenticated(Exception):
    """Raised when a page requires login. Handled in main.py by redirecting
    to /login (as a real redirect for normal navigation, or via HX-Redirect
    for htmx requests)."""


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get("user_id")
    if user_id is None:
        return None
    return db.get(User, user_id)


def require_user(user: User | None = Depends(get_current_user)) -> User:
    if user is None:
        raise NotAuthenticated()
    return user


def require_employee(user: User = Depends(require_user)) -> User:
    if not user.is_employee():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="employees only")
    return user
