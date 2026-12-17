"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, hardNavigate, unwrap, type Schemas } from "@/lib/api/client";

export type Me = Schemas["MeOut"];

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/auth/me")),
    staleTime: 60_000,
  });
}

export function can(me: Me | undefined, permission: string): boolean {
  return !!me?.permissions.includes(permission);
}

export function useSignOut() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/auth/logout")),
    onSettled: () => {
      qc.clear();
      hardNavigate("/login");
    },
  });
}

/** Leave "view as client" and go back to the admin dashboard. */
export function useStopImpersonation() {
  return useMutation({
    mutationFn: () => unwrap(api.POST("/admin/impersonation/stop")),
    onSuccess: () => hardNavigate("/admin/tenants"),
  });
}

/** Start viewing a client's dashboard as that client (super admin, support). */
export function useImpersonate() {
  return useMutation({
    mutationFn: (tenantId: number) =>
      unwrap(api.POST("/admin/tenants/{tenant_id}/impersonate", { params: { path: { tenant_id: tenantId } } })),
    onSuccess: () => hardNavigate("/app"),
  });
}

export const ROLE_LABEL: Record<string, string> = {
  super_admin: "Super admin",
  support: "Support",
  tenant_owner: "Owner",
  tenant_manager: "Manager",
  tenant_viewer: "Viewer",
};
