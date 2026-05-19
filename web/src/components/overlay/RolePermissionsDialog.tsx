import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  MobilePage,
  MobilePageContent,
  MobilePageDescription,
  MobilePageHeader,
  MobilePageTitle,
} from "../mobile/MobilePage";
import ActivityIndicator from "@/components/indicators/activity-indicator";
import { useTranslation } from "react-i18next";
import { useCallback, useEffect, useMemo, useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import { isMobile } from "react-device-detect";
import { cn } from "@/lib/utils";
import useSWR from "swr";

/**
 * Static catalog of permissions, organised into UI groups.
 *
 * The translation keys are *namespaced* under `roles.permissions.*` so they
 * can be customised per-language. Keep this list in sync with
 * `frigate/api/permissions.py::Permission` - missing entries here mean the
 * permission won't be editable from the UI.
 *
 * Why a static list and not just whatever the backend returns?
 *   - We need translation strings and a sensible ordering / grouping,
 *     which the backend doesn't know about.
 *   - The backend list is still the source of truth for *validity*; this
 *     list is just the editable view. If the server adds a new permission,
 *     a frontend release that doesn't know about it will simply not offer
 *     it as a checkbox - safer than rendering an untranslated raw string.
 */
type PermissionDef = {
  id: string;
  // Translation key under `roles.permissions.{id}.{title|desc}`.
  // We use a flat naming convention.
};

const PERMISSION_GROUPS: { id: string; permissions: PermissionDef[] }[] = [
  {
    id: "review",
    permissions: [
      { id: "view_review" },
      { id: "manage_review" },
      { id: "view_explore" },
      { id: "export_recordings" },
    ],
  },
  {
    id: "live",
    permissions: [
      { id: "enable_audio" },
      { id: "enable_2way_talk" },
      { id: "manage_ptz" },
    ],
  },
  {
    id: "cameras",
    permissions: [{ id: "manage_cameras" }],
  },
  {
    id: "ai",
    permissions: [
      { id: "manage_faces" },
      { id: "manage_classification" },
      { id: "manage_triggers" },
      { id: "use_chat" },
    ],
  },
  {
    id: "system",
    permissions: [
      { id: "view_logs" },
      { id: "view_system" },
      { id: "edit_config" },
    ],
  },
  {
    id: "admin",
    permissions: [
      { id: "manage_users" },
      { id: "manage_roles" },
      { id: "change_password" },
    ],
  },
];

type RolePermissionsDialogProps = {
  show: boolean;
  /**
   * Role being edited. The dialog supports "viewer" and any custom role -
   * "admin" cannot have its permissions edited (backend rejects this too,
   * but the dialog should never even be opened for it).
   */
  role: string | null;
  onClose: () => void;
  /**
   * Called after a successful save so the parent can mutate its config
   * SWR cache and toast.
   */
  onSaved: (role: string, permissions: string[]) => void;
};

export default function RolePermissionsDialog({
  show,
  role,
  onClose,
  onSaved,
}: RolePermissionsDialogProps) {
  const { t } = useTranslation(["views/settings", "common"]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);
  // Fetch the current permission state when the dialog opens. We use a
  // separate fetch (not the global config) because the backend may
  // normalize / sort the permission list, and we want to display what's
  // actually stored.
  const { data, isLoading, mutate } = useSWR<{
    role: string;
    permissions: string[];
  }>(
    show && role && role !== "admin" ? `auth/roles/${role}/permissions` : null,
    {
      revalidateOnFocus: false,
    },
  );

  useEffect(() => {
    if (data?.permissions) {
      setSelected(new Set(data.permissions));
    }
  }, [data]);

  const toggle = useCallback((perm: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(perm)) {
        next.delete(perm);
      } else {
        next.add(perm);
      }
      return next;
    });
  }, []);

  const handleSave = useCallback(async () => {
    if (!role || role === "admin") return;
    setSaving(true);
    const perms = Array.from(selected);
    try {
      const res = await axios.put(`auth/roles/${role}/permissions`, {
        permissions: perms,
      });
      if (res.status >= 200 && res.status < 300) {
        toast.success(
          t("roles.toast.success.updatePermissions", {
            role,
            defaultValue: "Updated permissions for {{role}}.",
          }),
          { position: "top-center" },
        );
        // Backend returns the normalised set - prefer that over our local one.
        const saved = Array.isArray(res.data?.permissions)
          ? (res.data.permissions as string[])
          : perms;
        onSaved(role, saved);
        // Bust the SWR cache so a re-open shows fresh data.
        mutate();
        onClose();
      }
    } catch (err) {
      const message =
        (err as { response?: { data?: { message?: string } } }).response?.data
          ?.message ?? String(err);
      toast.error(
        t("roles.toast.error.updatePermissionsFailed", {
          errorMessage: message,
          defaultValue: "Failed to update permissions: {{errorMessage}}",
        }),
        { position: "top-center" },
      );
    } finally {
      setSaving(false);
    }
  }, [role, selected, t, onSaved, mutate, onClose]);

  const content = useMemo(() => {
    if (!role) return null;
    if (isLoading) {
      return (
        <div className="flex items-center justify-center p-8">
          <ActivityIndicator />
        </div>
      );
    }

    return (
      <div className="flex flex-col gap-6 py-2">
        {PERMISSION_GROUPS.map((group) => (
          <div key={group.id} className="flex flex-col gap-2">
            <div className="text-sm font-semibold text-primary">
              {t(`roles.permissions.groups.${group.id}`, {
                defaultValue: group.id,
              })}
            </div>
            <div className="flex flex-col gap-2 pl-1">
              {group.permissions.map((perm) => {
                const checked = selected.has(perm.id);
                return (
                  <label
                    key={perm.id}
                    className={cn(
                      "flex cursor-pointer items-start gap-3 rounded-md p-2 transition-colors",
                      "hover:bg-secondary/50",
                    )}
                  >
                    <Checkbox
                      checked={checked}
                      onCheckedChange={() => toggle(perm.id)}
                      className="mt-0.5"
                      aria-label={perm.id}
                    />
                    <div className="flex flex-col gap-0.5">
                      <div className="text-sm">
                        {t(`roles.permissions.${perm.id}.title`, {
                          defaultValue: perm.id,
                        })}
                      </div>
                      <div className="text-xs text-secondary-foreground">
                        {t(`roles.permissions.${perm.id}.desc`, {
                          defaultValue: "",
                        })}
                      </div>
                    </div>
                  </label>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    );
  }, [role, isLoading, selected, toggle, t]);

  const footer = (
    <>
      <Button
        type="button"
        variant="outline"
        onClick={onClose}
        disabled={saving}
      >
        {t("button.cancel", { ns: "common" })}
      </Button>
      <Button
        type="button"
        variant="select"
        onClick={handleSave}
        disabled={saving || isLoading || !role || role === "admin"}
        aria-label={t("button.save", { ns: "common" })}
      >
        {saving && <ActivityIndicator className="mr-2 size-4" />}
        {t("button.save", { ns: "common" })}
      </Button>
    </>
  );

  const title = t("roles.permissionsDialog.title", {
    role: role ?? "",
    defaultValue: 'Edit permissions for "{{role}}"',
  });
  const description = t("roles.permissionsDialog.description", {
    defaultValue:
      "Select which actions this role is allowed to perform. The admin role always has every permission.",
  });

  if (isMobile) {
    return (
      <MobilePage open={show && !!role} onOpenChange={(o) => !o && onClose()}>
        <MobilePageContent className="flex flex-col">
          <MobilePageHeader onClose={onClose}>
            <MobilePageTitle>{title}</MobilePageTitle>
            <MobilePageDescription>{description}</MobilePageDescription>
          </MobilePageHeader>
          <div className="flex-1 overflow-y-auto px-1">{content}</div>
          <div className="mt-2 flex justify-end gap-2 border-t pt-3">
            {footer}
          </div>
        </MobilePageContent>
      </MobilePage>
    );
  }

  return (
    <Dialog open={show && !!role} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[80vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {content}
        <DialogFooter className="gap-2">{footer}</DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
