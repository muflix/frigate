"""Permission registry and helpers.

Defines the granular permissions that can be granted to a role. The built-in
``admin`` role is always granted every permission, while the built-in
``viewer`` role is granted a curated read-only set. Custom roles can be
assigned any subset of the permissions below via the auth config or the
``/auth/roles/{role}/permissions`` endpoint.

Adding a new permission:
    1. Add a value to :class:`Permission`.
    2. Add it to :data:`DEFAULT_VIEWER_PERMISSIONS` if viewers should have it.
    3. Use ``require_permission(Permission.MY_PERM)`` on the relevant
       FastAPI endpoint.
    4. Surface it on the frontend via ``useHasPermission("my_perm")``.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Set


class Permission(str, Enum):
    """All permissions supported by Frigate.

    The string value is what gets stored in the config and transmitted to
    the frontend. Names should stay snake_case and stable - removing or
    renaming one is a breaking change for any role config in the wild.
    """

    # --- Review / events -------------------------------------------------
    VIEW_REVIEW = "view_review"
    """Open the Review / History page and read review segments."""

    MANAGE_REVIEW = "manage_review"
    """Mark review segments as viewed or delete them."""

    # --- Explore ---------------------------------------------------------
    VIEW_EXPLORE = "view_explore"
    """Open the Explore page (tracked-object search)."""

    # --- Export ----------------------------------------------------------
    EXPORT_RECORDINGS = "export_recordings"
    """Create, rename and delete recording exports."""

    # --- Live camera viewing --------------------------------------------
    ENABLE_AUDIO = "enable_audio"
    """Toggle outbound audio playback from a camera stream."""

    ENABLE_2WAY_TALK = "enable_2way_talk"
    """Use the 2-way-talk microphone feature."""

    # --- Camera control --------------------------------------------------
    MANAGE_CAMERAS = "manage_cameras"
    """Toggle per-camera detect / record / snapshot / audio_detect state."""

    MANAGE_PTZ = "manage_ptz"
    """Send PTZ commands and edit PTZ presets / autotracking state."""

    # --- System / admin --------------------------------------------------
    VIEW_LOGS = "view_logs"
    """Read live and historical Frigate / nginx / go2rtc logs."""

    VIEW_SYSTEM = "view_system"
    """Open the System metrics page (CPU/GPU/storage stats)."""

    EDIT_CONFIG = "edit_config"
    """Edit and save the YAML configuration."""

    # --- Users & roles ---------------------------------------------------
    MANAGE_USERS = "manage_users"
    """Create / delete users and reset passwords."""

    MANAGE_ROLES = "manage_roles"
    """Create / edit / delete roles and assign permissions."""

    CHANGE_PASSWORD = "change_password"
    """Change one's own password from the user menu. Independent of
    manage_users so that ordinary viewers can rotate their own password
    without being granted full user management."""

    # --- AI features -----------------------------------------------------
    MANAGE_FACES = "manage_faces"
    """Manage the face recognition library (add / train / delete faces)."""

    MANAGE_CLASSIFICATION = "manage_classification"
    """Manage custom classification models."""

    MANAGE_TRIGGERS = "manage_triggers"
    """Create / edit / delete trigger automations."""

    USE_CHAT = "use_chat"
    """Use the GenAI chat assistant."""


# Stable sorted list of all permission values.
ALL_PERMISSIONS: List[str] = sorted(p.value for p in Permission)

# Built-in role: admin always gets every permission (resolved dynamically so
# new permissions are auto-granted to admin on upgrade).
DEFAULT_ADMIN_PERMISSIONS: List[str] = list(ALL_PERMISSIONS)

# Built-in role: viewer has read access to most things but cannot modify
# system state. Keep this list curated; do *not* include manage_* / edit_*.
# Sorted for stable ordering since RoleConfig.permissions is always sorted
# after normalization.
DEFAULT_VIEWER_PERMISSIONS: List[str] = sorted(
    [
        Permission.VIEW_REVIEW.value,
        Permission.VIEW_EXPLORE.value,
        Permission.EXPORT_RECORDINGS.value,
        Permission.ENABLE_AUDIO.value,
        Permission.ENABLE_2WAY_TALK.value,
        Permission.CHANGE_PASSWORD.value,
    ]
)


def is_valid_permission(perm: str) -> bool:
    """Return True if ``perm`` is a known permission string."""
    return perm in _PERMISSION_VALUES


def normalize_permissions(perms: List[str]) -> List[str]:
    """Deduplicate, drop unknowns, and sort. Order matters for diff stability."""
    out: Set[str] = set()
    for p in perms or []:
        if isinstance(p, Permission):
            out.add(p.value)
        elif isinstance(p, str) and p in _PERMISSION_VALUES:
            out.add(p)
    return sorted(out)


def default_permissions_for_role(role: str) -> List[str]:
    """Return the default permission set for a built-in role name.

    Returns an empty list for unknown / custom roles - callers should fall
    back to whatever the user configured for them.
    """
    if role == "admin":
        return list(DEFAULT_ADMIN_PERMISSIONS)
    if role == "viewer":
        return list(DEFAULT_VIEWER_PERMISSIONS)
    return []


# Module-private set for fast membership tests; do not export.
_PERMISSION_VALUES: Set[str] = {p.value for p in Permission}
