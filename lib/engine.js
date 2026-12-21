// ForgePilot Agent engine (mobile and web).
// Author: Aryanmouli Cherupalli. A Jarvis like coding helper: plain
// language commands in, a clear plan, real local tools (explain, review,
// debug, complexity, generate, tests, git, regex), verified against
// stored state before anything counts as done. ForgePilot never executes
// shell commands, never deletes files, and never runs git for you.
// Risky requests go to an approval inbox; approving only reveals the
// command text with a warning. Gemini governs general coding questions
// when a key is present; otherwise clearly labelled offline demo mode.

const HELP_TEXT = `ForgePilot commands (plain words work, paste code after a colon):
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
  briefing | help`;

const WEEKDAYS = { monday: 0, tuesday: 1, wednesday: 2, thursday: 3, friday: 4, saturday: 5, sunday: 6 };

function blankState() {
  return {
    preferences: {},
    approvals: [],
    reminders: [],
    followups: [],
    stats: { reviews: 0, explains: 0, generated: 0 },
    nextId: 1,
  };
}

function nextId(state) {
  const value = state.nextId;
  state.nextId += 1;
  return value;
}

function preferredLanguage(state) {
  const raw = String(state.preferences.language || 'python').toLowerCase();
  return ['js', 'javascript', 'node', 'typescript', 'ts'].includes(raw) ? 'javascript' : 'python';
}

function detectLanguage(code) {
  const count = (re) => (code.match(re) || []).length;
  const scores = {
    python: count(/^\s*(def |import |from \w+ import|print\(|elif |None|True|False)/gm),
    javascript: count(/\b(const|let|var|function|console\.log|=>|require\()/g),
    java: count(/\b(public|private|static|void|System\.out|class \w+ \{)/g),
    'c++': count(/(#include|std::|cout)/g),
    go: count(/\b(func |package |fmt\.)/g),
    rust: count(/\b(fn |let mut|println!)/g),
    php: code.toLowerCase().includes('<?php') ? 2 : 0,
    sql: count(/\b(SELECT|FROM|WHERE|INSERT INTO)\b/g),
  };
  let best = 'unknown';
  let bestScore = 0;
  for (const [name, score] of Object.entries(scores)) {
    if (score > bestScore) { best = name; bestScore = score; }
  }
  return best;
}

function allMatches(code, re) {
  return [...code.matchAll(re)].map((m) => m[1]);
}

function explainCode(code) {
  const clean = code.replace(/^\n+|\n+$/g, '');
  const lines = clean.split('\n');
  const language = detectLanguage(clean);
  const functions = [
    ...allMatches(clean, /^\s*def\s+(\w+)\s*\(/gm),
    ...allMatches(clean, /function\s+(\w+)\s*\(/g),
    ...allMatches(clean, /^\s*(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(/gm),
  ];
  const classes = allMatches(clean, /^\s*class\s+(\w+)/gm);
  const loops = (clean.match(/(^|[;{])\s*(for|while)\b/gm) || []).length;
  const conditionals = (clean.match(/\b(if|elif|else if|switch)\b/g) || []).length;
  const imports = [
    ...allMatches(clean, /^\s*(?:import|from)\s+([\w.]+)/gm),
    ...allMatches(clean, /require\(['"]([^'"]+)['"]\)/g),
  ];
  const returns = (clean.match(/\breturn\b/g) || []).length;
  const comments = (clean.match(/^\s*(#|\/\/|\/\*)/gm) || []).length;
  const parts = [];
  if (functions.length) parts.push(`defines ${functions.length} function(s)`);
  if (classes.length) parts.push(`defines ${classes.length} class(es)`);
  if (loops) parts.push(`repeats work with ${loops} loop(s)`);
  if (conditionals) parts.push(`branches on ${conditionals} condition(s)`);
  if (returns) parts.push('hands a value back to its caller');
  return [
    `Language looks like: ${language} (structural analysis, offline).`,
    `Size: ${lines.length} lines, ${comments} comment lines.`,
    `Functions: ${functions.length ? functions.join(', ') : 'none found'}`,
    `Classes: ${classes.length ? classes.join(', ') : 'none found'}`,
    `Loops: ${loops}. Conditionals: ${conditionals}. Return statements: ${returns}.`,
    `Imports: ${imports.length ? imports.join(', ') : 'none found'}`,
    `In plain words, this snippet ${parts.length ? parts.join(', ') : 'runs top to bottom with no functions or loops'}.`,
    'Note: this is honest structural analysis, not a full semantic read. Paste it to Gemini with a key set for a deeper walkthrough.',
  ].join('\n');
}

const SECRET_RE = /\b(api[_-]?key|password|passwd|secret|token|private[_-]?key)\b\s*[:=]\s*['"][^'"]{4,}['"]/i;

function reviewCode(code) {
  const lines = code.replace(/^\n+|\n+$/g, '').split('\n');
  const findings = [];
  const add = (severity, number, message) => findings.push([severity, number, message]);
  const imported = {};
  lines.forEach((line, index) => {
    const i = index + 1;
    const stripped = line.trim();
    if (SECRET_RE.test(line)) add('critical', i, 'hardcoded secret value (redacted, never echoed). Move it to an environment variable and rotate it.');
    if (/\beval\s*\(/.test(line) || /\bexec\s*\(/.test(line)) add('high', i, 'eval/exec runs arbitrary text as code. Replace with a safe parser or explicit logic.');
    if (line.includes('shell=True') || line.includes('os.system(')) add('high', i, 'shell command execution. Prefer subprocess with an argument list and no shell.');
    if (/^except\s*:/.test(stripped)) add('medium', i, 'bare except swallows every error, including real bugs. Catch a specific exception.');
    if (/def\s+\w+\([^)]*=\s*(\[\]|\{\})/.test(line)) add('medium', i, 'mutable default argument is shared between calls. Use None and create it inside.');
    if (/(==|!=)\s*None\b/.test(line)) add('low', i, "compare with None using 'is' / 'is not', not == / !=.");
    if (/\bprint\s*\(/.test(line) || line.includes('console.log(')) add('low', i, 'print/debug output left in. Use logging, or remove before shipping.');
    if (/\b(TODO|FIXME|XXX)\b/.test(line)) add('low', i, 'TODO/FIXME marker still open.');
    if (line.length > 100) add('low', i, `very long line (${line.length} characters). Split it for readability.`);
    if (/\bopen\s*\(/.test(line) && !line.includes('with ')) add('low', i, "file opened without a with block may leak a handle. Use 'with open(...) as f:'.");
    let match = line.match(/^\s*import\s+([\w.]+)/);
    if (match) imported[match[1].split('.')[0]] = i;
    match = line.match(/^\s*from\s+[\w.]+\s+import\s+(.+)/);
    if (match) match[1].split(',').forEach((name) => { imported[name.trim().split(' as ').pop()] = i; });
  });
  if (/^\s*try\s*:/m.test(code) && !/^\s*except\b/m.test(code)) {
    add('medium', 1, 'try block with no except: error handling looks unfinished.');
  }
  for (const [name, number] of Object.entries(imported)) {
    const uses = (code.match(new RegExp(`\\b${name}\\b`, 'g')) || []).length;
    if (uses <= 1) add('low', number, `import '${name}' looks unused.`);
  }
  findings.sort((a, b) => a[1] - b[1]);
  const weights = { critical: 25, high: 15, medium: 8, low: 3 };
  const score = Math.max(0, 100 - findings.reduce((sum, [s]) => sum + weights[s], 0));
  const counts = { critical: 0, high: 0, medium: 0, low: 0 };
  findings.forEach(([s]) => { counts[s] += 1; });
  const recount = counts.critical + counts.high + counts.medium + counts.low;
  const out = [`Review complete. Score: ${score}/100. Findings: ${findings.length} (critical ${counts.critical}, high ${counts.high}, medium ${counts.medium}, low ${counts.low}).`];
  if (!findings.length) out.push('No issues found by the local checks. That is a good sign, not a guarantee.');
  findings.forEach(([severity, number, message]) => out.push(`  line ${number} [${severity}] ${message}`));
  out.push(`Verified by recount: ${recount} findings in the severity buckets.`);
  return out.join('\n');
}

const ERROR_GUIDE = [
  ['TypeError', /TypeError|is not a function|Cannot read propert|not callable|unsupported operand/,
    'A value is being used as the wrong type, for example calling something that is not a function, or adding text to a number.',
    ['Print or log the value and its type right before the failing line.',
     'Check the function actually returns what you think it returns.',
     'Guard against None/undefined before using the value.']],
  ['KeyError', /KeyError/,
    'Code asked a dictionary for a key that is not in it.',
    ['Print the dictionary keys before the lookup.',
     'Use .get(key, default) when the key may be missing.',
     'Check spelling and case of the key name.']],
  ['IndexError / list index out of range', /IndexError|out of bounds|out of range/,
    'Code asked for a position past the end of a list or string.',
    ['Check the length before indexing.',
     'Remember indexes start at 0, so the last valid index is len minus 1.',
     'Loop over the items directly instead of by index when you can.']],
  ['ModuleNotFoundError', /ModuleNotFoundError|No module named|Cannot find module/,
    'The import name cannot be found in the current environment.',
    ['Install the package, or check you are in the right virtual environment.',
     'Check the spelling of the import name.',
     'Make sure the file is not shadowed by a local file with the same name.']],
  ['SyntaxError', /SyntaxError|unexpected token|IndentationError/,
    'The parser could not read the code at all, usually a missing bracket, quote, colon, or bad indentation.',
    ['Look at the line named, and the line just above it.',
     'Count opening and closing brackets and quotes.',
     'In Python, check indentation is consistent spaces.']],
  ['NullPointerException', /NullPointerException/,
    'Java code used an object reference that is null.',
    ['Find which variable on that line can be null and log it.',
     'Initialize it, or add a null check before use.',
     'Trace back to where it should have been assigned.']],
  ['NameError / ReferenceError', /NameError|ReferenceError|is not defined/,
    'A name is used before it is defined, or it is spelled differently from its definition.',
    ['Check spelling and case against the definition.',
     'Make sure the definition runs before this line.',
     'Check the variable is in scope where you use it.']],
  ['ZeroDivisionError', /ZeroDivisionError|division by zero/,
    'Code divided by zero.',
    ['Check the divisor before dividing.',
     'Decide what should happen when the divisor is zero, and handle it.']],
  ['ValueError', /ValueError|invalid literal/,
    "A value has the right type but an unusable content, for example int('abc').",
    ['Print the exact value being converted.',
     'Validate or clean the input before converting.',
     'Wrap the conversion in try/except with a clear message.']],
  ['AttributeError', /AttributeError|has no attribute/,
    'Code asked an object for a method or field it does not have.',
    ['Print type(obj) to see what you actually have.',
     'Check the method name spelling against the docs.',
     'Make sure an earlier call did not return None.']],
  ['FileNotFoundError', /FileNotFoundError|ENOENT|No such file/,
    'The file path does not exist from where the program is running.',
    ['Print the absolute path being opened.',
     'Check the working directory the program starts in.',
     'Create the folder first if the program writes the file.']],
  ['Connection / timeout', /ConnectionError|ECONNREFUSED|timed out|TimeoutError/,
    'A network call could not reach its target in time.',
    ['Check the host and port, and that the service is running.',
     'Retry with backoff for temporary failures.',
     'Log the exact URL being called, without any secret.']],
];

function debugError(text) {
  for (const [name, pattern, plain, steps] of ERROR_GUIDE) {
    if (pattern.test(text)) {
      const out = [`This looks like: ${name}.`, `In plain words: ${plain}`, 'Fix steps:'];
      steps.forEach((step, i) => out.push(`  ${i + 1}. ${step}`));
      out.push('Matched from the error text you pasted. If the failing line is different, paste the full traceback.');
      return out.join('\n');
    }
  }
  return [
    'I do not recognise this error, so I will not invent a cause. General steps:',
    '  1. Read the last line of the traceback first; it names the error type.',
    '  2. Go to the file and line it names and print the values involved.',
    '  3. Shrink it to the smallest example that still fails.',
    '  4. Paste the full traceback here, or set GEMINI_API_KEY for a live read.',
  ].join('\n');
}

function complexity(code) {
  const lines = code.replace(/^\n+|\n+$/g, '').split('\n');
  const loopDepths = [];
  let braceDepth = 0;
  for (const line of lines) {
    const stripped = line.trim();
    const indent = line.trim() ? line.length - line.trimStart().length : 0;
    if (/^(for|while)\b/.test(stripped)) loopDepths.push(Math.max(Math.floor(indent / 4), braceDepth));
    braceDepth += (line.match(/\{/g) || []).length - (line.match(/\}/g) || []).length;
  }
  let nesting = 0;
  if (loopDepths.length) nesting = Math.max(...loopDepths) - Math.min(...loopDepths) + 1;
  else if (/\b(for|while)\b/.test(code)) nesting = 1;
  const functions = [
    ...allMatches(code, /^\s*def\s+(\w+)\s*\(/gm),
    ...allMatches(code, /function\s+(\w+)\s*\(/g),
  ];
  let selfCalls = 0;
  for (const name of functions) {
    const calls = (code.match(new RegExp(`\\b${name}\\s*\\(`, 'g')) || []).length;
    if (calls > 1) selfCalls = Math.max(selfCalls, calls - 1);
  }
  let bigO;
  let why;
  if (selfCalls >= 2) { bigO = 'O(2^n)'; why = 'the function calls itself more than once, so the work roughly doubles each level'; }
  else if (nesting >= 3) { bigO = `O(n^${nesting})`; why = `${nesting} loops are nested inside each other, so the inner work repeats for every outer step`; }
  else if (nesting === 2) { bigO = 'O(n^2)'; why = 'a loop runs inside another loop, so n items each trigger up to n more steps'; }
  else if (/\b(sorted|\.sort)\s*\(/.test(code) && nesting <= 1) { bigO = 'O(n log n)'; why = 'sorting dominates the work'; }
  else if (/\bmid\b/.test(code) && nesting === 1) { bigO = 'O(log n)'; why = 'each step halves the search space, like binary search'; }
  else if (nesting === 1) { bigO = 'O(n)'; why = 'one loop touches each item once'; }
  else if (selfCalls === 1) { bigO = 'O(n)'; why = 'the function calls itself once per step, one level per item'; }
  else { bigO = 'O(1)'; why = 'no loops or recursion found, so the work does not grow with input size'; }
  return `Estimated time complexity: ${bigO}.\nWhy: ${why}.\nHonest note: this is a structural estimate from loop nesting and recursion, not a proof. Hidden costs inside called functions can change it.`;
}

const TEMPLATES = {
  'validate email': [
    "import re\n\ndef validate_email(email):\n    \"\"\"Return True when the address looks like a valid email.\"\"\"\n    pattern = r\"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$\"\n    return bool(re.match(pattern, email.strip()))",
    'function validateEmail(email) {\n  const pattern = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$/;\n  return pattern.test(email.trim());\n}',
  ],
  'read csv': [
    "import csv\n\ndef read_csv(path):\n    \"\"\"Read a CSV file into a list of dictionaries.\"\"\"\n    with open(path, newline='', encoding='utf-8') as handle:\n        return list(csv.DictReader(handle))",
    "const fs = require('fs');\n\nfunction readCsv(path) {\n  const [header, ...rows] = fs.readFileSync(path, 'utf8').trim().split('\\n');\n  const keys = header.split(',');\n  return rows.map((row) => Object.fromEntries(row.split(',').map((v, i) => [keys[i], v])));\n}",
  ],
  retry: [
    "import time\n\ndef retry_with_backoff(fn, attempts=3, base_delay=0.5):\n    \"\"\"Call fn, retrying with exponential backoff on failure.\"\"\"\n    delay = base_delay\n    for attempt in range(attempts):\n        try:\n            return fn()\n        except Exception:\n            if attempt == attempts - 1:\n                raise\n            time.sleep(delay)\n            delay *= 2",
    'async function retryWithBackoff(fn, attempts = 3, baseDelay = 500) {\n  let delay = baseDelay;\n  for (let attempt = 0; attempt < attempts; attempt++) {\n    try { return await fn(); } catch (error) {\n      if (attempt === attempts - 1) throw error;\n      await new Promise((resolve) => setTimeout(resolve, delay));\n      delay *= 2;\n    }\n  }\n}',
  ],
  debounce: [
    'import threading\n\ndef debounce(fn, wait=0.3):\n    """Return a version of fn that waits for a quiet period."""\n    timer = None\n    def wrapped(*args, **kwargs):\n        nonlocal timer\n        if timer:\n            timer.cancel()\n        timer = threading.Timer(wait, fn, args, kwargs)\n        timer.start()\n    return wrapped',
    'function debounce(fn, wait = 300) {\n  let timer;\n  return (...args) => {\n    clearTimeout(timer);\n    timer = setTimeout(() => fn(...args), wait);\n  };\n}',
  ],
  'fetch json': [
    'import json\nimport urllib.request\n\ndef fetch_json(url):\n    """GET a URL and return the parsed JSON."""\n    with urllib.request.urlopen(url, timeout=15) as response:\n        return json.loads(response.read().decode(\'utf-8\'))',
    'async function fetchJson(url) {\n  const response = await fetch(url);\n  if (!response.ok) throw new Error(`Request failed: ${response.status}`);\n  return response.json();\n}',
  ],
  slugify: [
    'import re\n\ndef slugify(text):\n    """Turn text into a URL friendly slug."""\n    slug = re.sub(r\'[^a-z0-9]+\', \'-\', text.lower())\n    return slug.strip(\'-\')',
    "function slugify(text) {\n  return text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');\n}",
  ],
  chunk: [
    "def chunk_list(items, size):\n    \"\"\"Split a list into chunks of at most size items.\"\"\"\n    if size <= 0:\n        raise ValueError('size must be positive')\n    return [items[i:i + size] for i in range(0, len(items), size)]",
    "function chunkList(items, size) {\n  if (size <= 0) throw new Error('size must be positive');\n  const chunks = [];\n  for (let i = 0; i < items.length; i += size) chunks.push(items.slice(i, i + size));\n  return chunks;\n}",
  ],
  palindrome: [
    "def is_palindrome(text):\n    cleaned = ''.join(ch.lower() for ch in text if ch.isalnum())\n    return cleaned == cleaned[::-1]",
    "function isPalindrome(text) {\n  const cleaned = text.toLowerCase().replace(/[^a-z0-9]/g, '');\n  return cleaned === [...cleaned].reverse().join('');\n}",
  ],
  flatten: [
    'def flatten(nested):\n    """Flatten one level of nested lists."""\n    return [item for group in nested for item in group]',
    'function flatten(nested) {\n  return nested.flat();\n}',
  ],
  duplicate: [
    'def remove_duplicates(items):\n    """Remove duplicates, keeping first seen order."""\n    seen = set()\n    result = []\n    for item in items:\n        if item not in seen:\n            seen.add(item)\n            result.append(item)\n    return result',
    'function removeDuplicates(items) {\n  return [...new Set(items)];\n}',
  ],
  fibonacci: [
    'def fibonacci(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a',
    'function fibonacci(n) {\n  let a = 0, b = 1;\n  for (let i = 0; i < n; i++) [a, b] = [b, a + b];\n  return a;\n}',
  ],
  'count words': [
    'def count_words(text):\n    counts = {}\n    for word in text.lower().split():\n        counts[word] = counts.get(word, 0) + 1\n    return counts',
    'function countWords(text) {\n  const counts = {};\n  for (const word of text.toLowerCase().split(/\\s+/)) {\n    if (word) counts[word] = (counts[word] || 0) + 1;\n  }\n  return counts;\n}',
  ],
};

function generateCode(request, language) {
  const lowered = request.toLowerCase();
  for (const [key, [pythonCode, jsCode]] of Object.entries(TEMPLATES)) {
    if (lowered.includes(key) || (key === 'validate email' && lowered.includes('email'))) {
      const code = language === 'javascript' ? jsCode : pythonCode;
      return `Here is a real ${language} template for '${key}':\n\n${code}\n\nTest it with your own inputs before shipping. Say 'remember my language is python' or 'remember my language is javascript' to switch language.`;
    }
  }
  let name = lowered.replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 40) || 'my_function';
  name = name.replace(/^(write_a_function_to_|generate_|create_a_function_to_)/, '');
  const skeleton = language === 'javascript'
    ? `function ${name}() {\n  // TODO: validate inputs\n  // TODO: do the main work\n  // TODO: return the result\n}`
    : `def ${name}():\n    """TODO: describe what this does."""\n    # TODO: validate inputs\n    # TODO: do the main work\n    # TODO: return the result\n    raise NotImplementedError`;
  return `No built in template matches that yet, so here is an honest skeleton, labelled as a skeleton, in ${language}:\n\n${skeleton}\n\nSet GEMINI_API_KEY for a full generated version.`;
}

function sampleValue(name) {
  const lowered = name.toLowerCase();
  if (lowered.includes('email')) return "'ada@example.com'";
  if (['age', 'count', 'num', 'size', 'n', 'x', 'y', 'a', 'b', 'price', 'total'].some((w) => lowered.includes(w))) return '2';
  if (['items', 'list', 'values', 'arr'].some((w) => lowered.includes(w))) return '[1, 2, 3]';
  if (['name', 'text', 'title', 'word'].some((w) => lowered.includes(w))) return "'Ada'";
  return "'value'";
}

function generateTests(signature, language) {
  const match = signature.match(/def\s+(\w+)\s*\(([^)]*)\)/) || signature.match(/function\s+(\w+)\s*\(([^)]*)\)/);
  if (!match) return 'Paste a signature like: tests for: def add(a, b): and I will build the skeleton from it.';
  const name = match[1];
  const args = match[2].split(',').map((a) => a.trim().split('=')[0].split(':')[0].trim())
    .filter((a) => a && a !== 'self');
  const samples = args.map(sampleValue).join(', ');
  if (language === 'javascript') {
    return `Jest skeleton (fill in the expected values):\n\ndescribe('${name}', () => {\n  test('happy path', () => {\n    expect(${name}(${samples})).toBe(/* expected */);\n  });\n  test('edge case: empty or zero input', () => {\n    expect(() => ${name}()).not.toThrow();\n  });\n  test('error case: bad input is handled', () => {\n    expect(() => ${name}(null)).toThrow();\n  });\n});`;
  }
  return `Pytest skeleton (fill in the expected values):\n\nimport pytest\n\n\ndef test_${name}_happy_path():\n    assert ${name}(${samples}) == ...  # expected result\n\n\ndef test_${name}_edge_case():\n    # empty, zero, or boundary input\n    assert ${name}(${samples}) is not None\n\n\ndef test_${name}_error_case():\n    with pytest.raises((TypeError, ValueError)):\n        ${name}(None)`;
}

function gitAdvice(text) {
  const lowered = text.toLowerCase();
  const branch = lowered.match(/branch (?:called |named )?([\w\-/]+)/);
  if (/force push|push.*force/.test(lowered)) {
    return ['git push --force-with-lease',
      'Overwrites the remote branch with your local one. The lease variant refuses if someone else pushed in the meantime, which is safer than plain force.',
      'high', true];
  }
  if (/reset.*hard|discard.*(last )?commit|undo.*commit.*(discard|throw|delete)/.test(lowered)) {
    return ['git reset --hard HEAD~1',
      'Moves the branch back one commit and throws away those changes in your working tree. Uncommitted work is lost.',
      'high', true];
  }
  if (/clean|delete untracked|remove untracked/.test(lowered)) {
    return ['git clean -fd', 'Deletes every untracked file and folder. Git cannot bring them back.', 'high', true];
  }
  if (/undo.*commit|undo last|uncommit/.test(lowered)) {
    return ['git reset --soft HEAD~1',
      'Undoes the last commit but keeps all its changes staged, ready to commit again.', 'low', false];
  }
  if (/discard changes|throw away changes|revert file/.test(lowered)) {
    return ['git checkout -- <file>',
      'Throws away uncommitted changes in that file. Replace <file> with the real path.', 'high', true];
  }
  if (/new branch|create.*branch/.test(lowered)) {
    const name = branch && branch[1] !== 'new' ? branch[1] : 'feature/my-change';
    return [`git checkout -b ${name}`, `Creates a new branch named ${name} and switches to it.`, 'low', false];
  }
  if (/switch|checkout branch|go to branch/.test(lowered)) {
    const name = branch ? branch[1] : 'main';
    return [`git checkout ${name}`, `Switches your working tree to the ${name} branch.`, 'low', false];
  }
  if (/what changed|see changes|diff/.test(lowered)) {
    return ['git diff', 'Shows unstaged changes line by line. Add --staged to see staged changes.', 'low', false];
  }
  if (/status|where am i/.test(lowered)) {
    return ['git status', 'Shows the branch, staged, unstaged, and untracked files.', 'low', false];
  }
  if (/stage|add all/.test(lowered)) {
    return ['git add .', 'Stages every change in the current folder for the next commit.', 'low', false];
  }
  if (/commit/.test(lowered)) {
    return ['git commit -m "describe the change"',
      'Commits staged changes with your message. Stage first with git add.', 'low', false];
  }
  if (/amend/.test(lowered)) {
    return ['git commit --amend', 'Rewrites the last commit, for example to fix its message or add a forgotten file.', 'medium', false];
  }
  if (/unstage/.test(lowered)) {
    return ['git reset HEAD <file>', 'Removes a file from staging but keeps its changes.', 'low', false];
  }
  if (/stash/.test(lowered)) {
    return ['git stash', 'Shelves uncommitted changes so the tree is clean. git stash pop brings them back.', 'low', false];
  }
  if (/pull|get latest|update from remote/.test(lowered)) {
    return ['git pull', 'Fetches and merges the latest changes from the remote branch.', 'low', false];
  }
  if (/push/.test(lowered)) {
    return ['git push', 'Uploads your local commits to the remote branch.', 'low', false];
  }
  if (/log|history|recent commits/.test(lowered)) {
    return ['git log --oneline -10', 'Shows the last ten commits, one line each.', 'low', false];
  }
  if (/revert/.test(lowered)) {
    return ['git revert HEAD', 'Creates a new commit that undoes the last one. History stays intact, so it is safe on shared branches.', 'low', false];
  }
  if (/clone/.test(lowered)) {
    return ['git clone <repo-url>', 'Downloads a repository. Replace <repo-url> with the real address.', 'low', false];
  }
  return null;
}

const REGEX_LIBRARY = {
  email: [/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/,
    'letters/digits and ._%+- , then @, then a domain, a dot, and a 2+ letter ending',
    ['ada@example.com', 'first.last+tag@sub.domain.co'], ['not-an-email', 'ada@.com']],
  phone: [/^\+?[0-9\s\-()]{7,20}$/,
    'optional +, then 7 to 20 digits, spaces, dashes, or brackets',
    ['+1 555-010-2233', '555 010 2233'], ['call me', '12']],
  date: [/^\d{4}-\d{2}-\d{2}$/,
    'ISO date: 4 digit year, dash, 2 digit month, dash, 2 digit day',
    ['2026-12-21'], ['21-12-2026', '2026/12/21']],
  'hex color': [/^#(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6})$/,
    '# followed by 3 or 6 hex digits',
    ['#FF7A1A', '#fff'], ['FF7A1A', '#GGGGGG']],
  uuid: [/^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/,
    'five hex groups of 8, 4, 4, 4, and 12 separated by dashes',
    ['550e8400-e29b-41d4-a716-446655440000'], ['550e8400e29b', 'not-a-uuid']],
  url: [/^https?:\/\/[^\s/$.?#].[^\s]*$/,
    'http or https, then ://, then non-space characters',
    ['https://example.com/page'], ['example.com', 'ftp://x']],
  ipv4: [/^(?:\d{1,3}\.){3}\d{1,3}$/,
    'four groups of 1 to 3 digits separated by dots (range not checked)',
    ['192.168.1.1'], ['192.168.1', 'a.b.c.d']],
  'zip code': [/^\d{5}(?:-\d{4})?$/,
    '5 digits, optionally a dash and 4 more',
    ['90210', '90210-1234'], ['8028', '0802a']],
  username: [/^[A-Za-z0-9_]{3,20}$/,
    '3 to 20 letters, digits, or underscores',
    ['aryan_09'], ['ab', 'has space']],
  slug: [/^[a-z0-9]+(?:-[a-z0-9]+)*$/,
    'lowercase words joined by single dashes',
    ['forge-pilot-agent'], ['Forge Pilot', '-bad-']],
};

function regexHelp(text) {
  const lowered = text.toLowerCase();
  for (const [name, [pattern, plain, good, bad]] of Object.entries(REGEX_LIBRARY)) {
    if (lowered.includes(name) || (name === 'hex color' && lowered.includes('hex')) || (name === 'zip code' && lowered.includes('zip'))) {
      const goodResults = good.map((item) => [item, pattern.test(item)]);
      const badResults = bad.map((item) => [item, pattern.test(item)]);
      const verified = goodResults.every(([, ok]) => ok) && badResults.every(([, ok]) => !ok);
      const out = [`Regex for ${name}: ${pattern.source}`, `In plain words: ${plain}.`, 'Verified by actually running it:'];
      goodResults.forEach(([item, ok]) => out.push(`  matches: ${item} -> ${ok}`));
      badResults.forEach(([item, ok]) => out.push(`  rejects: ${item} -> ${!ok}`));
      out.push(`Verified: ${verified}.`);
      return out.join('\n');
    }
  }
  return `I know regexes for: ${Object.keys(REGEX_LIBRARY).join(', ')}. Try: regex for email. Or: explain regex ^\\d{4}$`;
}

function explainRegex(pattern) {
  const tokens = [
    [/\^/, '^ anchors the match to the start'],
    [/\$/, '$ anchors the match to the end'],
    [/\\d/, '\\d is any digit'],
    [/\\w/, '\\w is any letter, digit, or underscore'],
    [/\\s/, '\\s is any whitespace'],
    [/\./, '. is any single character'],
    [/\*/, '* means zero or more of the thing before it'],
    [/\+/, '+ means one or more of the thing before it'],
    [/\?/, '? means optional, zero or one'],
    [/\{\d+(,\d*)?\}/, '{n,m} means repeat between n and m times'],
    [/\[.*?\]/, '[...] is a set of allowed characters'],
    [/\(.*?\)/, '(...) groups part of the pattern'],
    [/\|/, '| means or'],
  ];
  const found = tokens.filter(([token]) => token.test(pattern)).map(([, plain]) => plain);
  if (!found.length) return `Pattern: ${pattern}\nNo common tokens I recognise. It likely matches literal text.`;
  return `Pattern: ${pattern}\n${found.map((line) => `  ${line}`).join('\n')}`;
}

function makeApproval(state, now, action, command, risk, consequence) {
  const approval = {
    id: nextId(state), action, command, risk, consequence,
    status: 'pending',
    expires: new Date(now.getTime() + 48 * 3600 * 1000).toISOString(),
  };
  state.approvals.push(approval);
  return approval;
}

function dateKey(date) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function briefing(state, now) {
  const today = dateKey(now);
  const due = state.reminders.filter((r) => !r.done && r.due <= today);
  const upcoming = state.reminders.filter((r) => !r.done && r.due > today);
  const openFollowups = state.followups.filter((f) => f.status === 'open');
  const pending = state.approvals.filter((a) => a.status === 'pending');
  const lines = ['Daily briefing', `Reminders due: ${due.length}`];
  due.forEach((r) => lines.push(`  ${r.id}. ${r.text} (due ${r.due})`));
  lines.push(`Reminders upcoming: ${upcoming.length}`);
  lines.push(`Open follow ups: ${openFollowups.length}`);
  openFollowups.forEach((f) => lines.push(`  ${f.id}. ${f.text}`));
  lines.push(`Approvals waiting: ${pending.length}`);
  lines.push(`Code reviews run so far: ${state.stats.reviews || 0}`);
  if (state.preferences.language) lines.push(`Preferred language: ${state.preferences.language}`);
  return lines.join('\n');
}

function handle(state, command, options) {
  const opts = options || {};
  const now = opts.now || new Date();
  const text = command.trim();
  const lowered = text.toLowerCase();
  state.approvals.forEach((approval) => {
    if (approval.status === 'pending' && new Date(approval.expires) < now) approval.status = 'expired';
  });

  const result = (tool, reply, verified = true, plan, resultMode) => ({
    state, tool, reply, verified,
    plan: plan || `Use ${tool}`,
    mode: resultMode || opts.mode || 'demo',
  });

  if (!text || ['help', 'commands', '?'].includes(lowered)) return result('help', HELP_TEXT);

  let match = lowered.match(/^(approve|reject|snooze)\s+(\d+)$/);
  if (match) {
    const approval = state.approvals.find((a) => a.id === Number(match[2]));
    if (!approval || approval.status !== 'pending') {
      return result('approval_inbox', 'That request is not waiting anymore (it may have expired after 48 hours).', false);
    }
    if (match[1] === 'reject') {
      approval.status = 'rejected';
      return result('approval_inbox', `Rejected request ${approval.id}. Nothing was run and nothing changed. Verified.`, approval.status === 'rejected');
    }
    if (match[1] === 'snooze') {
      approval.expires = new Date(now.getTime() + 48 * 3600 * 1000).toISOString();
      return result('approval_inbox', `Snoozed request ${approval.id} for 48 more hours. Verified.`, approval.status === 'pending');
    }
    approval.status = 'approved';
    return result('approval_inbox',
      `Approved request ${approval.id}. Here is the command, shown only now:\n  ${approval.command}\nWarning: ForgePilot never runs commands for you. Read it once more, then run it yourself only if you still want to. Verified: approval recorded.`,
      approval.status === 'approved');
  }
  match = text.match(/^edit\s+(\d+)\s+([\s\S]+)/i);
  if (match) {
    const approval = state.approvals.find((a) => a.id === Number(match[1]));
    if (!approval || approval.status !== 'pending') {
      return result('approval_inbox', 'That request is not waiting anymore.', false);
    }
    approval.command = match[2].trim();
    approval.consequence = 'Edited by you. Approving reveals exactly the edited command, still never executed by ForgePilot.';
    return result('approval_inbox',
      `Edited request ${approval.id}. It stays in the inbox until you approve or reject it. Verified.`,
      approval.command === match[2].trim());
  }
  if (['approvals', 'approval inbox', 'inbox'].includes(lowered)) {
    const pending = state.approvals.filter((a) => a.status === 'pending');
    if (!pending.length) return result('approval_inbox', 'Approval inbox is empty. Nothing needs your yes.');
    const rows = pending.map((a) =>
      `  Request ${a.id} [${a.risk} risk] ${a.consequence} Expires ${a.expires}. Say approve ${a.id}, edit ${a.id} <safer command>, reject ${a.id}, or snooze ${a.id}.`);
    return result('approval_inbox', `Waiting for your yes (commands stay hidden until approved):\n${rows.join('\n')}`);
  }

  if (['preferences', 'memory', 'what do you remember'].includes(lowered)) {
    const entries = Object.entries(state.preferences).sort();
    if (!entries.length) return result('memory', 'No preferences saved yet. Try: remember my language is javascript');
    return result('memory', `Saved preferences:\n${entries.map(([k, v]) => `  ${k}: ${v}`).join('\n')}`);
  }
  if (['forget everything', 'forget preferences', 'clear memory'].includes(lowered)) {
    state.preferences = {};
    return result('memory', 'Preferences cleared. Verified: memory is empty.',
      Object.keys(state.preferences).length === 0);
  }
  match = text.match(/^remember (?:that )?(?:my )?(.+?) is (.+)/i);
  if (match) {
    let key = match[1].trim().toLowerCase().replace('preferred ', '');
    let value = match[2].trim().replace(/\.$/, '');
    if (key === 'language' || key === 'programming language') {
      key = 'language';
      value = { js: 'javascript', py: 'python' }[value.toLowerCase()] || value.toLowerCase();
    }
    state.preferences[key] = value;
    return result('memory', `Saved: ${key} is ${value}. Verified in memory.`,
      state.preferences[key] === value);
  }

  if (['reminders', 'list reminders'].includes(lowered)) {
    const openItems = state.reminders.filter((r) => !r.done);
    if (!openItems.length) return result('reminders', 'No open reminders.');
    return result('reminders', `Open reminders:\n${openItems.map((r) => `  ${r.id}. ${r.text} (due ${r.due})`).join('\n')}`);
  }
  match = lowered.match(/^(?:done|complete) reminder\s+(\d+)$/);
  if (match) {
    const item = state.reminders.find((r) => r.id === Number(match[1]));
    if (!item || item.done) return result('reminders', 'No open reminder with that number.', false);
    item.done = true;
    const remaining = state.reminders.filter((r) => !r.done).length;
    return result('reminders', `Done: ${item.text}. Verified: ${remaining} open reminder(s) left.`, item.done);
  }
  match = text.match(/^remind me\s+(.+)/i);
  if (match) {
    let body = match[1].trim();
    const dueDate = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const inDays = body.toLowerCase().match(/\bin\s+(\d+)\s+days?\b/);
    if (inDays) {
      dueDate.setDate(dueDate.getDate() + Number(inDays[1]));
      body = body.replace(/\bin\s+\d+\s+days?\b/i, '');
    } else if (body.toLowerCase().includes('tomorrow')) {
      dueDate.setDate(dueDate.getDate() + 1);
      body = body.replace(/\btomorrow\b/i, '');
    } else if (body.toLowerCase().includes('next week')) {
      dueDate.setDate(dueDate.getDate() + 7);
      body = body.replace(/\bnext week\b/i, '');
    } else {
      for (const [name, index] of Object.entries(WEEKDAYS)) {
        if (new RegExp(`\\b${name}\\b`).test(body.toLowerCase())) {
          const jsDay = (now.getDay() + 6) % 7; // Monday = 0
          const ahead = ((index - jsDay) % 7 + 7) % 7 || 7;
          dueDate.setDate(dueDate.getDate() + ahead);
          body = body.replace(new RegExp(`\\b${name}\\b`, 'i'), '');
          break;
        }
      }
    }
    const title = body.replace(/\s+/g, ' ').trim().replace(/^\.|\.$/g, '').replace(/^to\s+/, '');
    if (!title) {
      return result('reminders', 'Tell me what to remind you about, for example: remind me tomorrow to review the pull request', false);
    }
    const item = { id: nextId(state), text: title, due: dateKey(dueDate), done: false };
    state.reminders.push(item);
    return result('reminders', `Reminder ${item.id} saved: ${title} (due ${item.due}). Verified in your reminders.`,
      state.reminders.some((r) => r.id === item.id));
  }

  if (['follow ups', 'followups', 'open threads'].includes(lowered)) {
    const openItems = state.followups.filter((f) => f.status === 'open');
    if (!openItems.length) return result('followups', 'No open follow ups. Every thread is closed.');
    return result('followups', `Open follow ups:\n${openItems.map((f) => `  ${f.id}. ${f.text}`).join('\n')}`);
  }
  match = text.match(/^(?:resolve|close) follow ?up\s+(.+)/i);
  if (match) {
    const query = match[1].trim();
    const item = state.followups.find((f) => f.status === 'open'
      && (query === String(f.id) || f.text.toLowerCase().includes(query.toLowerCase())));
    if (!item) return result('followups', 'No open follow up matches that.', false);
    item.status = 'closed';
    const remaining = state.followups.filter((f) => f.status === 'open').length;
    return result('followups', `Resolved follow up: ${item.text}. Verified: ${remaining} still open.`,
      item.status === 'closed');
  }
  match = text.match(/^follow up (?:on |with )?(.+)/i);
  if (match) {
    const item = { id: nextId(state), text: match[1].trim(), status: 'open' };
    state.followups.push(item);
    return result('followups',
      `Tracking follow up ${item.id}: ${item.text}. It stays open until you resolve it. Verified.`,
      state.followups.some((f) => f.id === item.id));
  }

  if (['briefing', 'daily briefing', 'morning briefing'].includes(lowered)) {
    return result('briefing', briefing(state, now));
  }

  match = text.match(/^explain(?: code)?\s*:\s*([\s\S]*)/i);
  if (match && match[1].trim()) {
    state.stats.explains = (state.stats.explains || 0) + 1;
    return result('explain', explainCode(match[1]), true, 'Detect language, map structure, summarise plainly');
  }
  match = text.match(/^review(?: code)?\s*:\s*([\s\S]*)/i);
  if (match && match[1].trim()) {
    const reply = reviewCode(match[1]);
    state.stats.reviews = (state.stats.reviews || 0) + 1;
    return result('review', reply, true, 'Scan line by line, redact secrets, score, recount');
  }
  match = text.match(/^complexity(?: of)?\s*:\s*([\s\S]*)/i);
  if (match && match[1].trim()) {
    return result('complexity', complexity(match[1]), true, 'Measure loop nesting and recursion, estimate Big O');
  }
  match = text.match(/^(?:tests? for|write tests for)\s*:\s*([\s\S]*)/i);
  if (match && match[1].trim()) {
    return result('tests', generateTests(match[1], preferredLanguage(state)), true,
      'Read the signature, build happy, edge, and error cases');
  }
  match = text.match(/^debug\s*:\s*([\s\S]*)/i);
  if (match && match[1].trim()) {
    return result('debug', debugError(match[1]), true, 'Match the error, explain plainly, give fix steps');
  }
  if (lowered.includes('traceback') || /\b\w+(Error|Exception)\b\s*:/.test(text)) {
    return result('debug', debugError(text), true, 'Match the error, explain plainly, give fix steps');
  }

  match = text.match(/^explain regex\s+([\s\S]+)/i);
  if (match) return result('regex', explainRegex(match[1].trim()));
  if (lowered.startsWith('regex')) {
    return result('regex', regexHelp(text), true, 'Look up the pattern, run it on examples to verify');
  }

  if (lowered.startsWith('git') || /\b(undo last commit|new branch|force push|what changed)\b/.test(lowered)) {
    const advice = gitAdvice(text);
    if (!advice) {
      return result('git',
        'I know these git moves: undo last commit keep changes, create new branch, see what changed, status, stage all, commit, stash, pull, push, log, revert, amend, unstage, force push. I never run git for you; I show the exact command.',
        false);
    }
    const [commandText, explanation, risk, destructive] = advice;
    if (destructive) {
      const approval = makeApproval(state, now, 'destructive_git', commandText, risk,
        `A destructive git move was requested. ${explanation} The command stays hidden until you approve, and ForgePilot still never runs it.`);
      return result('approval_inbox',
        `That git move is destructive, so it went to the approval inbox as request ${approval.id} [${risk} risk]. ${explanation} Say approve ${approval.id} to reveal the command, or reject ${approval.id}.`,
        state.approvals.some((a) => a.id === approval.id && a.status === 'pending'),
        'Classify risk, gate destructive git behind approval');
    }
    return result('git',
      `Run this yourself:\n  ${commandText}\n${explanation} Risk: ${risk}. ForgePilot never runs git for you.`,
      true, 'Map plain words to the exact git command, explain, label risk');
  }

  match = text.match(/^(?:run|execute)(?: shell)?(?: command)?\s*[: ]\s*([\s\S]+)/i);
  const deleteMatch = text.match(/^delete (?:the )?(?:file|folder|files)\s+(.+)/i);
  if (match || deleteMatch) {
    const commandText = match ? match[1].trim() : `rm -rf ${deleteMatch[1].trim()}`;
    const approval = makeApproval(state, now, 'shell', commandText, 'high',
      'A shell or delete action was requested. Approving only reveals the command text with a warning; ForgePilot never executes it and never deletes files.');
    return result('approval_inbox',
      `That needs your yes first. Request ${approval.id} is in the approval inbox [high risk]. Say approve ${approval.id} to reveal the command, edit ${approval.id} <safer command>, or reject ${approval.id}.`,
      state.approvals.some((a) => a.id === approval.id));
  }

  if (/^(write|generate|create|make)\b/.test(lowered) && /\b(function|code|script|helper)\b/.test(lowered)) {
    state.stats.generated = (state.stats.generated || 0) + 1;
    return result('generate', generateCode(text, preferredLanguage(state)), true,
      'Match a real template in your preferred language, or label a skeleton');
  }

  if (opts.geminiAnswer) return result('gemini', opts.geminiAnswer, true, 'Use gemini', 'live');
  return result('demo',
    'Offline demo mode: no working Gemini key is available, so I will not invent an answer to that. Every local coding tool still works. Try help, explain: <code>, review: <code>, or regex for email. Set GEMINI_API_KEY for live answers.',
    true, 'Use demo', 'demo');
}

module.exports = {
  blankState, handle, briefing, explainCode, reviewCode, debugError,
  complexity, generateCode, generateTests, gitAdvice, regexHelp, HELP_TEXT,
};
