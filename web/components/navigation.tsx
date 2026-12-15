"use client";

import { Link } from "@/components/link";
import { usePathname } from "next/navigation";
import { CalendarDays, PhoneCall, ListChecks, Mic } from "lucide-react";

const links = [
  { href: "/", name: "Today", icon: CalendarDays },
  { href: "/calls", name: "Calls", icon: PhoneCall },
  { href: "/callbacks", name: "Callbacks", icon: ListChecks },
  { href: "/test-call", name: "Test call", icon: Mic },
];

export function Navigation() {
  const path = usePathname();
  return <nav aria-label="Main navigation">{links.map(({ href, name, icon: Icon }) =>
    <Link key={href} href={href} aria-current={(href === "/" ? path === href : path.startsWith(href)) ? "page" : undefined}>
      <Icon aria-hidden="true" /><span>{name}</span>
    </Link>)}
  </nav>;
}
