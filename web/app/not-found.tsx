import Link from "next/link";
import { EmptyState } from "@/components/page";

export default function NotFound() {
  return <EmptyState title="Record not found">It may no longer be available. <Link href="/">Return to Today</Link>.</EmptyState>;
}
