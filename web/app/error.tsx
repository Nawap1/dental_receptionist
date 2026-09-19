"use client";

import { Button } from "@/components/ui/button";
import { Alert, AlertTitle, AlertDescription } from "@/components/ui/alert";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return <div className="flex max-w-lg flex-col gap-5 py-12"><Alert variant="destructive"><AlertTitle>We couldn’t load this view</AlertTitle><AlertDescription>The clinic connection may be unavailable. Your saved records are unchanged.</AlertDescription></Alert><Button className="self-start" onClick={reset}>Try again</Button></div>;
}
