import uuid
from fastapi import APIRouter, Depends

from app.core.deps import CurrentUser, current_user
from app.core.errors import AppError
from app.core.security import create_access_token, hash_password, verify_password
from app.repositories import pg
from app.schemas.models import LoginIn, MeUpdate, RegisterIn

router = APIRouter(tags=["auth"])


@router.post("/auth/register", status_code=201)
def register(body: RegisterIn):
    email = body.email.strip().lower()
    if pg.one("select 1 from users where lower(email)=%s", (email,)):
        raise AppError(400, "email_exists", "An account with this email already exists")

    user_id = str(uuid.uuid4())
    pw_hash = hash_password(body.password)

    # Insert into users table
    pg.run(
        """insert into users (id, email, password_hash, role, full_name, nationality, phone, location)
           values (%s, %s, %s, %s, %s, %s, %s, %s)""",
        (user_id, email, pw_hash, body.role, body.full_name, body.nationality, body.phone, body.location),
    )

    # Ensure profile and candidate_profile exist
    pg.run(
        """insert into profiles (id, role, full_name, email, nationality, phone, location)
           values (%s, %s, %s, %s, %s, %s, %s)
           on conflict (id) do nothing""",
        (user_id, body.role, body.full_name, email, body.nationality, body.phone, body.location),
    )
    if body.role == "candidate":
        pg.run("insert into candidate_profiles (profile_id) values (%s) on conflict (profile_id) do nothing", (user_id,))

    token = create_access_token(user_id, email, body.role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user_id,
            "email": email,
            "role": body.role,
            "full_name": body.full_name,
        },
    }


@router.post("/auth/login")
def login(body: LoginIn):
    email = body.email.strip().lower()
    user = pg.one("select id, email, password_hash, role, full_name from users where lower(email)=%s", (email,))
    if not user or not verify_password(body.password, user["password_hash"]):
        raise AppError(401, "invalid_credentials", "Invalid email or password")

    token = create_access_token(str(user["id"]), user["email"], user["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": str(user["id"]),
            "email": user["email"],
            "role": user["role"],
            "full_name": user.get("full_name", ""),
        },
    }


@router.post("/auth/logout")
def logout():
    return {"ok": True}


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)):
    row = pg.one(
        "select id, role, full_name, email, nationality, phone, location, created_at from profiles where id=%s",
        (user.id,),
    )
    return row


@router.patch("/me")
def update_me(body: MeUpdate, user: CurrentUser = Depends(current_user)):
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():  # keys come from the pydantic model, never from the client
        pg.run(f"update profiles set {k}=%s where id=%s", (v, user.id))
        if k in ("full_name", "nationality", "phone", "location"):
            pg.run(f"update users set {k}=%s where id=%s", (v, user.id))
    return me(user)


@router.get("/notifications")
def notifications(user: CurrentUser = Depends(current_user)):
    return pg.all_(
        "select id, type, payload, read, created_at from notifications where profile_id=%s order by id desc limit 50",
        (user.id,),
    )


@router.post("/notifications/read")
def mark_read(user: CurrentUser = Depends(current_user)):
    pg.run("update notifications set read=true where profile_id=%s", (user.id,))
    return {"ok": True}


@router.delete("/me")
def delete_me(user: CurrentUser = Depends(current_user)):
    """'Delete my account and data'."""
    from app.services.cleanup import delete_account_data

    delete_account_data(user.id)
    pg.run("delete from users where id=%s", (user.id,))
    return {"deleted": True}
