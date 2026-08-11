from dataclasses import dataclass, field
from typing import Optional, Dict, Any, Protocol
import re
import os
import json
import urllib.request
import urllib.error

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "device_states.json")

@dataclass
class IntentResult:
    action: Optional[str]  # e.g., "turn_on", "turn_off", "increase", "decrease"
    device: Optional[str]  # e.g., "fan", "light", "ac", "tv", "thermostat"
    raw_command: str
    confidence: float = 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        meta_str = f" ({self.metadata})" if self.metadata else ""
        return (
            f"Detected Action: {self.action or 'Unknown'}\n"
            f"Detected Device: {self.device or 'Unknown'}\n"
            f"Confidence:      {self.confidence:.2f}\n"
            f"Raw Command:    \"{self.raw_command}\"{meta_str}"
        )


class IntentParser(Protocol):
    """Abstract interface so Keyword and AI Parsers can be used interchangeably."""
    def parse(self, text: str) -> IntentResult:
        ...


class KeywordIntentParser:
    """Rule-based intent parser using simple keyword matching."""
    
    DEVICES = {
        "fan": ["fan", "blower", "ceiling fan"],
        "light": ["light", "lamp", "bulb", "lights"],
        "ac": ["ac", "air conditioner", "air conditioning", "cooler"],
        "tv": ["tv", "television"],
        "door": ["door", "gate", "lock"],
    }
    
    ACTIONS = {
        "turn_on": ["turn on", "switch on", "enable", "start", "power on"],
        "turn_off": ["turn off", "switch off", "disable", "stop", "power off", "shut down"],
        "increase": ["increase", "speed up", "raise", "higher"],
        "decrease": ["decrease", "slow down", "lower"],
    }

    def parse(self, text: str) -> IntentResult:
        lowered = text.strip().lower()
        
        detected_action = next((act for act, kws in self.ACTIONS.items() if any(kw in lowered for kw in kws)), None)
        detected_device = next((dev for dev, kws in self.DEVICES.items() if any(re.search(rf"\b{re.escape(kw)}\b", lowered) for kw in kws)), None)
        
        confidence = 0.9 if (detected_action and detected_device) else 0.4 if (detected_action or detected_device) else 0.0

        return IntentResult(
            action=detected_action,
            device=detected_device,
            raw_command=text,
            confidence=confidence,
            metadata={"parser": "keyword"}
        )


class AIIntentParser:
    """
    AI-powered intent parser using OpenAI-compatible API endpoint.
    Default endpoint: http://localhost:20128/v1
    Environment variables:
      - OMNIROUTE_API_KEY: Auth token
      - OMNIROUTE_MODEL: Target model ID (e.g. auto/best-fast)
    """
    def __init__(
        self,
        base_url: str = "http://localhost:20128/v1",
        api_key_env: str = "OMNIROUTE_API_KEY",
        model: Optional[str] = None,
        timeout: float = 15.0
    ):
        self.base_url = base_url.rstrip("/")
        raw_key = os.environ.get(api_key_env, "omniroute-default-key")
        self.api_key = raw_key.strip()
        self.model = model or os.environ.get("OMNIROUTE_MODEL", "auto/best-fast")
        self.timeout = timeout

    def parse(self, text: str) -> IntentResult:
        url = f"{self.base_url}/chat/completions"
        
        system_prompt = (
            "You are a smart home intent recognition system. "
            "Analyze natural language voice/text commands and identify the requested target device and action.\n"
            "Output strictly valid JSON with keys:\n"
            "{\n"
            '  "action": "turn_on" | "turn_off" | "increase" | "decrease" | "toggle" | "set_level" | null,\n'
            '  "device": "fan" | "light" | "ac" | "tv" | "door" | "thermostat" | string | null,\n'
            '  "confidence": float (0.0 to 1.0)\n'
            "}"
        )

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}"
        }

        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text}
            ],
            "temperature": 0.0
        }

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                resp_text = resp.read().decode("utf-8")
                
                # Handle non-streamed or SSE streamed fallback response
                if resp_text.startswith("data:"):
                    content_parts = []
                    for line in resp_text.splitlines():
                        if line.startswith("data: ") and not line.endswith("[DONE]"):
                            try:
                                chunk = json.loads(line[6:])
                                delta = chunk["choices"][0]["delta"].get("content", "")
                                content_parts.append(delta)
                            except Exception:
                                pass
                    content = "".join(content_parts)
                else:
                    response_json = json.loads(resp_text)
                    content = response_json["choices"][0]["message"]["content"]

                # Extract JSON object from content
                json_match = re.search(r"\{.*\}", content, re.DOTALL)
                if not json_match:
                    raise ValueError(f"Could not parse JSON from output: {content}")

                parsed = json.loads(json_match.group(0))
                
                return IntentResult(
                    action=parsed.get("action"),
                    device=parsed.get("device"),
                    raw_command=text,
                    confidence=float(parsed.get("confidence", 0.95)),
                    metadata={"parser": "ai", "model": self.model}
                )

        except urllib.error.HTTPError as err:
            error_body = err.read().decode("utf-8", errors="ignore")
            return IntentResult(
                action=None,
                device=None,
                raw_command=text,
                confidence=0.0,
                metadata={"error": f"HTTP {err.code}: {err.reason}", "details": error_body}
            )
        except urllib.error.URLError as err:
            return IntentResult(
                action=None,
                device=None,
                raw_command=text,
                confidence=0.0,
                metadata={"error": f"Connection failed to {self.base_url}: {err.reason}"}
            )
        except Exception as err:
            return IntentResult(
                action=None,
                device=None,
                raw_command=text,
                confidence=0.0,
                metadata={"error": f"Parse error: {str(err)}"}
            )


def update_device_state(device: Optional[str], action: Optional[str]):
    """
    Updates device_states.json with new state based on device and action.
    This communicates live state changes to dashboard.py in real-time.
    """
    if not device or not action or device == "Unknown" or action == "Unknown":
        return

    # Normalize device key
    dev_key = device.strip().lower()
    if dev_key in ["lights", "lamp", "bulb"]:
        dev_key = "light"
    elif dev_key in ["ceiling fan", "blower"]:
        dev_key = "fan"
    elif dev_key in ["air conditioner", "air conditioning", "cooler"]:
        dev_key = "ac"
    elif dev_key in ["television"]:
        dev_key = "tv"

    if dev_key not in ["fan", "light", "ac", "tv"]:
        return

    # Read current states
    states = {"fan": "off", "light": "off", "ac": "off", "tv": "off"}
    try:
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, "r") as f:
                states.update(json.load(f))
    except Exception:
        pass

    # Determine target state
    act_key = action.strip().lower()
    if act_key in ["turn_on", "increase", "set_level"]:
        new_state = "on"
    elif act_key in ["turn_off", "decrease"]:
        new_state = "off"
    elif act_key == "toggle":
        new_state = "off" if states.get(dev_key) == "on" else "on"
    else:
        return

    states[dev_key] = new_state

    # Write updated state file
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(states, f, indent=2)
        print(f"📊 [Dashboard Sync]: {dev_key.upper()} -> {new_state.upper()}")
    except Exception as err:
        print(f"[Dashboard Sync Error] Failed to update state file: {err}")


def record_and_transcribe(duration: float = 5.0, sample_rate: int = 16000, model_name: str = "base") -> str:
    """
    Records audio for `duration` seconds from default microphone using sounddevice
    and transcribes it using OpenAI Whisper ('base' model).
    """
    try:
        import sounddevice as sd
        import numpy as np
        import whisper
    except ImportError as err:
        print(f"\n[Voice Error] Required package missing: {err}")
        print("Install required libraries: pip3 install openai-whisper sounddevice numpy --break-system-packages")
        return ""

    print(f"\n🎤 [Voice Mode] Recording audio from microphone for {duration} seconds... SPEAK NOW!")
    
    try:
        # Record 16kHz mono audio
        audio_data = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1, dtype='float32')
        sd.wait()
        print("🎙️ [Voice Mode] Recording finished! Loading Whisper ('base') model and transcribing...")

        # Flatten audio data array
        audio_np = audio_data.flatten()

        # Transcribe with Whisper
        model = whisper.load_model(model_name)
        result = model.transcribe(audio_np, fp16=False)
        
        transcribed_text = result.get("text", "").strip()
        print(f"📝 [Whisper Transcribed]: \"{transcribed_text}\"")
        return transcribed_text

    except Exception as e:
        print(f"\n[Voice Error] Failed to record or transcribe audio: {e}")
        return ""


def speak_confirmation(result: IntentResult):
    """
    Uses pyttsx3 to speak a spoken audio confirmation after parsing an intent.
    Handles missing or unknown action/device gracefully.
    """
    try:
        import pyttsx3
        engine = pyttsx3.init()
    except Exception as err:
        print(f"[TTS Error] Could not initialize pyttsx3: {err}")
        return

    # Check for invalid/missing action or device
    if not result.action or not result.device or result.action == "Unknown" or result.device == "Unknown":
        phrase = "Sorry, I did not understand that command."
    else:
        action_phrase_map = {
            "turn_on": f"Turning on the {result.device}.",
            "turn_off": f"Turning off the {result.device}.",
            "increase": f"Increasing the {result.device}.",
            "decrease": f"Decreasing the {result.device}.",
            "toggle": f"Toggling the {result.device}.",
            "set_level": f"Setting the {result.device}."
        }
        phrase = action_phrase_map.get(result.action, f"Executing {result.action} on the {result.device}.")

    print(f"🔊 [TTS Speaking]: \"{phrase}\"")
    try:
        engine.say(phrase)
        engine.runAndWait()
    except Exception as err:
        print(f"[TTS Error] Failed to speak: {err}")


def main():
    import sys

    use_ai = "--ai" in sys.argv or os.environ.get("USE_AI_PARSER") == "1"
    use_voice = "--voice" in sys.argv
    use_speak = "--speak" in sys.argv
    model_name = os.environ.get("OMNIROUTE_MODEL", "auto/best-fast")

    # Select parser backend
    if use_ai:
        print(f"Initializing AIIntentParser (Targeting http://localhost:20128/v1 | Model: {model_name})...")
        parser: IntentParser = AIIntentParser(model=model_name)
    else:
        print("Initializing KeywordIntentParser (Pass '--ai' to use AI parser)...")
        parser: IntentParser = KeywordIntentParser()

    print("\n--- Smart Home Command Parser ---")

    # Voice input mode
    if use_voice:
        transcribed_text = record_and_transcribe(duration=5.0, model_name="base")
        if transcribed_text:
            print("\n=== Parsing Transcribed Intent ===")
            result = parser.parse(transcribed_text)
            print(result)

            # Update live GUI dashboard
            update_device_state(result.device, result.action)

            if use_speak:
                speak_confirmation(result)
        else:
            print("[Voice Mode] No audio captured or transcription was empty.")
            if use_speak:
                speak_confirmation(IntentResult(action=None, device=None, raw_command=""))
        return

    # Text mode: Predefined test commands
    print("Type a command (e.g., 'it's freezing in here', 'turn on the fan') or 'exit' to quit.\n")
    test_commands = [
        "turn on the fan",
        "it's way too hot in here, spin up the ceiling fan",
        "can you kill the living room lights?",
        "start the air conditioner",
        "good morning"
    ]

    print("=== Testing Predefined Text Commands ===")
    for cmd in test_commands:
        result = parser.parse(cmd)
        print(f"\n[Command]: \"{cmd}\"")
        print(result)

        # Update live GUI dashboard
        update_device_state(result.device, result.action)

        if use_speak:
            speak_confirmation(result)

    print("\n" + "=" * 40 + "\n")


if __name__ == "__main__":
    main()
