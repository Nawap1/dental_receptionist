"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { Room, RoomEvent, Track, createLocalAudioTrack, type LocalAudioTrack, type Participant } from "livekit-client";
import { Mic, PhoneOff, Volume2, AudioLines } from "lucide-react";
import { joinCall } from "@/app/actions";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { FieldGroup, Field, FieldLabel, FieldDescription } from "@/components/ui/field";
import { Alert, AlertTitle, AlertDescription } from "@/components/ui/alert";
import { EmptyState } from "@/components/page";

type Line = { id: string; speaker: string; text: string };
const states: Record<string, string> = { idle: "Ready when you are", connecting: "Connecting…", initializing: "Getting ready…", listening: "Listening", thinking: "Thinking…", speaking: "Speaking", reconnecting: "Reconnecting…", ended: "Call ended" };

export function TestCall() {
  const [phone, setPhone] = useState("+15555550101");
  const [state, setState] = useState("idle");
  const [error, setError] = useState("");
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const currentRoom = useRef<Room | null>(null);
  const microphone = useRef<LocalAudioTrack | null>(null);
  const audioContainer = useRef<HTMLDivElement>(null);
  const agentTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);
  const active = !["idle", "ended"].includes(state);

  function cleanup(room: Room) {
    if (currentRoom.current !== room) return;
    currentRoom.current = null;
    if (agentTimeout.current) clearTimeout(agentTimeout.current);
    microphone.current?.stop();
    microphone.current = null;
    audioContainer.current?.replaceChildren();
    setAudioBlocked(false);
    setState("ended");
  }

  function endCall() {
    const room = currentRoom.current;
    if (!room) return;
    cleanup(room);
    void room.disconnect();
  }

  useEffect(() => {
    return () => {
      if (agentTimeout.current) clearTimeout(agentTimeout.current);
      microphone.current?.stop();
      const room = currentRoom.current;
      currentRoom.current = null;
      if (room) void room.disconnect();
    };
  }, []);

  async function start(event: FormEvent) {
    event.preventDefault();
    if (currentRoom.current) return;
    const room = new Room();
    currentRoom.current = room;
    setError(""); setLines([]); setState("connecting");
    const updateAgent = (participant: Participant) => {
      if (currentRoom.current !== room) return;
      const agentState = participant.attributes["lk.agent.state"];
      if (agentState) {
        if (agentTimeout.current) clearTimeout(agentTimeout.current);
        setState(agentState in states ? agentState : "initializing");
      }
    };
    room.on(RoomEvent.ParticipantConnected, updateAgent);
    room.on(RoomEvent.ParticipantDisconnected, participant => {
      if (participant.attributes["lk.agent.state"] && currentRoom.current === room) endCall();
    });
    room.on(RoomEvent.ParticipantAttributesChanged, (_, participant) => updateAgent(participant));
    room.on(RoomEvent.Reconnecting, () => { if (currentRoom.current === room) setState("reconnecting"); });
    room.on(RoomEvent.Reconnected, () => { if (currentRoom.current === room) { setState("initializing"); room.remoteParticipants.forEach(updateAgent); } });
    room.on(RoomEvent.Disconnected, () => cleanup(room));
    room.on(RoomEvent.TrackSubscribed, track => {
      if (currentRoom.current === room && track.kind === Track.Kind.Audio) audioContainer.current?.appendChild(track.attach());
    });
    room.on(RoomEvent.TrackUnsubscribed, track => track.detach().forEach(element => element.remove()));
    room.on(RoomEvent.AudioPlaybackStatusChanged, playing => { if (currentRoom.current === room) setAudioBlocked(!playing); });
    room.on(RoomEvent.TranscriptionReceived, (segments, participant) => {
      if (currentRoom.current !== room) return;
      setLines(previous => {
        const updated = [...previous];
        for (const segment of segments) {
          const line = { id: segment.id, speaker: participant?.identity === room.localParticipant.identity ? "You" : "Receptionist", text: segment.text };
          const index = updated.findIndex(item => item.id === line.id);
          if (index < 0) updated.push(line); else updated[index] = line;
        }
        return updated;
      });
    });
    try {
      const access = await joinCall(phone);
      if (currentRoom.current !== room) return;
      if (access.error || !access.token || !access.url) {
        setError(access.error || "The call could not be prepared.");
        endCall();
        return;
      }
      const mic = await createLocalAudioTrack({ echoCancellation: true, noiseSuppression: true, autoGainControl: true });
      if (currentRoom.current !== room) { mic.stop(); return; }
      microphone.current = mic;
      agentTimeout.current = setTimeout(() => {
        if (currentRoom.current === room) { setError("The receptionist did not join. Check that the voice worker is running, then retry."); endCall(); }
      }, 30_000);
      await room.connect(access.url, access.token);
      if (currentRoom.current !== room) { await room.disconnect(); return; }
      await room.localParticipant.publishTrack(mic, { source: Track.Source.Microphone });
      if (currentRoom.current !== room) { mic.stop(); await room.disconnect(); return; }
      setState("initializing");
      room.remoteParticipants.forEach(updateAgent);
      await room.startAudio();
    } catch (caught) {
      if (currentRoom.current !== room) return;
      const name = caught instanceof Error ? caught.name : "";
      setError(name === "NotAllowedError" ? "Microphone access was denied. Allow it in your browser’s site settings, then retry." : name === "NotFoundError" ? "No microphone was found. Connect one and retry." : "The call could not connect. Check the microphone and local voice services, then retry.");
      endCall();
    }
  }

  return <div className="test-call-grid"><section className="call-station" aria-label="Browser calling">
    <div className="call-orb" data-active={active} data-speaking={state === "speaking"}><AudioLines aria-hidden="true" /></div>
    <h2 role="status" aria-live="polite">{states[state]}</h2>
    <p className="muted">Speak naturally. You can interrupt at any time.</p>
    <form onSubmit={start} className="call-form"><FieldGroup><Field><FieldLabel htmlFor="caller-phone">Caller phone number</FieldLabel><Input id="caller-phone" type="tel" autoComplete="tel" value={phone} onChange={event => setPhone(event.target.value)} disabled={active} required pattern="\+[1-9][0-9]{7,14}" aria-describedby="phone-help" /><FieldDescription id="phone-help">Include the country code. The example number belongs to a synthetic demo patient.</FieldDescription></Field></FieldGroup>
      {active ? <Button key="end" type="button" variant="destructive" size="lg" onClick={event => { event.preventDefault(); endCall(); }}><PhoneOff data-icon="inline-start" aria-hidden="true" />End call</Button> : <Button key="start" type="submit" size="lg"><Mic data-icon="inline-start" aria-hidden="true" />Start call</Button>}
    </form>
    {audioBlocked && <Button variant="outline" onClick={() => void currentRoom.current?.startAudio().catch(() => setError("Audio playback is blocked. Check your browser’s sound settings."))}><Volume2 data-icon="inline-start" aria-hidden="true" />Enable sound</Button>}
    {error && <Alert variant="destructive"><AlertTitle>Call needs attention</AlertTitle><AlertDescription>{error}</AlertDescription></Alert>}
    {state === "ended" && <Link href="/calls" className={buttonVariants({ variant: "outline" })}>View saved calls</Link>}
    <p className="call-privacy">Use demo details. Audio is processed by Azure Speech and text by OpenAI. Transcripts are saved locally; bookings and callbacks update the demo clinic’s Google records.</p>
    <div ref={audioContainer} hidden />
  </section><section className="live-transcript" aria-labelledby="live-heading"><div className="section-heading"><h2 id="live-heading">Live conversation</h2><span>{active ? "In progress" : "Browser call"}</span></div>
    {lines.length ? <ol aria-live="polite" aria-relevant="additions text">{lines.map(line => <li key={line.id}><strong>{line.speaker}</strong><p>{line.text}</p></li>)}</ol> : <EmptyState title="Your conversation appears here">Try “What are your hours?” or “I’d like to book a cleaning.”</EmptyState>}
  </section></div>;
}
