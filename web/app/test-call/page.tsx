import { PageHeader } from "@/components/page";
import { SimulatedCalls } from "@/components/simulated-calls";
import { TestCall } from "@/components/test-call";
import { api, clinicMode, type Scenario } from "@/lib/clinic";

export const metadata = { title: "Test call" };

export default async function TestCallPage() {
  const status = await clinicMode();
  if (status?.mode === "demo") return <>
    <PageHeader title="Test call" description="Place a scripted phone call to the receptionist and open the trace it leaves." />
    <SimulatedCalls scenarios={await api<Scenario[]>("demo/scenarios")} available={status.simulator} />
  </>;
  return <><PageHeader title="Test call" description="Talk to the receptionist from your browser. Headphones recommended." /><TestCall /></>;
}
