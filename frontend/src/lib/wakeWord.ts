/**
 * Hands-free addressing, as plain text rules: "<name> ..." goes to the Chief of Staff, "<name> team <member> ..." to
 * that member. The name comes from config; nothing here knows what it is. Matching ignores case and
 * forgives one wrong letter on words of four letters or more, plus a few generic sound-alike spellings.
 */

export interface WakeMember {
  key: string;
  name: string;
  title: string;
}

export interface Wake {
  /** The member key ("chief" for the Chief of Staff), or null when "team" named nobody we know. */
  member: string | null;
  /** What was said after the wake word (and the member), as heard. Empty when nothing followed. */
  command: string;
}

export const CHIEF = "chief";
/** "team" as speech recognisers write it; exact, so "tear" or "teach" never turn a command into a member lookup. */
const TEAM_WORDS = new Set(["team", "teams", "teem", "tim", "टीम"]);
const FILLERS = new Set(["hey", "hi", "hello", "ok", "okay", "oh", "arre", "are", "oye", "o", "ae", "ai"]);
const STOP_WORDS = new Set(["stop", "ruko", "ruk", "bas", "chup", "रुको", "बस", "रुक"]);
const STOP_TAILS = new Set(["it", "karo", "kar", "please", "now", "करो", "जाओ", "jao", "ho", "gaya", "talking"]);
/** Words of fewer letters than this must match exactly; one wrong letter in "qa" is a different word. */
const FUZZY_FROM = 4;

interface Token {
  word: string;
  end: number;
}

/** Lower-case words with where each ends in the original text ("Marvin's" counts as "marvin"). */
export function tokens(text: string): Token[] {
  const found: Token[] = [];
  for (const m of text.matchAll(/[\p{L}\p{N}\p{M}]+(?:['’][\p{L}]+)?/gu)) {
    const word = m[0].toLowerCase().replace(/['’]s$/, "").replace(/['’]/g, "");
    found.push({ word, end: (m.index ?? 0) + m[0].length });
  }
  return found;
}

export function levenshtein(a: string, b: string): number {
  if (a === b) return 0;
  if (!a.length) return b.length;
  if (!b.length) return a.length;
  let row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const next = [i];
    for (let j = 1; j <= b.length; j++) {
      next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    row = next;
  }
  return row[b.length];
}

const VOWELS = "aeiou";

/** One generic sound-alike change at a time: a vowel swapped, an "r" before a consonant dropped, v/w, a final s/z. */
function soundAlikes(word: string): string[] {
  const out: string[] = [];
  for (let i = 0; i < word.length; i++) {
    const c = word[i];
    if (VOWELS.includes(c)) {
      for (const v of VOWELS) if (v !== c) out.push(word.slice(0, i) + v + word.slice(i + 1));
    }
    if (c === "r" && i > 0 && i < word.length - 1 && !VOWELS.includes(word[i + 1])) out.push(word.slice(0, i) + word.slice(i + 1));
    if (c === "v") out.push(word.slice(0, i) + "w" + word.slice(i + 1));
    if (c === "w") out.push(word.slice(0, i) + "v" + word.slice(i + 1));
  }
  if (word.endsWith("s")) out.push(`${word.slice(0, -1)}z`, `${word}s`, `${word.slice(0, -1)}ce`);
  if (word.endsWith("z")) out.push(`${word.slice(0, -1)}s`);
  return out;
}

/**
 * Common mishearings of a name, derived from its spelling (never a fixed list): every single sound-alike
 * change and every pair of them, e.g. "marves", "marvas", "mervis", "marvez" for a name spelt like "marvis".
 */
export function aliasesFor(name: string): string[] {
  const base = name.toLowerCase().replace(/[^\p{L}\p{N}\p{M}]/gu, "");
  if (base.length < FUZZY_FROM) return [];
  const found = new Set<string>();
  for (const once of soundAlikes(base)) {
    found.add(once);
    for (const twice of soundAlikes(once)) found.add(twice);
  }
  found.delete(base);
  return [...found].filter((w) => w.length >= 3);
}

/** A word heard for a target: exact, one letter off (long words only), or one of the given aliases. */
export function sounds(word: string, target: string, aliases: readonly string[] = []): boolean {
  if (!word || !target) return false;
  if (word === target) return true;
  if (target.length >= FUZZY_FROM && word.length >= FUZZY_FROM - 1 && levenshtein(word, target) <= 1) return true;
  return aliases.includes(word);
}

/** The words of a member that can name them, strongest first: key and first name, then the words of the title. */
function namesOf(m: WakeMember): { own: string[]; title: string[] } {
  const own = [m.key, ...tokens(m.name).map((t) => t.word).slice(0, 1)].map((w) => w.toLowerCase());
  const title = tokens(m.title).map((t) => t.word).filter((w) => w.length >= 2);
  return { own, title };
}

/** What he used to call a member; still understood. */
const OLD_NAMES: Record<string, string> = { ceo: "chief" };

/**
 * Which member a heard word names, with the same tolerance as the wake word: key or first name exactly, then a
 * title word exactly, then the same with one wrong letter. Ties go to the earlier member (the Chief of Staff first).
 */
export function findMember(word: string, members: readonly WakeMember[], aliases: Record<string, string> = {}): string | null {
  const said = OLD_NAMES[word] ?? aliases[word] ?? word;
  const named = members.map((m) => ({ key: m.key, ...namesOf(m) }));
  const passes: ((n: (typeof named)[number]) => boolean)[] = [
    (n) => n.own.includes(said),
    (n) => n.title.includes(said),
    (n) => n.own.some((w) => sounds(said, w)),
    (n) => n.title.some((w) => sounds(said, w)),
  ];
  for (const pass of passes) {
    const hit = named.find(pass);
    if (hit) return hit.key;
  }
  return null;
}

export interface WakeOptions {
  /** Other spellings of the name, such as how a Hindi transcript writes it. */
  nameAliases?: readonly string[];
  /** Heard word (e.g. a Devanagari spelling) to the member word it stands for. */
  memberAliases?: Record<string, string>;
}

/** Where the wake word ends, if the words start with it (after an optional "hey"/"ok"): the index of the next word. */
function wakeEnd(words: Token[], name: string, options: WakeOptions): number {
  const parts = tokens(name).map((t) => t.word);
  const target = parts.join("");
  if (!target) return -1;
  const aliases = [...aliasesFor(target), ...(options.nameAliases ?? []).map((a) => a.toLowerCase().replace(/\s+/g, ""))];
  for (const start of FILLERS.has(words[0]?.word ?? "") ? [0, 1] : [0]) {
    // The name may be heard split ("jar vis") or joined; try one word more than it has.
    for (let count = 1; count <= parts.length + 1 && start + count <= words.length; count++) {
      const heard = words
        .slice(start, start + count)
        .map((t) => t.word)
        .join("");
      if (sounds(heard, target, aliases)) return start + count;
    }
  }
  return -1;
}

function rest(text: string, words: Token[], used: number): string {
  const from = used > 0 ? words[used - 1].end : 0;
  return text.slice(from).replace(/^[\s,.:;!?\-–—]+/, "").trim();
}

/**
 * The member and command in one heard utterance, or null when it does not start with the wake word.
 * "<name> team Zoya, make a reel" -> { member: "producer", command: "make a reel" };
 * "<name> team Rahul ..." -> { member: null, ... }; "<name>" alone -> { member: "chief", command: "" }.
 */
export function parseWake(transcript: string, name: string, members: readonly WakeMember[], options: WakeOptions = {}): Wake | null {
  const words = tokens(transcript);
  const at = wakeEnd(words, name, options);
  if (at < 0) return null;
  const next = words[at]?.word;
  if (next && TEAM_WORDS.has(next)) {
    const who = words[at + 1]?.word;
    const key = who ? findMember(who, members, options.memberAliases) : null;
    if (!key) return { member: null, command: rest(transcript, words, Math.min(words.length, at + 2)) };
    let used = at + 2;
    // "team Zoya Mirza": the surname is part of the name, not the command.
    const member = members.find((m) => m.key === key);
    const surname = member ? tokens(member.name).map((t) => t.word)[1] : undefined;
    if (surname && words[used] && sounds(words[used].word, surname)) used += 1;
    return { member: key, command: rest(transcript, words, used) };
  }
  return { member: CHIEF, command: rest(transcript, words, at) };
}

/** True when the whole utterance asks to stop talking: "stop", "bas", "ruko", "bas karo", "<name> stop". */
export function isStop(transcript: string, name = ""): boolean {
  let words = tokens(transcript).map((t) => t.word);
  const own = tokens(name).map((t) => t.word).join("");
  if (own && words.length > 1 && sounds(words[0], own, aliasesFor(own))) words = words.slice(1);
  if (!words.length || words.length > 2) return false;
  if (!STOP_WORDS.has(words[0])) return false;
  return words.length === 1 || STOP_TAILS.has(words[1]) || STOP_WORDS.has(words[1]);
}
