"""Password hashing helpers. Sessions themselves are handled by Starlette's
signed-cookie SessionMiddleware (see main.py) - we just stash the user id in
request.session."""

from passlib.context import CryptContext

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(raw_password: str) -> str:
    return pwd_context.hash(raw_password)


def verify_password(raw_password: str, password_hash: str) -> bool:
    return pwd_context.verify(raw_password, password_hash)
