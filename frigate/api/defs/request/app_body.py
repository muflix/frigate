from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class AppConfigSetBody(BaseModel):
    requires_restart: int = 1
    update_topic: str | None = None
    config_data: Optional[Dict[str, Any]] = None


class AppPutPasswordBody(BaseModel):
    password: str
    old_password: Optional[str] = None


class AppPostUsersBody(BaseModel):
    username: str
    password: str
    role: Optional[str] = "viewer"


class AppPostLoginBody(BaseModel):
    user: str
    password: str


class AppPutRoleBody(BaseModel):
    role: str


class AppPutRolePermissionsBody(BaseModel):
    """Body for `PUT /auth/roles/{role}/permissions`.

    Unknown permission strings are silently dropped server-side by the
    RoleConfig validator, so the client can safely send the union of every
    checkbox without filtering.
    """

    permissions: List[str] = Field(
        default_factory=list,
        description="Replacement set of permissions for the role.",
    )
