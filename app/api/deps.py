import secrets

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import User
from app.db.session import get_db
from app.services.orders import ServiceError

bearer = HTTPBearer(auto_error=False)


def get_actor(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise ServiceError(401, "unauthorized", "Send a Bearer token.")
    users = db.scalars(select(User)).all()
    for user in users:
        if secrets.compare_digest(user.token, credentials.credentials):
            return user
    raise ServiceError(401, "unauthorized", "Unknown token.")
