/**
 * secret-guard — stops secrets from being committed or pushed, in every project.
 *
 * GitHub's own push protection is not available for private repositories on the free plan
 * (checked 2026-11-04), so this local guard is the main line of defence.
 *
 * Two ways to run it:
 *   Hook  PreToolUse on Bash|PowerShell (JSON on stdin). Acts only on `git commit` / `git push`:
 *           commit — scans the staged diff (added lines only) and the staged file names;
 *           push   — scans the added lines of the commits about to be pushed (@{upstream}..HEAD,
 *                    or the last 20 commits when there is no upstream).
 *         On a finding it denies the tool call and tells Claude where (file:line, type) — never
 *         the value. Silent otherwise. Fails open on its own errors (logged).
 *   CI    node secret-guard.js --range <rev-range> [repo]   e.g. origin/main..HEAD
 *         Scans only that range; exit 1 on findings (used by the CI template, copied to
 *         .github/scripts/secret-guard.js in each hardened project).
 *   CLI   node secret-guard.js --history <repo> [--json]
 *         Read-only scan of the whole history (all branches): which commits added what kind of
 *         secret in which file. Values are never printed.
 *
 * Never reads the content of signing/secret files (keystores, key.properties, SECRETS.local.*,
 * أسرار*): those are reported by name only, so projects that forbid reading them stay obeyed.
 *
 * Allowing a false positive: put `secret-guard: allow` on the same line, or list a path glob in
 * <repo>/.claude/secret-guard-allow.txt (one per line, # for comments).
 *
 * Local banned words (2026-12-13): a project may keep a list of words that must never reach the
 * remote — the names of something it keeps private, or the actual test passwords — in a file
 * git ignores: <repo>/secret/secret-guard-terms.txt or <repo>/.claude/secret-guard-terms.local.txt
 * (one per line, # for comments, `re:` prefix for a regular expression; case-insensitive).
 * Unlike the key patterns these are checked in EVERY added line of every file (.md and .html
 * too, and allow-listed paths), in the file names and in the commit messages. A finding names
 * the term's number, never the line. If the list file itself is tracked by git, every commit
 * and push is stopped until it is untracked (the list would leak what it protects).
 * The same line may say `secret-guard: allow-term` when the user approved it.
 */
const fs = require('fs');
const path = require('path');
const os = require('os');
const { execFileSync } = require('child_process');

const STATE_DIR = path.join(os.homedir(), '.claude', 'state');
const LOG = path.join(STATE_DIR, 'secret-guard.log');

/** Secret patterns: [type shown to the user, regex]. Values are matched, never echoed. */
const PATTERNS = [
  ['مفتاح خاص (PEM)', /-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----/],
  ['مفتاح AWS', /\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/],
  ['توكِن GitHub', /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{60,}\b/],
  ['مفتاح Google API', /\bAIza[0-9A-Za-z_-]{35}\b/],
  ['توكِن Slack', /\bxox[abposr]-[A-Za-z0-9-]{10,}\b/],
  ['مفتاح Stripe حيّ', /\b(?:sk|rk)_live_[A-Za-z0-9]{20,}\b/],
  ['مفتاح Anthropic/OpenAI', /\bsk-(?:ant-[A-Za-z0-9_-]{20,}|proj-[A-Za-z0-9_-]{20,}|[A-Za-z0-9]{40,})\b/],
  ['توكِن JWT', /\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b/],
  ['حساب خدمة Google', /"private_key"\s*:\s*"-----BEGIN/],
  ['رابط فيه كلمة مرور', /\b[a-z][a-z0-9+.-]*:\/\/[^\s:@/'"]+:[^\s@/'"]{4,}@[^\s'"]+/i],
  // Names may be compound (db_password, DB_PASS, githubToken, storePassword); the value must be
  // a quoted run of 8+ non-space characters, so UI labels with spaces do not trigger it.
  ['قيمة سرّية مكتوبة', /\b([\w-]*(?:password|passwd|pass|pwd|secret|api[_-]?key|apikey|token|private[_-]?key|signing[_-]?key|encryption[_-]?key)[\w-]*)\b["']?\s*[:=]\s*["']([^"'\s]{8,})["']/i],
];

/** Values that look like placeholders, not real secrets. */
const PLACEHOLDER = /^(?:x+|\*+|\.+|<.*>|\$\{.*\}|\{\{.*\}\}|%.*%|changeme|change_me|example|your[_-].*|dummy|test|testing|fake|sample|placeholder|password|secret|none|null|undefined|todo|xxx.*|redacted)$/i;

/** Test code, fixtures and vectors: fake named values are expected there. */
const TEST_PATH = /(?:^|\/)(?:tests?|spec|specs|fixtures?|vectors?|__tests__|testdata|test-data)\/|(?:^|\/)test_[^/]*$|_test\.[a-z]+$|\.(?:test|spec)\.[a-z]+$/i;

/** Files that must never be committed, matched on the path; their content is never read. */
const SECRET_FILES = /(?:^|\/)(?:\.env(?:\.[\w-]+)?|[^/]*\.(?:jks|keystore|pfx|p12|snk|pem|key)|key\.properties|keystore\.properties|local\.properties|SECRETS\.local\.[^/]*|[^/]*أسرار[^/]*|id_(?:rsa|ed25519|ecdsa)|credentials\.json|service-account[^/]*\.json)$/i;
/** .env templates are fine. */
const SAFE_FILES = /(?:^|\/)\.env\.(?:example|sample|template|dist)$|\.(?:md|lock)$|(?:^|\/)(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml)$/i;

/** Appends one diagnostic line; never throws. */
function log(msg) {
  try {
    fs.mkdirSync(STATE_DIR, { recursive: true });
    fs.appendFileSync(LOG, `${new Date().toISOString()}  ${msg}\n`, 'utf8');
  } catch { /* ignore */ }
}

/**
 * Runs git and returns stdout, or null on failure. Large buffer for history scans.
 * core.quotePath=false: by default git prints non-ASCII file names (Arabic…) quoted in C-style
 * octal ("b/docs/\331\205….md"), so SAFE_FILES, SECRET_FILES and the allow list never matched
 * them; with it git prints them as plain UTF-8 (unquotePath handles what git still quotes).
 */
function git(dir, args) {
  try {
    return execFileSync('git', ['-C', dir, '-c', 'core.quotePath=false', ...args],
      { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], maxBuffer: 512 * 1024 * 1024 });
  } catch { return null; }
}

/** Reads <root>/.claude/secret-guard-allow.txt into a list of RegExps (simple * and ** globs). */
function allowList(root) {
  let text = '';
  try { text = fs.readFileSync(path.join(root, '.claude', 'secret-guard-allow.txt'), 'utf8'); } catch { return []; }
  return text.split(/\r?\n/).map(l => l.trim()).filter(l => l && !l.startsWith('#')).map(g =>
    new RegExp('^' + g.replace(/[.+^${}()|[\]\\]/g, '\\$&').replace(/\*\*/g, '\u0000').replace(/\*/g, '[^/]*')
      .replace(/\u0000/g, '.*') + '$', 'i'));
}

/**
 * A path as git prints it -> the plain path. Even with core.quotePath=false git still quotes
 * names that hold `"`, `\` or control characters: "…" with C escapes and octal UTF-8 bytes.
 * Unquoted input is returned unchanged.
 */
function unquotePath(p) {
  if (!(p.length >= 2 && p.startsWith('"') && p.endsWith('"'))) return p;
  const ESC = { a: 7, b: 8, t: 9, n: 10, v: 11, f: 12, r: 13, '"': 34, '\\': 92 };
  const body = Buffer.from(p.slice(1, -1), 'utf8');
  const bytes = [];
  for (let i = 0; i < body.length; i++) {
    const c = body[i];
    if (c !== 92 || i + 1 >= body.length) { bytes.push(c); continue; }
    const oct = body.slice(i + 1, i + 4).toString('latin1');
    if (/^[0-7]{3}$/.test(oct)) { bytes.push(parseInt(oct, 8)); i += 3; continue; }
    const n = String.fromCharCode(body[i + 1]);
    if (n in ESC) { bytes.push(ESC[n]); i += 1; } else bytes.push(c);
  }
  return Buffer.from(bytes).toString('utf8');
}

/** Where a project keeps its local banned words; the first one that exists is used. */
const TERMS_FILES = ['secret/secret-guard-terms.txt', '.claude/secret-guard-terms.local.txt'];

/**
 * Reads the project's banned words. Returns { file, tracked, terms: [{ n, re }] } or null when the
 * project has no list. `tracked` is true when git does not ignore the list file (then it would be
 * pushed itself, so the hook stops everything until it is fixed).
 */
/**
 * The main working tree of the repository at root. A linked worktree (git worktree add) has no copy of
 * the local, git-ignored list, so without this fallback the guard and the redact filter would find no
 * banned words there and let everything through.
 */
function mainRoot(root) {
  const common = (git(root, ['rev-parse', '--path-format=absolute', '--git-common-dir']) || '').trim();
  return common ? path.dirname(common) : '';
}

function termsList(root) {
  const bases = [root];
  const main = mainRoot(root);
  if (main && path.resolve(main) !== path.resolve(root)) bases.push(main);
  for (const base of bases) for (const rel of TERMS_FILES) {
    let text;
    try { text = fs.readFileSync(path.join(base, rel), 'utf8'); } catch { continue; }
    root = base;
    const ignored = (git(root, ['check-ignore', '--no-index', rel]) || '').trim() !== '';
    const terms = [], sources = [];
    const add = (re) => terms.push({ n: terms.length + 1, re });
    text.split(/\r?\n/).forEach(l => {
      const t = l.trim();
      if (!t || t.startsWith('#')) return;
      // kv:<path in the repo> — every value of a KEY=VALUE file (6+ characters) is a banned word, so
      // passwords kept in a local file are caught without being copied into the list. The file
      // itself is not scanned.
      if (t.startsWith('kv:')) {
        const rel2 = t.slice(3).trim();
        sources.push(rel2.replace(/\\/g, '/'));
        try {
          fs.readFileSync(path.join(root, rel2), 'utf8').split(/\r?\n/).forEach(kv => {
            const m = /^\s*[\w.-]+\s*=\s*(\S{6,})\s*$/.exec(kv);
            if (m) add(new RegExp(m[1].replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'u'));
          });
        } catch { /* missing: nothing added */ }
        return;
      }
      let re;
      try { re = t.startsWith('re:') ? new RegExp(t.slice(3), 'iu') : new RegExp(t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'iu'); }
      catch { return; }
      add(re);
    });
    return { file: rel, base, tracked: !ignored, terms, sources };
  }
  return null;
}

/** Number of the first banned term found in a text, or 0. */
function termHit(text, list) {
  if (!list || !list.terms.length || /secret-guard:\s*allow-term/i.test(text)) return 0;
  // Names and HTML ids join words with - or _ (id="4-…-…"): those are read as spaces too.
  const loose = text.replace(/[-_]+/g, ' ');
  const t = list.terms.find(x => x.re.test(text) || x.re.test(loose));
  return t ? t.n : 0;
}

/** Banned words in the added lines of a diff (every file, .md included) and in its file names. */
function scanTermsDiff(diff, list) {
  const out = [];
  if (!list || !list.terms.length) return out;
  let file = null, lineNo = 0, commit = null, skip = false;
  for (const raw of diff.split('\n')) {
    if (raw.startsWith('commit ')) { commit = raw.slice(7, 19); continue; }
    if (raw.startsWith('+++ ')) {
      file = unquotePath(raw.slice(4).trim()).replace(/^b\//, '');
      skip = file === '/dev/null' || file === list.file || list.sources.includes(file) || SECRET_FILES.test(file);
      const n = skip ? 0 : termHit(file, list);
      if (n) out.push({ file, line: 0, type: `مصطلح محليّ محظور رقم ${n} في اسم الملف`, commit });
      continue;
    }
    const h = /^@@ -\d+(?:,\d+)? \+(\d+)/.exec(raw);
    if (h) { lineNo = Number(h[1]); continue; }
    if (!file || skip) continue;
    if (raw.startsWith('+') && !raw.startsWith('+++')) {
      const n = termHit(raw.slice(1), list);
      if (n) out.push({ file, line: lineNo, type: `مصطلح محليّ محظور رقم ${n}`, commit });
      lineNo++;
    }
  }
  return out;
}

/** Banned words in commit messages: `git log --format=@@C %H%n%B` output. */
function scanTermsMessages(log, list) {
  const out = [];
  if (!list || !list.terms.length) return out;
  let commit = null;
  for (const raw of log.split('\n')) {
    if (raw.startsWith('@@C ')) { commit = raw.slice(4, 16); continue; }
    const n = termHit(raw, list);
    if (n) out.push({ file: '(رسالة الإيداع)', line: 0, type: `مصطلح محليّ محظور رقم ${n}`, commit });
  }
  return out;
}

/** The message of a `git commit` command: every -m "…" and the file of -F/--file. */
function commitMessage(cmd, root) {
  let msg = '';
  const re = /\s(?:-m|--message(?:=|\s))\s*("((?:[^"\\]|\\.)*)"|'([^']*)'|(\S+))/g;
  let m;
  while ((m = re.exec(cmd))) msg += (m[2] ?? m[3] ?? m[4] ?? '') + '\n';
  const f = /\s(?:-F|--file(?:=|\s))\s*("([^"]+)"|'([^']+)'|(\S+))/.exec(cmd);
  if (f) {
    let p = f[2] || f[3] || f[4];
    if (p.startsWith('$')) p = '';   // a shell variable ($m): the file name is not in the command
    try { if (p) msg += fs.readFileSync(path.isAbsolute(p) ? p : path.resolve(root, p), 'utf8'); } catch { /* unreadable: skipped */ }
  }
  return msg;
}

/** True when a path is allowed by the project's allow list. */
function allowed(file, allow) { return allow.some(re => re.test(file)); }

/**
 * Scans one added line; returns the secret type found, or null. For named values the variable
 * name is added (a name is not secret, and it tells real secrets from false positives).
 */
function scanLine(line, file) {
  if (/secret-guard:\s*allow/i.test(line)) return null;
  for (const [type, re] of PATTERNS) {
    const m = re.exec(line);
    if (!m) continue;
    if (m[2] !== undefined) {
      // Named values only (known key formats above are always reported, even in tests):
      // test files and vectors hold fake values on purpose;
      if (file && TEST_PATH.test(file)) continue;
      // placeholders, environment lookups, URLs/paths (a URL with a password has its own pattern),
      // header names (X-…), bare file names (key.pass), and values that say they are fake.
      if (PLACEHOLDER.test(m[2]) || /^\$|^process\.env|^os\.environ|getenv|:\/\/|^[./\\]/i.test(m[2])) continue;
      if (/^X-[\w-]+$/i.test(m[2]) || /^[\w-]+\.[a-z0-9]{2,5}$/i.test(m[2]) || /test|dummy|fake|example|sample|wrong|invalid|demo/i.test(m[2])) continue;
      return `${type} (${m[1]})`;
    }
    return type;
  }
  return null;
}

/**
 * Parses a unified diff (git diff / git log -p, with --unified=0) and returns findings
 * [{file, line, type, commit?}] for added lines. Skips secret files' content (reported by name).
 */
function scanDiff(diff, allow) {
  const out = [];
  let file = null, lineNo = 0, commit = null, skip = false;
  for (const raw of diff.split('\n')) {
    if (raw.startsWith('commit ')) { commit = raw.slice(7, 19); continue; }
    if (raw.startsWith('+++ ')) {
      file = unquotePath(raw.slice(4).trim()).replace(/^b\//, '');
      skip = file === '/dev/null' || SAFE_FILES.test(file) || allowed(file, allow);
      if (!skip && SECRET_FILES.test(file)) { out.push({ file, line: 0, type: 'ملف أسرار أو مفتاح', commit }); skip = true; }
      continue;
    }
    const h = /^@@ -\d+(?:,\d+)? \+(\d+)/.exec(raw);
    if (h) { lineNo = Number(h[1]); continue; }
    if (!file || skip) continue;
    if (raw.startsWith('+') && !raw.startsWith('+++')) {
      const type = scanLine(raw.slice(1), file);
      if (type) out.push({ file, line: lineNo, type, commit });
      lineNo++;
    }
  }
  return out;
}

/** Binary secret files (keystores…) have no text diff: catch them from the name list. */
function scanNames(names, allow) {
  return names.map(unquotePath).filter(f => f && SECRET_FILES.test(f) && !SAFE_FILES.test(f) && !allowed(f, allow))
    .map(file => ({ file, line: 0, type: 'ملف أسرار أو مفتاح' }));
}

/** Removes duplicate findings (same file, line, type). */
function uniq(list) {
  const seen = new Set();
  return list.filter(f => { const k = `${f.file}|${f.line}|${f.type}|${f.commit || ''}`; if (seen.has(k)) return false; seen.add(k); return true; });
}

/** Directory a shell command acts on: `cd <dir> &&`, `git -C <dir>`, or the hook's cwd. */
function targetDir(cmd, cwd) {
  const c = /(?:^|[;&|]\s*)(?:cd|Set-Location|sl)\s+(?:-Path\s+)?("([^"]+)"|'([^']+)'|(\S+))/i.exec(cmd);
  const g = /\bgit\s+-C\s+("([^"]+)"|'([^']+)'|(\S+))/i.exec(cmd);
  const pick = g || c;
  if (!pick) return cwd;
  const d = pick[2] || pick[3] || pick[4];
  return path.isAbsolute(d) ? d : path.resolve(cwd, d);
}

/** Hook mode. Returns a deny decision or nothing. */
function hook(input) {
  const cmd = input && input.tool_input && input.tool_input.command;
  if (!cmd) return;
  const isCommit = /\bgit\b[^;&|\n]*\bcommit\b/i.test(cmd);
  const isPush = /\bgit\b[^;&|\n]*\bpush\b/i.test(cmd);
  if (!isCommit && !isPush) return;
  const dir = targetDir(cmd, input.cwd || process.cwd());
  const root = (git(dir, ['rev-parse', '--show-toplevel']) || '').trim();
  if (!root) return;
  const allow = allowList(root);
  const terms = termsList(root);
  let findings = [];
  if (terms && terms.tracked) findings.push({ file: terms.file, line: 0, type: 'قائمة المصطلحات المحلية غير مستثناة من git (تُرفع معها)' });

  if (isCommit) {
    // `git commit -a` / `-am` also commits tracked changes that are not staged yet.
    const all = /\bcommit\b[^;&|\n]*\s-(?:[a-z]*a[a-z]*)\b|\s--all\b/i.test(cmd);
    const diffArgs = all ? ['diff', 'HEAD', '--unified=0', '--no-color'] : ['diff', '--cached', '--unified=0', '--no-color'];
    const nameArgs = all ? ['diff', 'HEAD', '--name-only'] : ['diff', '--cached', '--name-only'];
    const staged = git(root, diffArgs) || '';
    findings = findings.concat(scanDiff(staged, allow),
      scanNames((git(root, nameArgs) || '').split(/\r?\n/), allow),
      scanTermsDiff(staged, terms),
      termHit(commitMessage(cmd, root), terms) ? [{ file: '(رسالة الإيداع)', line: 0, type: `مصطلح محليّ محظور رقم ${termHit(commitMessage(cmd, root), terms)}` }] : []);
  }
  if (isPush) {
    const upstream = git(root, ['rev-parse', '--abbrev-ref', '@{upstream}']);
    const range = upstream ? [`${upstream.trim()}..HEAD`] : ['-20', 'HEAD'];
    const pushed = git(root, ['log', '-p', '--unified=0', '--no-color', ...range]) || '';
    findings = findings.concat(scanDiff(pushed, allow),
      scanNames((git(root, ['log', '--name-only', '--format=', ...range]) || '').split(/\r?\n/), allow),
      scanTermsDiff(pushed, terms),
      scanTermsMessages(git(root, ['log', '--format=@@C %H%n%B', ...range]) || '', terms));
  }
  findings = uniq(findings);
  if (!findings.length) return;

  const where = findings.slice(0, 15).map(f => `- ${f.file}${f.line ? ':' + f.line : ''} — ${f.type}${f.commit ? ` (commit ${f.commit})` : ''}`).join('\n');
  const more = findings.length > 15 ? `\n… و${findings.length - 15} غيرها` : '';
  const reason = `حارس الأسرار أوقف ${isPush ? 'الدفع' : 'الإيداع'}: وُجد ما يشبه سرًّا (لم تُعرض القيم):\n${where}${more}\n` +
    'المطلوب: انقل السرّ إلى إعدادات البرنامج/لوحة التحكم المشفّرة أو ملف مستثنى من git، وأزله من المرحلة ' +
    '(git restore --staged / تعديل الملف)، وإن كان قد أُودع من قبل فأخبر المستخدم (يلزم تغيير السرّ نفسه). ' +
    'وإن كان إنذارًا كاذبًا فأضِف `secret-guard: allow` في السطر نفسه أو المسار في .claude/secret-guard-allow.txt بعد موافقة المستخدم.' +
    (findings.some(f => /مصطلح محليّ/.test(f.type)) ?
      `\nوالمصطلح المحليّ المحظور (قائمة ${terms.file}، خارج git): ما يذكره يبقى محليًّا. انقل النصّ إلى المجلد المحليّ ` +
      'المستثنى واترك سطرًا محايدًا لا يذكره، وأعد كتابة رسالة الإيداع إن كان فيها (git commit --amend لآخر إيداع لم يُدفع). ' +
      'ولا يُستثنى إلا بموافقة المستخدم بـ `secret-guard: allow-term` في السطر نفسه.' : '');
  process.stdout.write(JSON.stringify({
    hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason: reason },
    systemMessage: `حارس الأسرار أوقف ${isPush ? 'الدفع' : 'الإيداع'}: ${findings.length} موضع يشبه سرًّا.`,
  }));
}

/** CLI history scan of a whole repository. */
function history(dir, asJson) {
  const root = (git(dir, ['rev-parse', '--show-toplevel']) || '').trim();
  if (!root) { console.log('ليس مستودع git.'); return; }
  const allow = allowList(root);
  const diff = git(root, ['log', '--all', '-p', '--unified=0', '--no-color', '--format=commit %H']) || '';
  const names = (git(root, ['log', '--all', '--name-only', '--format=commit %H']) || '').split(/\r?\n/);
  let commit = null; const nameFindings = [];
  for (const raw of names) {
    const n = unquotePath(raw);
    if (n.startsWith('commit ')) { commit = n.slice(7, 19); continue; }
    if (n && SECRET_FILES.test(n) && !SAFE_FILES.test(n) && !allowed(n, allow)) nameFindings.push({ file: n, line: 0, type: 'ملف أسرار أو مفتاح', commit });
  }
  const terms = termsList(root);
  const findings = uniq([...scanDiff(diff, allow), ...nameFindings, ...scanTermsDiff(diff, terms),
    ...scanTermsMessages(git(root, ['log', '--all', '--format=@@C %H%n%B']) || '', terms)]);
  const tracked = (git(root, ['ls-files']) || '').split(/\r?\n/);
  for (const f of findings) f.stillTracked = tracked.includes(f.file);
  if (asJson) { console.log(JSON.stringify({ root, findings }, null, 2)); return; }
  console.log(`المستودع: ${root} — مواضع تشبه أسرارًا في التاريخ: ${findings.length}`);
  for (const f of findings) console.log(`${f.commit || '?'}  ${f.file}${f.line ? ':' + f.line : ''} — ${f.type}${f.stillTracked ? ' [ما زال متتبَّعًا]' : ''}`);
}

/**
 * CI mode: scans only the commits of a range (e.g. origin/main..HEAD of a pull request) and
 * exits 1 when anything is found, so old leaks already in history do not fail every build.
 */
function range(dir, rev) {
  const root = (git(dir, ['rev-parse', '--show-toplevel']) || '').trim() || dir;
  const allow = allowList(root);
  const diff = git(root, ['log', '-p', '--unified=0', '--no-color', '--format=commit %H', rev]);
  if (diff === null) { console.log(`تعذّر قراءة المدى ${rev}`); process.exit(2); }
  const names = (git(root, ['log', '--name-only', '--format=', rev]) || '').split(/\r?\n/);
  // In CI the local list does not exist (it is not in git), so this adds nothing there; run by hand
  // (--range origin/main..HEAD) it shows what a branch would leak.
  const terms = termsList(root);
  const findings = uniq([...scanDiff(diff, allow), ...scanNames(names, allow), ...scanTermsDiff(diff, terms),
    ...scanTermsMessages(git(root, ['log', '--format=@@C %H%n%B', rev]) || '', terms)]);
  console.log(`secret-guard: ${findings.length} finding(s) in ${rev}`);
  for (const f of findings) console.log(`${f.commit || ''}  ${f.file}${f.line ? ':' + f.line : ''} — ${f.type}`);
  process.exit(findings.length ? 1 : 0);
}

// The redaction filter (tools/redact/redact.js) reads the same local list.
module.exports = { termsList, termHit, git };

if (require.main === module) {
  try {
    const args = process.argv.slice(2);
    const i = args.indexOf('--history');
    const r = args.indexOf('--range');
    if (r >= 0) range(args[r + 2] || process.cwd(), args[r + 1]);
    else if (i >= 0) history(args[i + 1] || process.cwd(), args.includes('--json'));
    else {
      let raw = '';
      try { raw = fs.readFileSync(0, 'utf8'); } catch { /* none */ }
      hook(raw ? JSON.parse(raw) : null);
    }
  } catch (e) { log(`error: ${e && e.stack || e}`); }
  process.exit(0);
}
