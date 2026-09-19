"use server";

import { randomUUID } from "node:crypto";
import { revalidatePath } from "next/cache";
import { AccessToken } from "livekit-server-sdk";
import { RoomConfiguration, RoomAgentDispatch, TrackSource } from "@livekit/protocol";
import { api } from "@/lib/clinic";

export async function completeCallback(_previous: string | null, data: FormData): Promise<string | null> {
  const id = data.get("id");
  if (typeof id !== "string" || !/^[0-9a-f]{32}$/.test(id)) return "This callback could not be identified.";
  try {
    await api(`callbacks/${id}`, { method: "PATCH", body: JSON.stringify({ status: "done" }) });
  } catch {
    return "The callback wasn’t marked done. Please retry.";
  }
  revalidatePath("/callbacks");
  return null;
}

export async function joinCall(phone: string) {
  if (typeof phone !== "string" || !/^\+[1-9]\d{7,14}$/.test(phone.trim())) return { error: "Enter a phone number with its country code, for example +15555550101." };
  const key = process.env.LIVEKIT_API_KEY;
  const secret = process.env.LIVEKIT_API_SECRET;
  const url = process.env.LIVEKIT_BROWSER_URL || process.env.LIVEKIT_URL;
  if (!key || !secret || !url) return { error: "Browser calling is not configured yet." };
  try {
    const token = new AccessToken(key, secret, { identity: `browser-${randomUUID()}`, ttl: "5m", attributes: { "clinicline.phone": phone.trim() } });
    token.addGrant({ roomJoin: true, room: `clinicline-web-${randomUUID()}`, canSubscribe: true, canPublish: true, canPublishData: false, canPublishSources: [TrackSource.MICROPHONE], canUpdateOwnMetadata: false });
    token.roomConfig = new RoomConfiguration({ emptyTimeout: 60, departureTimeout: 10, maxParticipants: 1, agents: [new RoomAgentDispatch({ agentName: "clinicline" })] });
    return { token: await token.toJwt(), url };
  } catch {
    return { error: "The call could not be prepared. Please retry." };
  }
}
