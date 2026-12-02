from uuid import uuid4

from pwdlib import PasswordHash
from psycopg.errors import UniqueViolation
from psycopg_pool import ConnectionPool

from app.repositories.user_repository import create_user, get_user_by_email
from app.core.exceptions import AuthenticationError, BusinessRuleError
from app.services.token_service import create_access_token

password_hash = PasswordHash.recommended()


def register_user(db_pool: ConnectionPool, email: str, password: str) -> dict:
    normalized_email = email.strip().lower()

    hashed_password = password_hash.hash(password)

    try:
        user = create_user(
            pool=db_pool,
            user_id=uuid4(),
            email=normalized_email,
            password_hash=hashed_password
        )
    except UniqueViolation:
        raise BusinessRuleError("Ya existe una cuenta con ese correo.")

    return user


def authenticate_user(db_pool: ConnectionPool, email: str, password: str) -> dict:
    normalized_email = email.strip().lower()

    user = get_user_by_email(db_pool, normalized_email)

    if user is None:
        raise AuthenticationError("Correo o contraseña incorrectos.")

    password_is_valid = password_hash.verify(
        password,
        user["password_hash"]
    )

    if not password_is_valid:
        raise AuthenticationError("Correo o contraseña incorrectos.")

    access_token = create_access_token(user["id"])

    return {
        "access_token": access_token,
        "token_type": "bearer"
    }