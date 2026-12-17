"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useMe } from "@/lib/auth";

/** "/" sends each person to their own dashboard (the proxy already sent strangers to /login). */
export default function Home() {
  const router = useRouter();
  const me = useMe();
  useEffect(() => {
    if (me.data) router.replace(me.data.home);
    else if (me.error) router.replace("/login");
  }, [me.data, me.error, router]);
  return <div className="min-h-screen" role="status" aria-label="Opening your dashboard" />;
}
