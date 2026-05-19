import { useContext, useMemo } from "react";
import { AuthContext } from "@/context/auth-context";

/**
 * Permission strings recognised by the backend. Keep this list in sync with
 * `frigate/api/permissions.py::Permission`. Mismatches are tolerated at
 * runtime - the backend silently drops unknown perms - but TypeScript can't
 * help if a string is misspelled here, so it's worth keeping fresh.
 */
export type FrigatePermission =
  | "view_review"
  | "manage_review"
  | "view_explore"
  | "export_recordings"
  | "enable_audio"
  | "enable_2way_talk"
  | "manage_cameras"
  | "manage_ptz"
  | "view_logs"
  | "view_system"
  | "edit_config"
  | "manage_users"
  | "manage_roles"
  | "change_password"
  | "manage_faces"
  | "manage_classification"
  | "manage_triggers"
  | "use_chat";

/**
 * Returns a stable function for checking whether the current user has a
 * given permission. The function reference only changes when the user's
 * permission set changes, so it's safe to put in dependency arrays.
 *
 * Semantics:
 * - In anonymous mode (auth disabled in config) the function ALWAYS returns
 *   true - the backend isn't gating anything, so the UI shouldn't either.
 * - For an authenticated user, returns true iff `permission` is in the
 *   permission set fetched from `/profile`.
 *
 * Example:
 *
 *   const can = useHasPermissions();
 *   if (can("view_review")) {
 *     // render History button
 *   }
 *
 * Or, when only one permission needs to be checked, use `useHasPermission`
 * for a slightly more ergonomic API:
 *
 *   const canView = useHasPermission("view_review");
 */
export function useHasPermissions() {
  const { auth } = useContext(AuthContext);

  return useMemo(() => {
    const permSet = new Set(auth.permissions);
    const isAnonymous = !auth.isAuthenticated;

    return (permission: FrigatePermission): boolean => {
      if (isAnonymous) {
        return true;
      }
      return permSet.has(permission);
    };
  }, [auth.permissions, auth.isAuthenticated]);
}

/**
 * Convenience wrapper around {@link useHasPermissions} for checking a single
 * permission. Returns a boolean instead of a function.
 *
 *   const canSeeReview = useHasPermission("view_review");
 */
export function useHasPermission(permission: FrigatePermission): boolean {
  const can = useHasPermissions();
  return can(permission);
}

/**
 * Returns true iff the user has AT LEAST ONE of the given permissions.
 * Useful for components that should be visible if any of several actions
 * are allowed (e.g. a "Settings" menu containing both user management and
 * role management).
 */
export function useHasAnyPermission(
  ...permissions: FrigatePermission[]
): boolean {
  const can = useHasPermissions();
  return permissions.some(can);
}
