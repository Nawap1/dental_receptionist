"use client";

import type { ComponentProps } from "react";
import NextLink, { useLinkStatus } from "next/link";
import type { VariantProps } from "class-variance-authority";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

function Pending() {
  return useLinkStatus().pending ? <span data-pending hidden /> : null;
}

/** A Next link that marks itself while its page loads. globals.css then swaps the page for the skeleton in the layout.
 *  Not loading.tsx or Suspense: in Next 15.5.25 those boundaries block query-only navigation and the automatic refresh. */
export function Link({ children, ...props }: ComponentProps<typeof NextLink>) {
  return <NextLink {...props}>{children}<Pending /></NextLink>;
}

export function ButtonLink({ variant, size, className, ...props }: ComponentProps<typeof NextLink> & VariantProps<typeof buttonVariants>) {
  return <Link className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}
