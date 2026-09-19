"use client";

import { useActionState } from "react";
import { Check } from "lucide-react";
import { completeCallback } from "@/app/actions";
import { Button } from "@/components/ui/button";

export function CompleteCallback({ id }: { id: string }) {
  const [error, action, pending] = useActionState(completeCallback, null);
  return <form action={action} className="flex flex-col items-start gap-2"><input type="hidden" name="id" value={id} /><Button type="submit" variant="outline" disabled={pending}><Check data-icon="inline-start" aria-hidden="true" />{pending ? "Saving…" : "Mark done"}</Button>{error && <p className="text-sm text-destructive" role="alert">{error}</p>}</form>;
}
