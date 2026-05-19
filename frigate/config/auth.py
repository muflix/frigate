from typing import Any, Dict, List, Optional, Union

from pydantic import Field, field_validator, model_validator

from frigate.api.permissions import (
    DEFAULT_ADMIN_PERMISSIONS,
    DEFAULT_VIEWER_PERMISSIONS,
    normalize_permissions,
)

from .base import FrigateBaseModel

__all__ = ["AuthConfig", "RoleConfig"]


class RoleConfig(FrigateBaseModel):
    """Per-role configuration.

    A role bundles together two orthogonal authorization axes:

    - ``cameras``: which cameras this role can access. An empty list means
      "all cameras" - this matches the pre-permissions behaviour where a
      role was just a list of camera names.
    - ``permissions``: what actions this role can perform. See
      :mod:`frigate.api.permissions` for the full list.

    Built-in roles (``admin`` and ``viewer``) are normalized by
    :class:`AuthConfig.ensure_default_roles` after parsing, so config
    values for them are ignored.
    """

    cameras: List[str] = Field(
        default_factory=list,
        title="Allowed cameras",
        description="List of cameras this role can access. Empty list grants access to all cameras.",
    )
    permissions: List[str] = Field(
        default_factory=list,
        title="Allowed permissions",
        description="List of granular permissions. See frigate.api.permissions for valid values.",
    )

    @field_validator("permissions")
    @classmethod
    def _normalize_permissions(cls, v: List[str]) -> List[str]:
        # Silently drop unknown perms and dedupe so config edits don't fail
        # the whole reload just because of a typo or removed permission.
        return normalize_permissions(v)


# Accepted shapes in YAML for a role value:
#   - list[str]                   (legacy: just camera names)
#   - {cameras: [...], permissions: [...]}  (new dict form)
RoleValue = Union[List[str], RoleConfig, Dict[str, Any]]


class AuthConfig(FrigateBaseModel):
    enabled: bool = Field(
        default=True,
        title="Enable authentication",
        description="Enable native authentication for the Frigate UI.",
    )
    reset_admin_password: bool = Field(
        default=False,
        title="Reset admin password",
        description="If true, reset the admin user's password on startup and print the new password in logs.",
    )
    cookie_name: str = Field(
        default="frigate_token",
        title="JWT cookie name",
        description="Name of the cookie used to store the JWT token for native authentication.",
        pattern=r"^[a-z_]+$",
    )
    cookie_secure: bool = Field(
        default=False,
        title="Secure cookie flag",
        description="Set the secure flag on the auth cookie; should be true when using TLS.",
    )
    session_length: int = Field(
        default=86400,
        title="Session length",
        description="Session duration in seconds for JWT-based sessions.",
        ge=60,
    )
    refresh_time: int = Field(
        default=1800,
        title="Session refresh window",
        description="When a session is within this many seconds of expiring, refresh it back to full length.",
        ge=30,
    )
    failed_login_rate_limit: Optional[str] = Field(
        default=None,
        title="Failed login limits",
        description="Rate limiting rules for failed login attempts to reduce brute-force attacks.",
    )
    trusted_proxies: list[str] = Field(
        default=[],
        title="Trusted proxies",
        description="List of trusted proxy IPs used when determining client IP for rate limiting.",
    )
    # As of Feb 2023, OWASP recommends 600000 iterations for PBKDF2-SHA256
    hash_iterations: int = Field(
        default=600000,
        title="Hash iterations",
        description="Number of PBKDF2-SHA256 iterations to use when hashing user passwords.",
    )
    roles: Dict[str, RoleConfig] = Field(
        default_factory=dict,
        title="Role mappings",
        description=(
            "Map roles to a RoleConfig (cameras + permissions). Legacy "
            "shape `role: [camera1, camera2]` is still accepted and means "
            '"these cameras, no extra permissions".'
        ),
    )
    admin_first_time_login: Optional[bool] = Field(
        default=False,
        title="First-time admin flag",
        description=(
            "When true the UI may show a help link on the login page informing users how to sign in after an admin password reset. "
        ),
    )

    @field_validator("roles", mode="before")
    @classmethod
    def _coerce_legacy_role_shape(
        cls, v: Optional[Dict[str, RoleValue]]
    ) -> Dict[str, Any]:
        """Accept the legacy `role: [cameras]` shape in addition to the new
        dict form. We do this in ``mode="before"`` so the inner pydantic
        validation for RoleConfig sees a consistent dict.
        """
        if not v:
            return {}

        coerced: Dict[str, Any] = {}
        for role, value in v.items():
            if isinstance(value, list):
                # legacy: just a list of cameras, no extra permissions
                coerced[role] = {"cameras": value, "permissions": []}
            elif isinstance(value, RoleConfig):
                coerced[role] = value
            elif isinstance(value, dict):
                # already in new shape - pass through
                coerced[role] = value
            else:
                raise ValueError(
                    f"Role '{role}' has invalid shape {type(value).__name__}. "
                    "Expected a list of cameras or a dict with cameras/permissions."
                )
        return coerced

    @field_validator("roles")
    @classmethod
    def validate_roles(cls, v: Dict[str, RoleConfig]) -> Dict[str, RoleConfig]:
        # Ensure role names are valid (alphanumeric with underscores)
        for role in v.keys():
            if not role.replace("_", "").isalnum():
                raise ValueError(
                    f"Invalid role name '{role}'. Must be alphanumeric with underscores."
                )

        # Ensure 'admin' and 'viewer' are not used as custom role names.
        # We still allow them in the dict here because ``ensure_default_roles``
        # overrides them deterministically below - this check is purely to
        # surface obvious mistakes to the user.
        reserved_roles = {"admin", "viewer"}
        custom_conflicts = (v.keys() & reserved_roles) - reserved_roles
        if custom_conflicts:
            raise ValueError(
                f"Reserved roles {reserved_roles} cannot be used as custom roles."
            )

        # Ensure no *custom* role has an empty camera list. admin/viewer are
        # handled specially below.
        for role, cfg in v.items():
            if role in reserved_roles:
                continue
            if not cfg.cameras:
                raise ValueError(
                    f"Role '{role}' has no cameras assigned. Custom roles must have at least one camera."
                )

        return v

    @model_validator(mode="after")
    def ensure_default_roles(self):
        # admin always exists, all cameras, all permissions
        self.roles["admin"] = RoleConfig(
            cameras=[],
            permissions=list(DEFAULT_ADMIN_PERMISSIONS),
        )
        # viewer always exists, all cameras, curated default permission set
        # If the user explicitly set viewer permissions in config, respect
        # them - this lets ops tighten or loosen the viewer default without
        # touching code.
        viewer_existing = self.roles.get("viewer")
        if viewer_existing and viewer_existing.permissions:
            viewer_perms = viewer_existing.permissions
        else:
            viewer_perms = list(DEFAULT_VIEWER_PERMISSIONS)
        self.roles["viewer"] = RoleConfig(
            cameras=[],
            permissions=viewer_perms,
        )
        return self

    # ------------------------------------------------------------------
    # Convenience helpers used by the auth layer.
    # ------------------------------------------------------------------

    def permissions_for_role(self, role: str) -> List[str]:
        """Return the effective permissions for a role name.

        Unknown roles return an empty list, which means "no permissions" -
        a request with that role will be denied by any
        ``require_permission(...)`` check.
        """
        cfg = self.roles.get(role)
        if cfg is None:
            return []
        return list(cfg.permissions)

    def cameras_for_role(self, role: str) -> List[str]:
        """Return the camera list for a role. Empty list == all cameras."""
        cfg = self.roles.get(role)
        if cfg is None:
            return []
        return list(cfg.cameras)

