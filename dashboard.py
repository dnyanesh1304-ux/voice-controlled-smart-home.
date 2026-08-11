import tkinter as tk
from tkinter import ttk
import json
import os
import time

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "device_states.json")

DEVICE_CONFIG = {
    "fan": {"name": "Fan", "icon": "🌀"},
    "light": {"name": "Light", "icon": "💡"},
    "ac": {"name": "Air Conditioner", "icon": "❄️"},
    "tv": {"name": "Television", "icon": "📺"}
}

COLOR_SCHEME = {
    "bg": "#11111B",          # Deep dark background
    "card_off": "#1E1E2E",    # Dark gray for OFF
    "card_on": "#15803D",     # Vibrant green for ON
    "text_dark": "#CDD6F4",   # Light text
    "text_muted": "#A6ADC8",  # Muted text
    "accent_on": "#4ADE80",   # Bright green accent
    "accent_off": "#6C7086"   # Muted gray accent
}


class SmartHomeDashboard:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Smart Home Live Dashboard")
        self.root.geometry("640x520")
        self.root.configure(bg=COLOR_SCHEME["bg"])
        self.root.resizable(False, False)

        self.last_mtime = 0
        self.current_states = {}

        # Header Title
        title_label = tk.Label(
            self.root,
            text="🏠 Smart Home Controller Dashboard",
            font=("Helvetica", 18, "bold"),
            bg=COLOR_SCHEME["bg"],
            fg="#F5E0DC",
            pady=15
        )
        title_label.pack()

        # Devices Grid Container
        self.grid_frame = tk.Frame(self.root, bg=COLOR_SCHEME["bg"])
        self.grid_frame.pack(padx=20, pady=10, fill="x")

        self.device_cards = {}
        
        # Grid placement: 2x2 layout
        coords = [("fan", 0, 0), ("light", 0, 1), ("ac", 1, 0), ("tv", 1, 1)]
        
        for dev_key, row, col in coords:
            card = self._create_device_card(self.grid_frame, dev_key, row, col)
            self.device_cards[dev_key] = card

        # Live Activity Log Frame
        log_frame = tk.Frame(self.root, bg=COLOR_SCHEME["bg"])
        log_frame.pack(padx=20, pady=15, fill="both", expand=True)

        log_title = tk.Label(
            log_frame,
            text="📋 Live Activity Log",
            font=("Helvetica", 12, "bold"),
            bg=COLOR_SCHEME["bg"],
            fg=COLOR_SCHEME["text_muted"],
            anchor="w"
        )
        log_title.pack(fill="x", pady=(0, 5))

        self.log_text = tk.Text(
            log_frame,
            height=6,
            bg="#181825",
            fg="#CDD6F4",
            font=("Courier", 11),
            bd=0,
            highlightthickness=1,
            highlightbackground="#313244",
            padx=10,
            pady=8
        )
        self.log_text.pack(fill="both", expand=True)

        # Initial Load & Start Polling
        self.poll_device_states()

    def _create_device_card(self, parent, dev_key, row, col):
        config = DEVICE_CONFIG[dev_key]

        card_frame = tk.Frame(
            parent,
            bg=COLOR_SCHEME["card_off"],
            bd=0,
            relief="flat",
            highlightthickness=2,
            highlightbackground="#313244"
        )
        card_frame.grid(row=row, column=col, padx=10, pady=10, sticky="nsew")
        parent.grid_columnconfigure(col, weight=1)

        # Icon
        icon_label = tk.Label(
            card_frame,
            text=config["icon"],
            font=("Segoe UI Emoji", 32),
            bg=COLOR_SCHEME["card_off"],
            fg="#FFFFFF"
        )
        icon_label.pack(pady=(15, 2))

        # Device Name
        name_label = tk.Label(
            card_frame,
            text=config["name"],
            font=("Helvetica", 14, "bold"),
            bg=COLOR_SCHEME["card_off"],
            fg=COLOR_SCHEME["text_dark"]
        )
        name_label.pack()

        # Status Pill / Label
        status_label = tk.Label(
            card_frame,
            text="OFF",
            font=("Helvetica", 11, "bold"),
            bg="#313244",
            fg=COLOR_SCHEME["accent_off"],
            padx=15,
            pady=3
        )
        status_label.pack(pady=(8, 15))

        return {
            "frame": card_frame,
            "icon": icon_label,
            "name": name_label,
            "status": status_label
        }

    def update_card_visuals(self, dev_key, is_on):
        card = self.device_cards[dev_key]
        if is_on:
            bg_color = COLOR_SCHEME["card_on"]
            status_text = "● ON"
            status_bg = "#22C55E"
            status_fg = "#FFFFFF"
        else:
            bg_color = COLOR_SCHEME["card_off"]
            status_text = "○ OFF"
            status_bg = "#313244"
            status_fg = COLOR_SCHEME["accent_off"]

        card["frame"].configure(bg=bg_color, highlightbackground=status_bg)
        card["icon"].configure(bg=bg_color)
        card["name"].configure(bg=bg_color)
        card["status"].configure(text=status_text, bg=status_bg, fg=status_fg)

    def log_event(self, message):
        timestamp = time.strftime("[%H:%M:%S]")
        self.log_text.insert(tk.END, f"{timestamp} {message}\n")
        self.log_text.see(tk.END)

    def poll_device_states(self):
        """Poll device_states.json file for updates."""
        try:
            if os.path.exists(STATE_FILE):
                mtime = os.path.getmtime(STATE_FILE)
                if mtime != self.last_mtime:
                    self.last_mtime = mtime
                    with open(STATE_FILE, "r") as f:
                        states = json.load(f)

                    for dev_key, state_val in states.items():
                        if dev_key in self.device_cards:
                            is_on = (str(state_val).lower() == "on")
                            prev_state = self.current_states.get(dev_key)

                            if prev_state != state_val:
                                self.current_states[dev_key] = state_val
                                self.update_card_visuals(dev_key, is_on)
                                if prev_state is not None:
                                    self.log_event(f"State Change: {DEVICE_CONFIG[dev_key]['name']} -> {state_val.upper()}")
                                else:
                                    self.log_event(f"Initialized: {DEVICE_CONFIG[dev_key]['name']} is {state_val.upper()}")
        except Exception as e:
            pass

        # Schedule next poll in 300 ms
        self.root.after(300, self.poll_device_states)


def main():
    root = tk.Tk()
    app = SmartHomeDashboard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
