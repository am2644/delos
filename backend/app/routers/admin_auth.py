from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..auth import (
    clear_session_cookie,
    create_session_token,
    require_admin,
    set_session_cookie,
    verify_credentials,
)
from ..config import get_settings
from ..schemas import AdminLoginRequest, AdminSessionOut

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/login", response_model=AdminSessionOut)
def login(payload: AdminLoginRequest, request: Request, response: Response):
    settings = get_settings()
    if not verify_credentials(payload.username.strip(), payload.password.strip(), settings):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_session_token(settings.admin_username, settings)
    set_session_cookie(response, token, request, settings)
    return AdminSessionOut(authenticated=True, username=settings.admin_username)


@router.post("/logout", response_model=AdminSessionOut)
def logout(request: Request, response: Response):
    clear_session_cookie(response, request)
    return AdminSessionOut(authenticated=False, username=None)


@router.get("/me", response_model=AdminSessionOut)
def me(username: str = Depends(require_admin)):
    return AdminSessionOut(authenticated=True, username=username)
