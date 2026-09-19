"""Create the synthetic FAQ WAV and verify it with real Azure STT."""
from pathlib import Path
import wave

import azure.cognitiveservices.speech as speech
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


def main():
    values = dotenv_values(ROOT / ".env")
    if not values.get("AZURE_SPEECH_KEY") or not values.get("AZURE_SPEECH_REGION"):
        raise SystemExit("Configure AZURE_SPEECH_KEY and AZURE_SPEECH_REGION")
    config = speech.SpeechConfig(subscription=values["AZURE_SPEECH_KEY"], region=values["AZURE_SPEECH_REGION"])
    config.speech_synthesis_voice_name = "en-US-JennyNeural"
    config.set_speech_synthesis_output_format(speech.SpeechSynthesisOutputFormat.Riff16Khz16BitMonoPcm)
    folder = ROOT / ".data"
    folder.mkdir(exist_ok=True, mode=0o700)
    path = folder / "faq.wav"
    # Retain the native synthesizer for the whole asynchronous operation.
    synth = speech.SpeechSynthesizer(speech_config=config, audio_config=speech.audio.AudioOutputConfig(filename=str(path)))
    result = synth.speak_text_async("What are your hours?").get()
    if result.reason != speech.ResultReason.SynthesizingAudioCompleted:
        raise SystemExit("Azure TTS failed: " + result.reason.name)
    recognizer = speech.SpeechRecognizer(speech_config=config, audio_config=speech.audio.AudioConfig(filename=str(path)))
    result = recognizer.recognize_once_async().get()
    if result.reason != speech.ResultReason.RecognizedSpeech or "hours" not in result.text.lower():
        raise SystemExit("Azure did not recognize the FAQ waveform")
    print("Real Azure TTS -> WAV -> STT passed: What are your hours?")
    print("Synthetic FAQ audio:", path)
    # The browser needs time to connect and play its greeting before the fake mic speaks.
    with wave.open(str(path), "rb") as source:
        params = source.getparams()
        frames = source.readframes(source.getnframes())
    silence = bytes(params.framerate * params.nchannels * params.sampwidth)
    browser_path = folder / "web-faq-input.wav"
    with wave.open(str(browser_path), "wb") as output:
        output.setparams(params)
        output.writeframes(silence * 12 + frames + silence * 40)
    browser_path.chmod(0o600)
    print("Prepared synthetic browser microphone fixture with 12 seconds of initial silence")


if __name__ == "__main__":
    main()
