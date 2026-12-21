# ForgePilot Agent

A Jarvis like coding helper that explains, reviews, debugs, and generates code from plain language commands. Built by Aryanmouli Cherupalli.

Paste code after `explain:` or `review:`, paste an error after `debug:`, or just say what you need: "write a function to validate email", "git undo last commit keep changes", "regex for uuid". ForgePilot plans the step, uses a real local tool, verifies the result against stored state, and reports back in plain words.

Safety is the core design: ForgePilot never executes shell commands, never deletes files, and never runs git for you. Destructive git moves and shell or delete requests go to an approval inbox with a risk label and a plain consequence line. Approving only reveals the command text with a warning, so you run it yourself only if you still want to.

## Who it helps

Developers who want a fast second pair of eyes: a structural walkthrough of unfamiliar code, a line numbered review that flags hardcoded secrets without ever echoing them, plain explanations of common errors, honest Big O estimates, real starter templates in your preferred language, test skeletons from a signature, exact git commands from plain words, and regex patterns verified by actually running them on examples.

## How it works

1. Understand: the command is matched to one of the local tools, or treated as a general coding question.
2. Plan: every reply shows the plan line, for example "Scan line by line, redact secrets, score, recount".
3. Use tools: explain, review, debug, complexity, generate, tests, git, and regex run locally with no network needed.
4. Verify: mutating commands re-read stored state and include a verified line before anything counts as done. Review scores are verified by recount, and regex examples are verified by running the pattern.
5. Report: plain words, honest limits. Structural analysis is labelled as structural, complexity is labelled an estimate, unknown errors and unknown generate requests are never dressed up as real answers.

Gemini governs general coding questions when a key is present. With no key, or a key that does not work, ForgePilot runs in clearly labelled offline demo mode and every local tool still works. The key lives only in the `GEMINI_API_KEY` environment variable on desktop, in device storage on mobile, or in the server environment for the web endpoint. It is never in code.

## Commands

| Command | What it does |
|---|---|
| `explain: <code>` | Language detection, functions, classes, loops, conditionals, imports, plain summary |
| `review: <code>` | Line numbered findings with severity and a score. Secrets flagged and redacted, bare except, mutable defaults, `== None`, debug prints, TODOs, long lines, eval/exec, unused imports |
| `debug: <error>` | Plain explanation, likely causes, fix steps for common errors. Unknown errors get honest general steps |
| `complexity: <code>` | Big O estimate from loop nesting and recursion, with the reason |
| `write a function to validate email` | Real templates: validate email, read CSV, retry with backoff, debounce, fetch JSON, slugify, chunk a list, palindrome, flatten, remove duplicates, fibonacci, count words. Unknown requests get a labelled skeleton |
| `tests for: def add(a, b):` | Pytest or jest skeleton with happy path, edge, and error cases |
| `git undo last commit keep changes` | Exact git command, plain explanation, risk label. Never executed |
| `git force push` | Destructive: approval inbox first, command hidden until approved, still never executed |
| `regex for email` | Pattern, plain explanation, examples verified by running it |
| `explain regex ^\d{4}$` | Token by token breakdown |
| `remember my language is javascript` | Preference memory, viewable with `what do you remember`, clearable with `forget everything` |
| `remind me tomorrow to review the pull request` | Reminders with `reminders` and `done reminder 1` |
| `follow up on the API refactor` | Follow up tracking with `follow ups` and `resolve follow up 1` |
| `approvals` / `approve 1` / `edit 1 <safer command>` / `reject 1` / `snooze 1` | Approval inbox, 48 hour expiry |
| `briefing` | Due reminders, open follow ups, pending approvals, reviews run so far |
| `help` | Every command with examples |

Voice input and output use the platform speech tools where available, with a typed fallback that says so plainly when voice is not available on the machine.

## Example session (real output)

From `examples/trial-session.txt`, a real 17 command run in offline demo mode:

```text
you> review: api_key = 'REPLACE_ME_DEMO_VALUE'

def fetch(url, cache={}):
    try:
        return cache[url]
    except:
        print('failed')  # TODO handle properly
[offline demo mode] plan: Scan line by line, redact secrets, score, recount
Review complete. Score: 53/100. Findings: 5 (critical 1, high 0, medium 2, low 2).
  line 1 [critical] hardcoded secret value (redacted, never echoed). Move it to an environment variable and rotate it.
  line 3 [medium] mutable default argument is shared between calls. Use None and create it inside.
  line 6 [medium] bare except swallows every error, including real bugs. Catch a specific exception.
  line 7 [low] print/debug output left in. Use logging, or remove before shipping.
  line 7 [low] TODO/FIXME marker still open.
Verified by recount: 5 findings in the severity buckets.

you> git force push
[offline demo mode] plan: Classify risk, gate destructive git behind approval
That git move is destructive, so it went to the approval inbox as request 1 [high risk]. Overwrites the remote branch with your local one. The lease variant refuses if someone else pushed in the meantime, which is safer than plain force. Say approve 1 to reveal the command, or reject 1.

you> regex for email
[offline demo mode] plan: Look up the pattern, run it on examples to verify
Regex for email: ^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$
In plain words: letters/digits and ._%+- , then @, then a domain, a dot, and a 2+ letter ending.
Verified by actually running it:
  matches: ada@example.com -> True
  matches: first.last+tag@sub.domain.co -> True
  rejects: not-an-email -> True
  rejects: ada@.com -> True
Verified: True.
```

## Run on desktop (Windows exe)

The Windows exe is built by the GitHub Actions workflow in this repo (`.github/workflows/build-exe.yml`, PyInstaller on a Windows runner) and published to the `exe-v1.0.0` GitHub Release as `ForgePilot.exe`. Download it from the Releases page and double click it. No install needed. The exe is unsigned, so Windows SmartScreen may ask you to confirm the first time: choose More info, then Run anyway.

For live Gemini answers, set your free key as an environment variable before launching:

```powershell
$env:GEMINI_API_KEY = "your key here"
.\ForgePilot.exe
```

Without a key the app runs in clearly labelled offline demo mode and every local tool works.

## Run the desktop agent from source (any OS)

Python 3.12, standard library only:

```bash
python desktop/cli.py "regex for email"
python desktop/cli.py            # interactive, type help
python desktop/app.py            # desktop window
```

State lives in `~/forgepilot-state.json` for the window, or `forgepilot-state.json` beside the CLI. Set `FORGEPILOT_STATE` to choose the path.

## Run on mobile (Android APK and Expo)

The Android APK is built by the GitHub Actions workflow in this repo (`.github/workflows/build-apk.yml`, Expo prebuild plus Gradle) and published to the `apk-v1.0.0` GitHub Release as `ForgePilot.apk`. Download it from the Releases page and install it. The build is signed with a debug key, so Android may ask you to allow installing from your browser or files the first time.

Or run it with Expo:

```bash
npm install
npm start          # scan the QR code with Expo Go
npm run web        # web version
```

On mobile, paste your free Gemini key in the app to enable live answers. The key stays in device storage only. Without it, offline demo mode is labelled plainly and every local tool works.

## Tests

```bash
pip install -r requirements.txt
python -m pytest tests/test_agent.py -q   # 31 tests
npm test                                   # 14 JavaScript engine tests
npm run typecheck
npm run lint
npx expo export --platform web
```

## Tech

Python standard library only for the desktop agent (no FastAPI, no third party runtime packages). Expo and React Native for mobile and web, with the same engine mirrored in JavaScript (`lib/engine.js`) so behaviour matches on every platform. Gemini 2.5 Flash governs general questions when a key is present.

## License

MIT License. Copyright (c) 2026 Aryanmouli Cherupalli.

Author: Aryanmouli Cherupalli.
