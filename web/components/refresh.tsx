"use client";

import { useEffect, useTransition } from "react";
import { useRouter } from "next/navigation";

export function Refresh() {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  useEffect(() => {
    const id = setInterval(() => {
      if (document.visibilityState === "visible" && !pending) startTransition(() => router.refresh());
    }, 3000);
    return () => clearInterval(id);
  }, [router, pending]);
  return null;
}
