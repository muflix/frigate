"""Tests for the permissions system and RoleConfig.

These tests cover:
- Backward compatibility of the legacy ``roles: {name: [cameras]}`` config shape
- The new ``RoleConfig`` (cameras + permissions) shape
- Default permissions for built-in roles (admin / viewer)
- The :func:`require_permission` FastAPI dependency
- ``User.get_allowed_cameras`` for both old and new shapes

Run with::

    pytest frigate/test/test_permissions.py -v
"""

import asyncio
import unittest
from unittest.mock import MagicMock

from fastapi import HTTPException

from frigate.api.auth import require_permission
from frigate.api.permissions import (
    ALL_PERMISSIONS,
    DEFAULT_VIEWER_PERMISSIONS,
    Permission,
    is_valid_permission,
    normalize_permissions,
)
from frigate.config.auth import AuthConfig, RoleConfig
from frigate.models import User


class TestRoleConfigShapes(unittest.TestCase):
    """The config layer must accept both the historical ``role: [cameras]``
    shape and the new ``role: {cameras, permissions}`` dict shape, because
    existing user configs in the wild use the former."""

    def test_legacy_list_shape_is_coerced(self):
        cfg = AuthConfig(roles={"limited": ["cam1", "cam2"]})
        self.assertIsInstance(cfg.roles["limited"], RoleConfig)
        self.assertEqual(cfg.roles["limited"].cameras, ["cam1", "cam2"])
        # Legacy shape carries no permission info -> empty set.
        self.assertEqual(cfg.roles["limited"].permissions, [])

    def test_new_dict_shape(self):
        cfg = AuthConfig(
            roles={
                "ops": {
                    "cameras": ["cam1"],
                    "permissions": ["view_review", "enable_audio"],
                }
            }
        )
        self.assertEqual(cfg.roles["ops"].cameras, ["cam1"])
        # normalize_permissions sorts deterministically.
        self.assertEqual(
            cfg.roles["ops"].permissions, ["enable_audio", "view_review"]
        )

    def test_custom_role_with_empty_cameras_is_rejected(self):
        with self.assertRaises(Exception) as ctx:
            AuthConfig(
                roles={
                    "broken": {"cameras": [], "permissions": ["view_review"]}
                }
            )
        self.assertIn("no cameras", str(ctx.exception).lower())

    def test_invalid_role_name_rejected(self):
        with self.assertRaises(Exception):
            AuthConfig(roles={"has spaces!": {"cameras": ["c"]}})


class TestDefaultRoles(unittest.TestCase):
    """admin and viewer are normalized by the config model regardless of
    what (if anything) the user wrote in YAML."""

    def test_admin_always_present_with_all_perms(self):
        cfg = AuthConfig(roles={})
        self.assertIn("admin", cfg.roles)
        self.assertEqual(
            set(cfg.roles["admin"].permissions), set(ALL_PERMISSIONS)
        )
        # admin's cameras list stays empty == "all cameras"
        self.assertEqual(cfg.roles["admin"].cameras, [])

    def test_viewer_default_perms(self):
        cfg = AuthConfig(roles={})
        self.assertEqual(
            cfg.roles["viewer"].permissions, DEFAULT_VIEWER_PERMISSIONS
        )

    def test_viewer_can_be_customized(self):
        """Operators sometimes want to tighten or loosen viewer's default
        perms. The config layer should respect that override."""
        cfg = AuthConfig(
            roles={
                "viewer": {"cameras": [], "permissions": ["view_review"]}
            }
        )
        self.assertEqual(cfg.roles["viewer"].permissions, ["view_review"])


class TestPermissionsHelpers(unittest.TestCase):
    def test_unknown_permission_silently_dropped(self):
        """A typo or a permission removed in a later release should not
        fail config validation - just drop the bad entries. Otherwise
        upgrading Frigate could break the whole config reload."""
        cfg = AuthConfig(
            roles={
                "x": {
                    "cameras": ["c1"],
                    "permissions": ["view_review", "bogus_perm", "enable_audio"],
                }
            }
        )
        self.assertNotIn("bogus_perm", cfg.roles["x"].permissions)
        self.assertEqual(
            set(cfg.roles["x"].permissions), {"view_review", "enable_audio"}
        )

    def test_normalize_permissions_dedupes_and_sorts(self):
        result = normalize_permissions(
            ["view_review", "view_review", "bogus", "enable_audio"]
        )
        self.assertEqual(result, ["enable_audio", "view_review"])

    def test_normalize_handles_enum_members(self):
        result = normalize_permissions(
            [Permission.VIEW_REVIEW, "enable_audio"]
        )
        self.assertEqual(result, ["enable_audio", "view_review"])

    def test_is_valid_permission(self):
        self.assertTrue(is_valid_permission("view_review"))
        self.assertFalse(is_valid_permission("bogus"))
        self.assertFalse(is_valid_permission(""))

    def test_permissions_for_role_helper(self):
        cfg = AuthConfig(
            roles={
                "ops": {"cameras": ["c1"], "permissions": ["view_review"]}
            }
        )
        self.assertEqual(
            set(cfg.permissions_for_role("admin")), set(ALL_PERMISSIONS)
        )
        self.assertEqual(cfg.permissions_for_role("ops"), ["view_review"])
        # Unknown role -> no permissions -> any require_permission denies it.
        self.assertEqual(cfg.permissions_for_role("ghost"), [])


class TestAllowedCameras(unittest.TestCase):
    """User.get_allowed_cameras must keep working with both the new
    RoleConfig shape AND the legacy ``dict[str, list[str]]`` shape, because
    other callers in the codebase may pass either."""

    def test_new_shape(self):
        cfg = AuthConfig(roles={"limited": ["c1", "c2"]})
        res = User.get_allowed_cameras("limited", cfg.roles, {"c1", "c2", "c3"})
        self.assertEqual(set(res), {"c1", "c2"})

    def test_admin_gets_all_cameras(self):
        cfg = AuthConfig(roles={"limited": ["c1"]})
        res = User.get_allowed_cameras("admin", cfg.roles, {"c1", "c2", "c3"})
        self.assertEqual(set(res), {"c1", "c2", "c3"})

    def test_legacy_dict_shape(self):
        legacy = {"limited": ["c1"]}
        res = User.get_allowed_cameras("limited", legacy, {"c1", "c2"})
        self.assertEqual(set(res), {"c1"})

    def test_unknown_role_returns_empty(self):
        cfg = AuthConfig(roles={"x": ["c1"]})
        res = User.get_allowed_cameras("ghost", cfg.roles, {"c1"})
        self.assertEqual(res, [])


class TestRequirePermissionDependency(unittest.TestCase):
    """End-to-end tests for the FastAPI dependency."""

    def _make_request(self, role_header, auth_config):
        req = MagicMock()
        req.headers = {"remote-role": role_header} if role_header else {}
        req.app.frigate_config.proxy.separator = "|"
        req.app.frigate_config.auth = auth_config
        return req

    def _run(self, coro):
        return asyncio.run(coro)

    def setUp(self):
        self.cfg = AuthConfig(
            roles={
                "operator": {
                    "cameras": ["cam1"],
                    "permissions": ["view_review", "export_recordings"],
                },
                "audio_user": {
                    "cameras": ["cam1"],
                    "permissions": ["enable_audio"],
                },
            }
        )

    def test_admin_always_passes(self):
        dep = require_permission(Permission.MANAGE_USERS)
        result = self._run(dep(self._make_request("admin", self.cfg)))
        self.assertEqual(result, "admin")

    def test_matching_permission_passes(self):
        dep = require_permission(Permission.VIEW_REVIEW)
        result = self._run(dep(self._make_request("operator", self.cfg)))
        self.assertEqual(result, "operator")

    def test_missing_permission_rejected(self):
        dep = require_permission(Permission.MANAGE_USERS)
        with self.assertRaises(HTTPException) as ctx:
            self._run(dep(self._make_request("operator", self.cfg)))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_missing_header_rejected(self):
        dep = require_permission(Permission.VIEW_REVIEW)
        with self.assertRaises(HTTPException) as ctx:
            self._run(dep(self._make_request("", self.cfg)))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_unknown_role_rejected(self):
        dep = require_permission(Permission.VIEW_REVIEW)
        with self.assertRaises(HTTPException) as ctx:
            self._run(dep(self._make_request("hacker", self.cfg)))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_any_of_semantics(self):
        # operator has view_review but not manage_users - should still pass
        # because the dep is OR over the required perms.
        dep = require_permission(
            Permission.MANAGE_USERS, Permission.VIEW_REVIEW
        )
        result = self._run(dep(self._make_request("operator", self.cfg)))
        self.assertEqual(result, "operator")

    def test_viewer_default_perms_work_through_dep(self):
        # viewer's default perms include view_review
        dep = require_permission(Permission.VIEW_REVIEW)
        result = self._run(dep(self._make_request("viewer", self.cfg)))
        self.assertEqual(result, "viewer")

    def test_viewer_blocked_from_admin_perms(self):
        dep = require_permission(Permission.MANAGE_USERS)
        with self.assertRaises(HTTPException) as ctx:
            self._run(dep(self._make_request("viewer", self.cfg)))
        self.assertEqual(ctx.exception.status_code, 403)

    def test_multi_role_header_union(self):
        # operator has no enable_audio, audio_user has it.
        # The union should grant access.
        dep = require_permission(Permission.ENABLE_AUDIO)
        result = self._run(
            dep(self._make_request("operator|audio_user", self.cfg))
        )
        # Either role could be returned; the important thing is it doesn't raise.
        self.assertIn(result, {"operator", "audio_user"})


if __name__ == "__main__":
    unittest.main()
