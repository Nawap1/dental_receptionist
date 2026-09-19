import { PageHeader } from "@/components/page";
import { TestCall } from "@/components/test-call";

export const metadata = { title: "Test call" };

export default function TestCallPage() {
  return <><PageHeader title="Test call" description="Meet the receptionist from your browser. Headphones recommended." /><TestCall /></>;
}
