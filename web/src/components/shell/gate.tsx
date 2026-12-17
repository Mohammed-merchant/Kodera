"use client";

// Loads the signed-in user for a dashboard and keeps people in the right one: a client's staff
// never see /admin, a super admin who is not viewing a client is sent from /app to /admin.
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { ErrorState, Skeleton } from "@/components/ui/data";
import { goToSignIn, ApiError } from "@/lib/api/client";
import { useMe, type Me } from "@/lib/auth";
import { setDisplayTimeZone } from "@/lib/format";

export function Gate({ area, children }: { area: "admin" | "app"; children: (me: Me) => React.ReactNode }) {
  const router = useRouter();
  const me = useMe();
  const home = me.data?.home;

  useEffect(() => {
    if (home && home !== `/${area}`) router.replace(home);
  }, [home, area, router]);
  useEffect(() => {
    if (me.error instanceof ApiError && me.error.status === 401) goToSignIn();
  }, [me.error]);

  if (me.data && me.data.home === `/${area}`) {
    setDisplayTimeZone(me.data.tenant?.timezone);
    return <>{children(me.data)}</>;
  }
  if (me.error && !(me.error instanceof ApiError && me.error.status === 401))
    return (
      <div className="grid min-h-screen place-items-center">
        <ErrorState error={me.error} onRetry={() => me.refetch()} />
      </div>
    );
  return <ShellSkeleton />;
}

function ShellSkeleton() {
  return (
    <div className="flex min-h-screen" role="status" aria-label="Loading your dashboard">
      <div className="hidden w-60 shrink-0 border-r border-border bg-surface p-4 lg:grid lg:content-start lg:gap-3">
        <Skeleton className="h-7 w-28" />
        {Array.from({ length: 7 }, (_, i) => (
          <Skeleton key={i} className="h-5 w-40" />
        ))}
      </div>
      <div className="flex-1">
        <div className="h-14 border-b border-border" />
        <div className="grid gap-4 p-8">
          <Skeleton className="h-9 w-64" />
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-24" />
            ))}
          </div>
          <Skeleton className="h-72" />
        </div>
      </div>
    </div>
  );
}
