"""ForgePilot Agent engine.

A Jarvis like coding helper built by Aryanmouli Cherupalli. Plain
language commands in, a clear plan, real local tools (explain, review,
debug, complexity, generate, tests, git, regex), and a report back that
is verified against stored state before anything counts as done.

Safety first: ForgePilot never executes shell commands, never deletes
files, and never runs git for you. Risky requests go to an approval
inbox; approving only reveals the command text with a warning so you
can run it yourself if you still want to.

Gemini governs general coding questions when GEMINI_API_KEY is present
in the environment. With no key, or a key that does not work, the agent
runs in clearly labelled offline demo mode and every local tool still
works. The key is never stored in code or in the state file.
"""

import json
import os
import re
import urllib.request
from datetime import datetime, timedelta

HELP_TEXT = """ForgePilot commands (plain words work, paste code after a colon):
  explain: <paste code>            structural walkthrough of a snippet
  review: <paste code>             line numbered findings, secrets redacted
  debug: <paste an error>          plain explanation and fix steps
  complexity: <paste code>         Big O estimate and why
  write a function to validate email   (also: read csv, retry with backoff,
      debounce, fetch json, slugify, chunk a list, palindrome, flatten)
  tests for: def add(a, b):        pytest or jest skeleton from the signature
  git undo last commit keep changes | git create new branch feature-x
  git see what changed | git force push (approval first, never executed)
  regex for email | regex for uuid | explain regex ^\\d{4}$
  remember my language is javascript | what do you remember | forget everything
  remind me tomorrow to review the pull request | reminders | done reminder 1
  follow up on the API refactor | follow ups | resolve follow up 1
  approvals | approve 1 | edit 1 <safer command> | reject 1 | snooze 1
  briefing | help"""

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}


def blank_state():
    return {
        "preferences": {},
        "approvals": [],
        "reminders": [],
        "followups": [],
        "stats": {"reviews": 0, "explains": 0, "generated": 0},
        "next_id": 1,
    }


def _next_id(state):
    value = state["next_id"]
    state["next_id"] += 1
    return value


def fmt(dt):
    return dt.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")


def preferred_language(state):
    raw = str(state["preferences"].get("language", "python")).lower()
    if raw in ("js", "javascript", "node", "typescript", "ts"):
        return "javascript"
    return "python"


def detect_language(code):
    lowered = code.lower()
    scores = {
        "python": len(re.findall(r"^\s*(def |import |from \w+ import|print\(|elif |None|True|False)", code, re.M)),
        "javascript": len(re.findall(r"\b(const|let|var|function|console\.log|=>|require\()", code)),
        "java": len(re.findall(r"\b(public|private|static|void|System\.out|class \w+ \{)", code)),
        "c++": len(re.findall(r"(#include|std::|cout)", code)),
        "go": len(re.findall(r"\b(func |package |fmt\.)", code)),
        "rust": len(re.findall(r"\b(fn |let mut|println!)", code)),
        "php": 2 if "<?php" in lowered else 0,
        "sql": len(re.findall(r"\b(SELECT|FROM|WHERE|INSERT INTO)\b", code)),
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "unknown"


def explain_code(code):
    code = code.strip("\n")
    lines = code.splitlines()
    language = detect_language(code)
    functions = re.findall(r"^\s*def\s+(\w+)\s*\(", code, re.M)
    functions += re.findall(r"function\s+(\w+)\s*\(", code)
    functions += re.findall(r"^\s*(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(", code, re.M)
    classes = re.findall(r"^\s*class\s+(\w+)", code, re.M)
    loops = len(re.findall(r"(?m)(?:^|[;{])\s*(?:for|while)\b", code))
    conditionals = len(re.findall(r"\b(if|elif|else if|switch)\b", code))
    imports = re.findall(r"^\s*(?:import|from)\s+([\w\.]+)", code, re.M)
    imports += re.findall(r"require\(['\"]([^'\"]+)['\"]\)", code)
    returns = len(re.findall(r"\breturn\b", code))
    comments = len(re.findall(r"^\s*(#|//|/\*)", code, re.M))
    out = [f"Language looks like: {language} (structural analysis, offline).",
           f"Size: {len(lines)} lines, {comments} comment lines."]
    out.append("Functions: " + (", ".join(functions) if functions else "none found"))
    out.append("Classes: " + (", ".join(classes) if classes else "none found"))
    out.append(f"Loops: {loops}. Conditionals: {conditionals}. Return statements: {returns}.")
    out.append("Imports: " + (", ".join(imports) if imports else "none found"))
    parts = []
    if functions:
        parts.append(f"defines {len(functions)} function(s)")
    if classes:
        parts.append(f"defines {len(classes)} class(es)")
    if loops:
        parts.append(f"repeats work with {loops} loop(s)")
    if conditionals:
        parts.append(f"branches on {conditionals} condition(s)")
    if returns:
        parts.append("hands a value back to its caller")
    summary = "In plain words, this snippet " + (", ".join(parts) if parts else "runs top to bottom with no functions or loops") + "."
    out.append(summary)
    out.append("Note: this is honest structural analysis, not a full semantic read. Paste it to Gemini with a key set for a deeper walkthrough.")
    return "\n".join(out)


SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|password|passwd|secret|token|private[_-]?key)\b\s*[:=]\s*['\"][^'\"]{4,}['\"]"
)


def review_code(code):
    lines = code.strip("\n").splitlines()
    findings = []

    def add(severity, number, message):
        findings.append((severity, number, message))

    imported = {}
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if SECRET_RE.search(line):
            add("critical", i, "hardcoded secret value (redacted, never echoed). Move it to an environment variable and rotate it.")
        if re.search(r"\beval\s*\(", line) or re.search(r"\bexec\s*\(", line):
            add("high", i, "eval/exec runs arbitrary text as code. Replace with a safe parser or explicit logic.")
        if "shell=True" in line or "os.system(" in line:
            add("high", i, "shell command execution. Prefer subprocess with an argument list and no shell.")
        if re.match(r"except\s*:", stripped):
            add("medium", i, "bare except swallows every error, including real bugs. Catch a specific exception.")
        if re.search(r"def\s+\w+\([^)]*=\s*(\[\]|\{\})", line):
            add("medium", i, "mutable default argument is shared between calls. Use None and create it inside.")
        if re.search(r"(==|!=)\s*None\b", line):
            add("low", i, "compare with None using 'is' / 'is not', not == / !=.")
        if re.search(r"\bprint\s*\(", line) or "console.log(" in line:
            add("low", i, "print/debug output left in. Use logging, or remove before shipping.")
        if re.search(r"\b(TODO|FIXME|XXX)\b", line):
            add("low", i, "TODO/FIXME marker still open.")
        if len(line) > 100:
            add("low", i, f"very long line ({len(line)} characters). Split it for readability.")
        if re.search(r"\bopen\s*\(", line) and "with " not in line:
            add("low", i, "file opened without a with block may leak a handle. Use 'with open(...) as f:'.")
        match = re.match(r"\s*import\s+([\w\.]+)", line)
        if match:
            imported[match.group(1).split(".")[0]] = i
        match = re.match(r"\s*from\s+[\w\.]+\s+import\s+(.+)", line)
        if match:
            for name in match.group(1).split(","):
                imported[name.strip().split(" as ")[-1]] = i
    if re.search(r"^\s*try\s*:", code, re.M) and not re.search(r"^\s*except\b", code, re.M):
        add("medium", 1, "try block with no except: error handling looks unfinished.")
    for name, number in imported.items():
        uses = len(re.findall(rf"\b{re.escape(name)}\b", code))
        if uses <= 1:
            add("low", number, f"import '{name}' looks unused.")
    findings.sort(key=lambda item: item[1])
    weights = {"critical": 25, "high": 15, "medium": 8, "low": 3}
    score = max(0, 100 - sum(weights[s] for s, _, _ in findings))
    counts = {level: sum(1 for s, _, _ in findings if s == level) for level in weights}
    assert sum(counts.values()) == len(findings)
    out = [f"Review complete. Score: {score}/100. Findings: {len(findings)} "
           f"(critical {counts['critical']}, high {counts['high']}, "
           f"medium {counts['medium']}, low {counts['low']})."]
    if not findings:
        out.append("No issues found by the local checks. That is a good sign, not a guarantee.")
    for severity, number, message in findings:
        out.append(f"  line {number} [{severity}] {message}")
    out.append(f"Verified by recount: {sum(counts.values())} findings in the severity buckets.")
    return "\n".join(out), len(findings)


ERROR_GUIDE = [
    ("TypeError", r"TypeError|is not a function|Cannot read propert|not callable|unsupported operand",
     "A value is being used as the wrong type, for example calling something that is not a function, or adding text to a number.",
     ["Print or log the value and its type right before the failing line.",
      "Check the function actually returns what you think it returns.",
      "Guard against None/undefined before using the value."]),
    ("KeyError", r"KeyError",
     "Code asked a dictionary for a key that is not in it.",
     ["Print the dictionary keys before the lookup.",
      "Use .get(key, default) when the key may be missing.",
      "Check spelling and case of the key name."]),
    ("IndexError / list index out of range", r"IndexError|out of bounds|out of range",
     "Code asked for a position past the end of a list or string.",
     ["Check the length before indexing.",
      "Remember indexes start at 0, so the last valid index is len minus 1.",
      "Loop over the items directly instead of by index when you can."]),
    ("ModuleNotFoundError", r"ModuleNotFoundError|No module named|Cannot find module",
     "The import name cannot be found in the current environment.",
     ["Install the package, or check you are in the right virtual environment.",
      "Check the spelling of the import name.",
      "Make sure the file is not shadowed by a local file with the same name."]),
    ("SyntaxError", r"SyntaxError|unexpected token|IndentationError",
     "The parser could not read the code at all, usually a missing bracket, quote, colon, or bad indentation.",
     ["Look at the line named, and the line just above it.",
      "Count opening and closing brackets and quotes.",
      "In Python, check indentation is consistent spaces."]),
    ("NullPointerException", r"NullPointerException",
     "Java code used an object reference that is null.",
     ["Find which variable on that line can be null and log it.",
      "Initialize it, or add a null check before use.",
      "Trace back to where it should have been assigned."]),
    ("NameError / ReferenceError", r"NameError|ReferenceError|is not defined",
     "A name is used before it is defined, or it is spelled differently from its definition.",
     ["Check spelling and case against the definition.",
      "Make sure the definition runs before this line.",
      "Check the variable is in scope where you use it."]),
    ("ZeroDivisionError", r"ZeroDivisionError|division by zero",
     "Code divided by zero.",
     ["Check the divisor before dividing.",
      "Decide what should happen when the divisor is zero, and handle it."]),
    ("ValueError", r"ValueError|invalid literal",
     "A value has the right type but an unusable content, for example int('abc').",
     ["Print the exact value being converted.",
      "Validate or clean the input before converting.",
      "Wrap the conversion in try/except with a clear message."]),
    ("AttributeError", r"AttributeError|has no attribute",
     "Code asked an object for a method or field it does not have.",
     ["Print type(obj) to see what you actually have.",
      "Check the method name spelling against the docs.",
      "Make sure an earlier call did not return None."]),
    ("FileNotFoundError", r"FileNotFoundError|ENOENT|No such file",
     "The file path does not exist from where the program is running.",
     ["Print the absolute path being opened.",
      "Check the working directory the program starts in.",
      "Create the folder first if the program writes the file."]),
    ("Connection / timeout", r"ConnectionError|ECONNREFUSED|timed out|TimeoutError",
     "A network call could not reach its target in time.",
     ["Check the host and port, and that the service is running.",
      "Retry with backoff for temporary failures.",
      "Log the exact URL being called, without any secret."]),
]


def debug_error(text):
    for name, pattern, plain, steps in ERROR_GUIDE:
        if re.search(pattern, text):
            out = [f"This looks like: {name}.", f"In plain words: {plain}", "Fix steps:"]
            out += [f"  {i}. {step}" for i, step in enumerate(steps, 1)]
            out.append("Matched from the error text you pasted. If the failing line is different, paste the full traceback.")
            return "\n".join(out)
    return ("I do not recognise this error, so I will not invent a cause. General steps:\n"
            "  1. Read the last line of the traceback first; it names the error type.\n"
            "  2. Go to the file and line it names and print the values involved.\n"
            "  3. Shrink it to the smallest example that still fails.\n"
            "  4. Paste the full traceback here, or set GEMINI_API_KEY for a live read.")


def complexity(code):
    lines = code.strip("\n").splitlines()
    loop_depths = []
    brace_depth = 0
    for line in lines:
        stripped = line.strip()
        indent = len(line) - len(line.lstrip()) if line.strip() else 0
        if re.match(r"(for|while)\b", stripped):
            loop_depths.append(max(indent // 4, brace_depth))
        brace_depth += line.count("{") - line.count("}")
    if loop_depths:
        base = min(loop_depths)
        nesting = max(depth - base for depth in loop_depths) + 1
    elif re.search(r"\b(for|while)\b", code):
        nesting = 1
    else:
        nesting = 0
    functions = re.findall(r"^\s*def\s+(\w+)\s*\(", code, re.M)
    functions += re.findall(r"function\s+(\w+)\s*\(", code)
    self_calls = 0
    for name in functions:
        calls = len(re.findall(rf"\b{re.escape(name)}\s*\(", code))
        if calls > 1:
            self_calls = max(self_calls, calls - 1)
    if self_calls >= 2:
        big_o, why = "O(2^n)", "the function calls itself more than once, so the work roughly doubles each level"
    elif nesting >= 3:
        big_o, why = f"O(n^{nesting})", f"{nesting} loops are nested inside each other, so the inner work repeats for every outer step"
    elif nesting == 2:
        big_o, why = "O(n^2)", "a loop runs inside another loop, so n items each trigger up to n more steps"
    elif re.search(r"\b(sorted|\.sort)\s*\(", code) and nesting <= 1:
        big_o, why = "O(n log n)", "sorting dominates the work"
    elif re.search(r"\bmid\b", code) and nesting == 1:
        big_o, why = "O(log n)", "each step halves the search space, like binary search"
    elif nesting == 1:
        big_o, why = "O(n)", "one loop touches each item once"
    elif self_calls == 1:
        big_o, why = "O(n)", "the function calls itself once per step, one level per item"
    else:
        big_o, why = "O(1)", "no loops or recursion found, so the work does not grow with input size"
    return (f"Estimated time complexity: {big_o}.\nWhy: {why}.\n"
            "Honest note: this is a structural estimate from loop nesting and recursion, "
            "not a proof. Hidden costs inside called functions can change it.")


TEMPLATES = {
    "validate email": (
        "import re\n\ndef validate_email(email):\n"
        "    \"\"\"Return True when the address looks like a valid email.\"\"\"\n"
        "    pattern = r\"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$\"\n"
        "    return bool(re.match(pattern, email.strip()))",
        "function validateEmail(email) {\n"
        "  const pattern = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$/;\n"
        "  return pattern.test(email.trim());\n}"),
    "read csv": (
        "import csv\n\ndef read_csv(path):\n"
        "    \"\"\"Read a CSV file into a list of dictionaries.\"\"\"\n"
        "    with open(path, newline='', encoding='utf-8') as handle:\n"
        "        return list(csv.DictReader(handle))",
        "const fs = require('fs');\n\nfunction readCsv(path) {\n"
        "  const [header, ...rows] = fs.readFileSync(path, 'utf8').trim().split('\\n');\n"
        "  const keys = header.split(',');\n"
        "  return rows.map((row) => Object.fromEntries(row.split(',').map((v, i) => [keys[i], v])));\n}"),
    "retry": (
        "import time\n\ndef retry_with_backoff(fn, attempts=3, base_delay=0.5):\n"
        "    \"\"\"Call fn, retrying with exponential backoff on failure.\"\"\"\n"
        "    delay = base_delay\n"
        "    for attempt in range(attempts):\n"
        "        try:\n            return fn()\n"
        "        except Exception:\n"
        "            if attempt == attempts - 1:\n                raise\n"
        "            time.sleep(delay)\n            delay *= 2",
        "async function retryWithBackoff(fn, attempts = 3, baseDelay = 500) {\n"
        "  let delay = baseDelay;\n"
        "  for (let attempt = 0; attempt < attempts; attempt++) {\n"
        "    try { return await fn(); } catch (error) {\n"
        "      if (attempt === attempts - 1) throw error;\n"
        "      await new Promise((resolve) => setTimeout(resolve, delay));\n"
        "      delay *= 2;\n    }\n  }\n}"),
    "debounce": (
        "import threading\n\ndef debounce(fn, wait=0.3):\n"
        "    \"\"\"Return a version of fn that waits for a quiet period.\"\"\"\n"
        "    timer = None\n"
        "    def wrapped(*args, **kwargs):\n"
        "        nonlocal timer\n"
        "        if timer:\n            timer.cancel()\n"
        "        timer = threading.Timer(wait, fn, args, kwargs)\n"
        "        timer.start()\n"
        "    return wrapped",
        "function debounce(fn, wait = 300) {\n"
        "  let timer;\n"
        "  return (...args) => {\n"
        "    clearTimeout(timer);\n"
        "    timer = setTimeout(() => fn(...args), wait);\n  };\n}"),
    "fetch json": (
        "import json\nimport urllib.request\n\ndef fetch_json(url):\n"
        "    \"\"\"GET a URL and return the parsed JSON.\"\"\"\n"
        "    with urllib.request.urlopen(url, timeout=15) as response:\n"
        "        return json.loads(response.read().decode('utf-8'))",
        "async function fetchJson(url) {\n"
        "  const response = await fetch(url);\n"
        "  if (!response.ok) throw new Error(`Request failed: ${response.status}`);\n"
        "  return response.json();\n}"),
    "slugify": (
        "import re\n\ndef slugify(text):\n"
        "    \"\"\"Turn text into a URL friendly slug.\"\"\"\n"
        "    slug = re.sub(r'[^a-z0-9]+', '-', text.lower())\n"
        "    return slug.strip('-')",
        "function slugify(text) {\n"
        "  return text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');\n}"),
    "chunk": (
        "def chunk_list(items, size):\n"
        "    \"\"\"Split a list into chunks of at most size items.\"\"\"\n"
        "    if size <= 0:\n        raise ValueError('size must be positive')\n"
        "    return [items[i:i + size] for i in range(0, len(items), size)]",
        "function chunkList(items, size) {\n"
        "  if (size <= 0) throw new Error('size must be positive');\n"
        "  const chunks = [];\n"
        "  for (let i = 0; i < items.length; i += size) chunks.push(items.slice(i, i + size));\n"
        "  return chunks;\n}"),
    "palindrome": (
        "def is_palindrome(text):\n"
        "    cleaned = ''.join(ch.lower() for ch in text if ch.isalnum())\n"
        "    return cleaned == cleaned[::-1]",
        "function isPalindrome(text) {\n"
        "  const cleaned = text.toLowerCase().replace(/[^a-z0-9]/g, '');\n"
        "  return cleaned === [...cleaned].reverse().join('');\n}"),
    "flatten": (
        "def flatten(nested):\n"
        "    \"\"\"Flatten one level of nested lists.\"\"\"\n"
        "    return [item for group in nested for item in group]",
        "function flatten(nested) {\n  return nested.flat();\n}"),
    "duplicate": (
        "def remove_duplicates(items):\n"
        "    \"\"\"Remove duplicates, keeping first seen order.\"\"\"\n"
        "    seen = set()\n    result = []\n"
        "    for item in items:\n"
        "        if item not in seen:\n            seen.add(item)\n            result.append(item)\n"
        "    return result",
        "function removeDuplicates(items) {\n  return [...new Set(items)];\n}"),
    "fibonacci": (
        "def fibonacci(n):\n"
        "    a, b = 0, 1\n"
        "    for _ in range(n):\n        a, b = b, a + b\n"
        "    return a",
        "function fibonacci(n) {\n"
        "  let a = 0, b = 1;\n"
        "  for (let i = 0; i < n; i++) [a, b] = [b, a + b];\n"
        "  return a;\n}"),
    "count words": (
        "def count_words(text):\n"
        "    counts = {}\n"
        "    for word in text.lower().split():\n"
        "        counts[word] = counts.get(word, 0) + 1\n"
        "    return counts",
        "function countWords(text) {\n"
        "  const counts = {};\n"
        "  for (const word of text.toLowerCase().split(/\\s+/)) {\n"
        "    if (word) counts[word] = (counts[word] || 0) + 1;\n  }\n"
        "  return counts;\n}"),
}


def generate_code(request, language):
    lowered = request.lower()
    for key, (python_code, js_code) in TEMPLATES.items():
        if key in lowered or (key == "validate email" and "email" in lowered):
            code = js_code if language == "javascript" else python_code
            return (f"Here is a real {language} template for '{key}':\n\n{code}\n\n"
                    "Test it with your own inputs before shipping. Say 'remember my language is python' or 'remember my language is javascript' to switch language.")
    name = re.sub(r"[^a-z0-9]+", "_", lowered).strip("_")[:40] or "my_function"
    name = re.sub(r"^(write_a_function_to_|generate_|create_a_function_to_)", "", name)
    if language == "javascript":
        skeleton = (f"function {name}() {{\n  // TODO: validate inputs\n"
                    "  // TODO: do the main work\n  // TODO: return the result\n}")
    else:
        skeleton = (f"def {name}():\n    \"\"\"TODO: describe what this does.\"\"\"\n"
                    "    # TODO: validate inputs\n    # TODO: do the main work\n"
                    "    # TODO: return the result\n    raise NotImplementedError")
    return ("No built in template matches that yet, so here is an honest skeleton, "
            f"labelled as a skeleton, in {language}:\n\n{skeleton}\n\n"
            "Set GEMINI_API_KEY for a full generated version.")


def sample_value(name):
    lowered = name.lower()
    if "email" in lowered:
        return "'ada@example.com'"
    if any(word in lowered for word in ("age", "count", "num", "size", "n", "x", "y", "a", "b", "price", "total")):
        return "2"
    if any(word in lowered for word in ("items", "list", "values", "arr")):
        return "[1, 2, 3]"
    if any(word in lowered for word in ("name", "text", "title", "word")):
        return "'Ada'"
    return "'value'"


def generate_tests(signature, language):
    match = re.search(r"def\s+(\w+)\s*\(([^)]*)\)", signature)
    js_match = re.search(r"function\s+(\w+)\s*\(([^)]*)\)", signature)
    if match:
        name, raw_args = match.group(1), match.group(2)
    elif js_match:
        name, raw_args = js_match.group(1), js_match.group(2)
    else:
        return ("Paste a signature like: tests for: def add(a, b): "
                "and I will build the skeleton from it.")
    args = [a.strip().split("=")[0].split(":")[0].strip() for a in raw_args.split(",") if a.strip() and a.strip() != "self"]
    samples = ", ".join(sample_value(a) for a in args)
    if language == "javascript":
        return ("Jest skeleton (fill in the expected values):\n\n"
                f"describe('{name}', () => {{\n"
                f"  test('happy path', () => {{\n    expect({name}({samples})).toBe(/* expected */);\n  }});\n"
                f"  test('edge case: empty or zero input', () => {{\n    expect(() => {name}()).not.toThrow();\n  }});\n"
                f"  test('error case: bad input is handled', () => {{\n    expect(() => {name}(null)).toThrow();\n  }});\n}});")
    return ("Pytest skeleton (fill in the expected values):\n\n"
            f"import pytest\n\n\ndef test_{name}_happy_path():\n"
            f"    assert {name}({samples}) == ...  # expected result\n\n\n"
            f"def test_{name}_edge_case():\n"
            f"    # empty, zero, or boundary input\n    assert {name}({samples}) is not None\n\n\n"
            f"def test_{name}_error_case():\n"
            "    with pytest.raises((TypeError, ValueError)):\n"
            f"        {name}(None)")


def git_advice(text):
    """Return (command, explanation, risk, destructive) or None."""
    lowered = text.lower()
    branch = re.search(r"branch (?:called |named )?([\w\-/]+)", lowered)
    if re.search(r"force push|push.*force", lowered):
        return ("git push --force-with-lease",
                "Overwrites the remote branch with your local one. The lease variant refuses if someone else pushed in the meantime, which is safer than plain force.",
                "high", True)
    if re.search(r"reset.*hard|discard.*(last )?commit|undo.*commit.*(discard|throw|delete)", lowered):
        return ("git reset --hard HEAD~1",
                "Moves the branch back one commit and throws away those changes in your working tree. Uncommitted work is lost.",
                "high", True)
    if re.search(r"clean|delete untracked|remove untracked", lowered):
        return ("git clean -fd",
                "Deletes every untracked file and folder. Git cannot bring them back.",
                "high", True)
    if re.search(r"undo.*commit|undo last|uncommit", lowered):
        return ("git reset --soft HEAD~1",
                "Undoes the last commit but keeps all its changes staged, ready to commit again.",
                "low", False)
    if re.search(r"discard changes|throw away changes|revert file", lowered):
        return ("git checkout -- <file>",
                "Throws away uncommitted changes in that file. Replace <file> with the real path.",
                "high", True)
    if re.search(r"new branch|create.*branch", lowered):
        name = branch.group(1) if branch and branch.group(1) not in ("new",) else "feature/my-change"
        return (f"git checkout -b {name}",
                f"Creates a new branch named {name} and switches to it.",
                "low", False)
    if re.search(r"switch|checkout branch|go to branch", lowered):
        name = branch.group(1) if branch else "main"
        return (f"git checkout {name}", f"Switches your working tree to the {name} branch.", "low", False)
    if re.search(r"what changed|see changes|diff", lowered):
        return ("git diff", "Shows unstaged changes line by line. Add --staged to see staged changes.", "low", False)
    if re.search(r"status|where am i", lowered):
        return ("git status", "Shows the branch, staged, unstaged, and untracked files.", "low", False)
    if re.search(r"stage|add all", lowered):
        return ("git add .", "Stages every change in the current folder for the next commit.", "low", False)
    if re.search(r"commit", lowered):
        return ('git commit -m "describe the change"',
                "Commits staged changes with your message. Stage first with git add.", "low", False)
    if re.search(r"amend", lowered):
        return ("git commit --amend", "Rewrites the last commit, for example to fix its message or add a forgotten file.", "medium", False)
    if re.search(r"unstage", lowered):
        return ("git reset HEAD <file>", "Removes a file from staging but keeps its changes.", "low", False)
    if re.search(r"stash", lowered):
        return ("git stash", "Shelves uncommitted changes so the tree is clean. git stash pop brings them back.", "low", False)
    if re.search(r"pull|get latest|update from remote", lowered):
        return ("git pull", "Fetches and merges the latest changes from the remote branch.", "low", False)
    if re.search(r"push", lowered):
        return ("git push", "Uploads your local commits to the remote branch.", "low", False)
    if re.search(r"log|history|recent commits", lowered):
        return ("git log --oneline -10", "Shows the last ten commits, one line each.", "low", False)
    if re.search(r"revert", lowered):
        return ("git revert HEAD", "Creates a new commit that undoes the last one. History stays intact, so it is safe on shared branches.", "low", False)
    if re.search(r"clone", lowered):
        return ("git clone <repo-url>", "Downloads a repository. Replace <repo-url> with the real address.", "low", False)
    return None


REGEX_LIBRARY = {
    "email": (r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$",
              "letters/digits and ._%+- , then @, then a domain, a dot, and a 2+ letter ending",
              ["ada@example.com", "first.last+tag@sub.domain.co"], ["not-an-email", "ada@.com"]),
    "phone": (r"^\+?[0-9\s\-()]{7,20}$",
              "optional +, then 7 to 20 digits, spaces, dashes, or brackets",
              ["+1 555-010-2233", "555 010 2233"], ["call me", "12"]),
    "date": (r"^\d{4}-\d{2}-\d{2}$",
             "ISO date: 4 digit year, dash, 2 digit month, dash, 2 digit day",
             ["2026-12-21"], ["21-12-2026", "2026/12/21"]),
    "hex color": (r"^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$",
                  "# followed by 3 or 6 hex digits",
                  ["#FF7A1A", "#fff"], ["FF7A1A", "#GGGGGG"]),
    "uuid": (r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$",
             "five hex groups of 8, 4, 4, 4, and 12 separated by dashes",
             ["550e8400-e29b-41d4-a716-446655440000"], ["550e8400e29b", "not-a-uuid"]),
    "url": (r"^https?://[^\s/$.?#].[^\s]*$",
            "http or https, then ://, then non-space characters",
            ["https://example.com/page"], ["example.com", "ftp://x"]),
    "ipv4": (r"^(?:\d{1,3}\.){3}\d{1,3}$",
             "four groups of 1 to 3 digits separated by dots (range not checked)",
             ["192.168.1.1"], ["192.168.1", "a.b.c.d"]),
    "zip code": (r"^\d{5}(?:-\d{4})?$",
                 "5 digits, optionally a dash and 4 more",
                 ["90210", "90210-1234"], ["8028", "0802a"]),
    "username": (r"^[A-Za-z0-9_]{3,20}$",
                 "3 to 20 letters, digits, or underscores",
                 ["aryan_09"], ["ab", "has space"]),
    "slug": (r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
             "lowercase words joined by single dashes",
             ["forge-pilot-agent"], ["Forge Pilot", "-bad-"]),
}


def regex_help(text):
    lowered = text.lower()
    for name, (pattern, plain, good, bad) in REGEX_LIBRARY.items():
        if name in lowered or (name == "hex color" and "hex" in lowered) or (name == "zip code" and "zip" in lowered):
            compiled = re.compile(pattern)
            good_results = [(item, bool(compiled.match(item))) for item in good]
            bad_results = [(item, bool(compiled.match(item))) for item in bad]
            verified = all(ok for _, ok in good_results) and not any(ok for _, ok in bad_results)
            out = [f"Regex for {name}: {pattern}", f"In plain words: {plain}.",
                   "Verified by actually running it:"]
            out += [f"  matches: {item} -> {ok}" for item, ok in good_results]
            out += [f"  rejects: {item} -> {not ok}" for item, ok in bad_results]
            out.append(f"Verified: {verified}.")
            return "\n".join(out)
    return ("I know regexes for: " + ", ".join(REGEX_LIBRARY) +
            ". Try: regex for email. Or: explain regex ^\\d{4}$")


def explain_regex(pattern):
    tokens = [
        (r"\^", "^ anchors the match to the start"),
        (r"\$", "$ anchors the match to the end"),
        (r"\\d", "\\d is any digit"),
        (r"\\w", "\\w is any letter, digit, or underscore"),
        (r"\\s", "\\s is any whitespace"),
        (r"\.", ". is any single character"),
        (r"\*", "* means zero or more of the thing before it"),
        (r"\+", "+ means one or more of the thing before it"),
        (r"\?", "? means optional, zero or one"),
        (r"\{\d+(,\d*)?\}", "{n,m} means repeat between n and m times"),
        (r"\[.*?\]", "[...] is a set of allowed characters"),
        (r"\(.*?\)", "(...) groups part of the pattern"),
        (r"\|", "| means or"),
    ]
    found = [plain for token, plain in tokens if re.search(token, pattern)]
    if not found:
        return f"Pattern: {pattern}\nNo common tokens I recognise. It likely matches literal text."
    return f"Pattern: {pattern}\n" + "\n".join(f"  {line}" for line in found)


def make_approval(state, now, action, command, risk, consequence):
    approval = {
        "id": _next_id(state), "action": action, "command": command,
        "risk": risk, "consequence": consequence, "status": "pending",
        "expires": (now + timedelta(hours=48)).isoformat(),
    }
    state["approvals"].append(approval)
    return approval


def briefing(state, now):
    today = now.date().isoformat()
    due = [r for r in state["reminders"] if not r["done"] and r["due"] <= today]
    upcoming = [r for r in state["reminders"] if not r["done"] and r["due"] > today]
    open_followups = [f for f in state["followups"] if f["status"] == "open"]
    pending = [a for a in state["approvals"] if a["status"] == "pending"]
    lines = ["Daily briefing", f"Reminders due: {len(due)}"]
    lines += [f"  {r['id']}. {r['text']} (due {r['due']})" for r in due]
    lines.append(f"Reminders upcoming: {len(upcoming)}")
    lines.append(f"Open follow ups: {len(open_followups)}")
    lines += [f"  {f['id']}. {f['text']}" for f in open_followups]
    lines.append(f"Approvals waiting: {len(pending)}")
    lines.append(f"Code reviews run so far: {state['stats'].get('reviews', 0)}")
    language = state["preferences"].get("language")
    if language:
        lines.append(f"Preferred language: {language}")
    return "\n".join(lines)


def gemini_answer(question, preferences):
    """Return (mode, text). Demo mode never invents an answer."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return "demo", None
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = (
        "You are ForgePilot, a coding helper built by Aryanmouli Cherupalli. "
        "Answer coding questions in plain words with short real code when it "
        "helps, never invent APIs, and say clearly when you are unsure. "
        f"Preferences: {json.dumps(preferences)}\n\nUser: {question}"
    )
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode())
        return "live", payload["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return "demo", None


def handle(state, command, now=None, gemini_text=None, mode=None):
    now = now or datetime.now()
    text = command.strip()
    lowered = text.lower()
    for approval in state["approvals"]:
        if approval["status"] == "pending" and datetime.fromisoformat(approval["expires"]) < now:
            approval["status"] = "expired"

    def result(tool, reply, verified=True, plan=None, result_mode=None):
        return {
            "state": state, "tool": tool, "reply": reply,
            "verified": verified, "plan": plan or f"Use {tool}",
            "mode": result_mode or mode or ("live" if os.environ.get("GEMINI_API_KEY") else "demo"),
        }

    if not text or lowered in ("help", "commands", "?"):
        return result("help", HELP_TEXT)

    match = re.match(r"(approve|reject|snooze)\s+(\d+)$", lowered)
    if match:
        approval = next((a for a in state["approvals"] if a["id"] == int(match.group(2))), None)
        if not approval or approval["status"] != "pending":
            return result("approval_inbox", "That request is not waiting anymore (it may have expired after 48 hours).", verified=False)
        if match.group(1) == "reject":
            approval["status"] = "rejected"
            return result("approval_inbox",
                          f"Rejected request {approval['id']}. Nothing was run and nothing changed. Verified.",
                          verified=approval["status"] == "rejected")
        if match.group(1) == "snooze":
            approval["expires"] = (now + timedelta(hours=48)).isoformat()
            return result("approval_inbox",
                          f"Snoozed request {approval['id']} for 48 more hours. Verified.",
                          verified=approval["status"] == "pending")
        approval["status"] = "approved"
        return result("approval_inbox",
                      f"Approved request {approval['id']}. Here is the command, shown only now:\n"
                      f"  {approval['command']}\n"
                      "Warning: ForgePilot never runs commands for you. Read it once more, "
                      "then run it yourself only if you still want to. Verified: approval recorded.",
                      verified=approval["status"] == "approved")
    match = re.match(r"edit\s+(\d+)\s+(.+)", text, re.IGNORECASE | re.DOTALL)
    if match:
        approval = next((a for a in state["approvals"] if a["id"] == int(match.group(1))), None)
        if not approval or approval["status"] != "pending":
            return result("approval_inbox", "That request is not waiting anymore.", verified=False)
        approval["command"] = match.group(2).strip()
        approval["consequence"] = "Edited by you. Approving reveals exactly the edited command, still never executed by ForgePilot."
        return result("approval_inbox",
                      f"Edited request {approval['id']}. It stays in the inbox until you approve or reject it. Verified.",
                      verified=approval["command"] == match.group(2).strip())
    if lowered in ("approvals", "approval inbox", "inbox"):
        pending = [a for a in state["approvals"] if a["status"] == "pending"]
        if not pending:
            return result("approval_inbox", "Approval inbox is empty. Nothing needs your yes.")
        rows = "\n".join(
            f"  Request {a['id']} [{a['risk']} risk] {a['consequence']} "
            f"Expires {fmt(datetime.fromisoformat(a['expires']))}. "
            f"Say approve {a['id']}, edit {a['id']} <safer command>, reject {a['id']}, or snooze {a['id']}."
            for a in pending)
        return result("approval_inbox",
                      "Waiting for your yes (commands stay hidden until approved):\n" + rows)

    if lowered in ("preferences", "memory", "what do you remember"):
        if not state["preferences"]:
            return result("memory", "No preferences saved yet. Try: remember my language is javascript")
        rows = "\n".join(f"  {k}: {v}" for k, v in sorted(state["preferences"].items()))
        return result("memory", "Saved preferences:\n" + rows)
    if lowered in ("forget everything", "forget preferences", "clear memory"):
        state["preferences"] = {}
        return result("memory", "Preferences cleared. Verified: memory is empty.",
                      verified=state["preferences"] == {})
    match = re.match(r"remember (?:that )?(?:my )?(.+?) is (.+)", text, re.IGNORECASE)
    if match:
        key = match.group(1).strip().lower().replace("preferred ", "")
        value = match.group(2).strip().strip(".")
        if key in ("language", "programming language"):
            key = "language"
            value = {"js": "javascript", "py": "python"}.get(value.lower(), value.lower())
        state["preferences"][key] = value
        return result("memory", f"Saved: {key} is {value}. Verified in memory.",
                      verified=state["preferences"].get(key) == value)

    if lowered in ("reminders", "list reminders"):
        open_items = [r for r in state["reminders"] if not r["done"]]
        if not open_items:
            return result("reminders", "No open reminders.")
        rows = "\n".join(f"  {r['id']}. {r['text']} (due {r['due']})" for r in open_items)
        return result("reminders", "Open reminders:\n" + rows)
    match = re.match(r"(?:done|complete) reminder\s+(\d+)$", lowered)
    if match:
        item = next((r for r in state["reminders"] if r["id"] == int(match.group(1))), None)
        if not item or item["done"]:
            return result("reminders", "No open reminder with that number.", verified=False)
        item["done"] = True
        remaining = sum(1 for r in state["reminders"] if not r["done"])
        return result("reminders",
                      f"Done: {item['text']}. Verified: {remaining} open reminder(s) left.",
                      verified=item["done"])
    match = re.match(r"remind me\s+(.+)", text, re.IGNORECASE)
    if match:
        body = match.group(1).strip()
        due = now.date()
        in_days = re.search(r"\bin\s+(\d+)\s+days?\b", body.lower())
        if in_days:
            due = due + timedelta(days=int(in_days.group(1)))
            body = re.sub(r"\bin\s+\d+\s+days?\b", "", body, flags=re.I)
        elif "tomorrow" in body.lower():
            due = due + timedelta(days=1)
            body = re.sub(r"\btomorrow\b", "", body, flags=re.I)
        elif "next week" in body.lower():
            due = due + timedelta(days=7)
            body = re.sub(r"\bnext week\b", "", body, flags=re.I)
        else:
            for name, index in WEEKDAYS.items():
                if re.search(rf"\b{name}\b", body.lower()):
                    ahead = (index - now.weekday()) % 7 or 7
                    due = due + timedelta(days=ahead)
                    body = re.sub(rf"\b{name}\b", "", body, flags=re.I)
                    break
        title = re.sub(r"\s+", " ", body).strip(" .")
        title = re.sub(r"^to\s+", "", title)
        if not title:
            return result("reminders", "Tell me what to remind you about, for example: remind me tomorrow to review the pull request", verified=False)
        item = {"id": _next_id(state), "text": title, "due": due.isoformat(), "done": False}
        state["reminders"].append(item)
        verified = any(r["id"] == item["id"] for r in state["reminders"])
        return result("reminders",
                      f"Reminder {item['id']} saved: {title} (due {item['due']}). Verified in your reminders.",
                      verified=verified)

    if lowered in ("follow ups", "followups", "open threads"):
        open_items = [f for f in state["followups"] if f["status"] == "open"]
        if not open_items:
            return result("followups", "No open follow ups. Every thread is closed.")
        rows = "\n".join(f"  {f['id']}. {f['text']}" for f in open_items)
        return result("followups", "Open follow ups:\n" + rows)
    match = re.match(r"(?:resolve|close) follow ?up\s+(.+)", text, re.IGNORECASE)
    if match:
        query = match.group(1).strip()
        for item in state["followups"]:
            if item["status"] == "open" and (query == str(item["id"]) or query.lower() in item["text"].lower()):
                item["status"] = "closed"
                remaining = sum(1 for f in state["followups"] if f["status"] == "open")
                return result("followups",
                              f"Resolved follow up: {item['text']}. Verified: {remaining} still open.",
                              verified=item["status"] == "closed")
        return result("followups", "No open follow up matches that.", verified=False)
    match = re.match(r"follow up (?:on |with )?(.+)", text, re.IGNORECASE)
    if match:
        item = {"id": _next_id(state), "text": match.group(1).strip(), "status": "open"}
        state["followups"].append(item)
        return result("followups",
                      f"Tracking follow up {item['id']}: {item['text']}. It stays open until you resolve it. Verified.",
                      verified=any(f["id"] == item["id"] for f in state["followups"]))

    if lowered in ("briefing", "daily briefing", "morning briefing"):
        return result("briefing", briefing(state, now))

    match = re.match(r"explain(?: code)?\s*:\s*(.*)", text, re.IGNORECASE | re.DOTALL)
    if match and match.group(1).strip():
        state["stats"]["explains"] = state["stats"].get("explains", 0) + 1
        return result("explain", explain_code(match.group(1)),
                      plan="Detect language, map structure, summarise plainly")
    match = re.match(r"review(?: code)?\s*:\s*(.*)", text, re.IGNORECASE | re.DOTALL)
    if match and match.group(1).strip():
        reply, _count = review_code(match.group(1))
        state["stats"]["reviews"] = state["stats"].get("reviews", 0) + 1
        return result("review", reply,
                      plan="Scan line by line, redact secrets, score, recount")
    match = re.match(r"complexity(?: of)?\s*:\s*(.*)", text, re.IGNORECASE | re.DOTALL)
    if match and match.group(1).strip():
        return result("complexity", complexity(match.group(1)),
                      plan="Measure loop nesting and recursion, estimate Big O")
    match = re.match(r"(?:tests? for|write tests for)\s*:\s*(.*)", text, re.IGNORECASE | re.DOTALL)
    if match and match.group(1).strip():
        return result("tests", generate_tests(match.group(1), preferred_language(state)),
                      plan="Read the signature, build happy, edge, and error cases")
    match = re.match(r"debug\s*:\s*(.*)", text, re.IGNORECASE | re.DOTALL)
    if match and match.group(1).strip():
        return result("debug", debug_error(match.group(1)),
                      plan="Match the error, explain plainly, give fix steps")
    if "traceback" in lowered or re.search(r"\b\w+(Error|Exception)\b\s*:", text):
        return result("debug", debug_error(text),
                      plan="Match the error, explain plainly, give fix steps")

    match = re.match(r"explain regex\s+(.+)", text, re.IGNORECASE | re.DOTALL)
    if match:
        return result("regex", explain_regex(match.group(1).strip()))
    if lowered.startswith("regex"):
        return result("regex", regex_help(text),
                      plan="Look up the pattern, run it on examples to verify")

    if lowered.startswith("git") or re.search(
            r"\b(undo last commit|new branch|force push|what changed)\b", lowered):
        advice = git_advice(text)
        if advice is None:
            return result("git",
                          "I know these git moves: undo last commit keep changes, create new branch, "
                          "see what changed, status, stage all, commit, stash, pull, push, log, revert, "
                          "amend, unstage, force push. I never run git for you; I show the exact command.",
                          verified=False)
        command_text, explanation, risk, destructive = advice
        if destructive:
            approval = make_approval(
                state, now, "destructive_git", command_text, risk,
                f"A destructive git move was requested. {explanation} "
                "The command stays hidden until you approve, and ForgePilot still never runs it.")
            return result("approval_inbox",
                          f"That git move is destructive, so it went to the approval inbox as request "
                          f"{approval['id']} [{risk} risk]. {explanation} "
                          f"Say approve {approval['id']} to reveal the command, or reject {approval['id']}.",
                          verified=any(a["id"] == approval["id"] and a["status"] == "pending"
                                       for a in state["approvals"]),
                          plan="Classify risk, gate destructive git behind approval")
        return result("git",
                      f"Run this yourself:\n  {command_text}\n{explanation} "
                      f"Risk: {risk}. ForgePilot never runs git for you.",
                      plan="Map plain words to the exact git command, explain, label risk")

    match = re.match(r"(?:run|execute)(?: shell)?(?: command)?\s*[: ]\s*(.+)", text, re.IGNORECASE | re.DOTALL)
    delete_match = re.match(r"delete (?:the )?(?:file|folder|files)\s+(.+)", text, re.IGNORECASE)
    if match or delete_match:
        command_text = (match.group(1).strip() if match else f"rm -rf {delete_match.group(1).strip()}")
        approval = make_approval(
            state, now, "shell", command_text, "high",
            "A shell or delete action was requested. Approving only reveals the command text "
            "with a warning; ForgePilot never executes it and never deletes files.")
        return result("approval_inbox",
                      f"That needs your yes first. Request {approval['id']} is in the approval inbox "
                      f"[high risk]. Say approve {approval['id']} to reveal the command, "
                      f"edit {approval['id']} <safer command>, or reject {approval['id']}.",
                      verified=any(a["id"] == approval["id"] for a in state["approvals"]))

    if re.match(r"(write|generate|create|make)\b", lowered) and re.search(
            r"\b(function|code|script|helper)\b", lowered):
        state["stats"]["generated"] = state["stats"].get("generated", 0) + 1
        return result("generate", generate_code(text, preferred_language(state)),
                      plan="Match a real template in your preferred language, or label a skeleton")

    if gemini_text:
        return result("gemini", gemini_text, result_mode="live")
    if mode is None:
        found_mode, found_text = gemini_answer(text, state["preferences"])
        if found_text:
            return result("gemini", found_text, result_mode="live")
        mode = found_mode
    return result(
        "demo",
        "Offline demo mode: no working Gemini key is available, so I will not invent an "
        "answer to that. Every local coding tool still works. Try help, explain: <code>, "
        "review: <code>, or regex for email. Set GEMINI_API_KEY for live answers.",
        result_mode="demo",
    )


def load_state(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle_file:
            state = json.load(handle_file)
        blank = blank_state()
        for key, value in blank.items():
            state.setdefault(key, value)
        return state
    return blank_state()


def save_state(path, state):
    with open(path, "w", encoding="utf-8") as handle_file:
        json.dump(state, handle_file, indent=2)
