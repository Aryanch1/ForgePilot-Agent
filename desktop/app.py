"""ForgePilot desktop window (Tkinter, standard library only).

Author: Aryanmouli Cherupalli. This is the file PyInstaller packages
into ForgePilot.exe for Windows. Voice buttons use the platform speech
tools when present and fall back to typing, saying so plainly.
"""

import os
import sys
import tkinter as tk
from tkinter import scrolledtext

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent import handle, load_state, save_state  # noqa: E402

STATE_PATH = os.environ.get(
    "FORGEPILOT_STATE",
    os.path.join(os.path.expanduser("~"), "forgepilot-state.json"),
)


class ForgePilotApp:
    def __init__(self, root):
        self.root = root
        root.title("ForgePilot Agent")
        root.geometry("760x620")
        root.configure(bg="#161009")
        self.state = load_state(STATE_PATH)

        tk.Label(root, text="ForgePilot", font=("Segoe UI", 26, "bold"),
                 bg="#161009", fg="#F5F1E6").pack(anchor="w", padx=20, pady=(16, 0))
        tk.Label(root, text="Your coding helper assistant. "
                            "Paste code after explain: or review: and get verified answers.",
                 font=("Segoe UI", 11), bg="#161009", fg="#C9BBA6").pack(anchor="w", padx=20)
        mode = "Gemini live" if os.environ.get("GEMINI_API_KEY") else "Offline demo mode (no Gemini key)"
        tk.Label(root, text=mode, font=("Segoe UI", 10, "bold"),
                 bg="#161009", fg="#FF7A1A").pack(anchor="w", padx=20, pady=(4, 10))

        self.output = scrolledtext.ScrolledText(
            root, wrap=tk.WORD, font=("Segoe UI", 11),
            bg="#241A10", fg="#F5F1E6", insertbackground="#F5F1E6", relief="flat")
        self.output.pack(fill="both", expand=True, padx=20, pady=6)
        self.say("ForgePilot", "Say help for commands. Paste code after explain: or review: in the box below (Ctrl+Enter sends).")

        row = tk.Frame(root, bg="#161009")
        row.pack(fill="x", padx=20, pady=(6, 18))
        self.entry = tk.Text(row, height=4, font=("Consolas", 11), bg="#241A10",
                             fg="#F5F1E6", insertbackground="#F5F1E6", relief="flat")
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Control-Return>", lambda _event: self.send())
        tk.Button(row, text="Send", command=self.send, bg="#FF7A1A", fg="#161009",
                  font=("Segoe UI", 11, "bold"), relief="flat", padx=18).pack(side="left", padx=(8, 0))
        tk.Button(row, text="Voice", command=self.voice, bg="#3A2A18", fg="#F5F1E6",
                  font=("Segoe UI", 11), relief="flat", padx=14).pack(side="left", padx=(8, 0))
        self.entry.focus_set()

    def say(self, who, text):
        self.output.insert(tk.END, f"{who}: {text}\n\n")
        self.output.see(tk.END)

    def send(self):
        command = self.entry.get("1.0", tk.END).strip()
        if not command:
            return
        self.entry.delete("1.0", tk.END)
        self.say("You", command)
        result = handle(self.state, command)
        self.state = result["state"]
        save_state(STATE_PATH, self.state)
        self.say("ForgePilot", result["reply"])
        self.speak(result["reply"])

    def voice(self):
        try:
            import speech_recognition  # optional, not bundled
            recognizer = speech_recognition.Recognizer()
            with speech_recognition.Microphone() as source:
                audio = recognizer.listen(source, timeout=5)
            self.entry.insert("1.0", recognizer.recognize_google(audio))
            self.send()
        except Exception:
            self.say("ForgePilot", "Voice input is not available on this "
                                   "machine, so typed input stays on. Type your command below.")

    def speak(self, text):
        try:
            import pyttsx3  # optional, not bundled
            engine = pyttsx3.init()
            engine.say(text[:300])
            engine.runAndWait()
        except Exception:
            pass  # text reply already shown; voice out is best effort


def main():
    root = tk.Tk()
    ForgePilotApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
