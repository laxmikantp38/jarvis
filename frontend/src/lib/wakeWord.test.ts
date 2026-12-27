import { describe, expect, it } from "vitest";
import { aliasesFor, findMember, isStop, levenshtein, parseWake } from "./wakeWord";

// A stand-in for the configured assistant name: the real one is config, never written in source.
const NAME = "Friday";
const TEAM = [
  { key: "chief", name: NAME, title: "Chief of Staff" },
  { key: "engineer", name: "Kiara Malhotra", title: "Chief Technical Officer (CTO)" },
  { key: "qa", name: "Ananya Iyer", title: "QA Manager" },
  { key: "manager", name: "Meera Kapoor", title: "Social Media & Content Manager" },
  { key: "producer", name: "Zoya Mirza", title: "Video Editor / UGC Video Editor" },
];

describe("parseWake: the matrix, as text", () => {
  it("still takes the old spoken title for the chief", () => {
    expect(findMember("ceo", [{ key: "chief", name: NAME, title: "Chief of Staff" }])).toBe("chief");
  });

  it("Chief of Staff: the name, then the command", () => {
    expect(parseWake(`${NAME}, what's on my plate today?`, NAME, TEAM)).toEqual({ member: "chief", command: "what's on my plate today?" });
  });

  it("member: '<name> team Zoya, ...' goes to Zoya", () => {
    expect(parseWake(`${NAME} team Zoya, make a reel for the jhumki`, NAME, TEAM)).toEqual({ member: "producer", command: "make a reel for the jhumki" });
  });

  it("wake word only: no command, so the next utterance is awaited", () => {
    expect(parseWake(NAME, NAME, TEAM)).toEqual({ member: "chief", command: "" });
    expect(parseWake(`${NAME}.`, NAME, TEAM)).toEqual({ member: "chief", command: "" });
  });

  it("mishearing: one letter off, or a derived sound-alike", () => {
    expect(parseWake("Fridey team Kiara, check the build", NAME, TEAM)).toEqual({ member: "engineer", command: "check the build" });
    expect(parseWake("Fredey team Kiara check the build", NAME, TEAM)?.member).toBe("engineer");
    expect(parseWake("fri day what's next", NAME, TEAM)).toEqual({ member: "chief", command: "what's next" });
  });

  it("no wake word: normal conversation in the room is nothing", () => {
    expect(parseWake("did you see the match yesterday", NAME, TEAM)).toBeNull();
    expect(parseWake("I told Kiara that Friday works", NAME, TEAM)).toBeNull();
    expect(parseWake("", NAME, TEAM)).toBeNull();
  });

  it("unknown member: team and a name we do not know", () => {
    expect(parseWake(`${NAME} team Rahul, send the report`, NAME, TEAM)?.member).toBeNull();
    expect(parseWake(`${NAME} team`, NAME, TEAM)?.member).toBeNull();
  });

  it("allows a 'hey' or 'ok' before the name, and a surname after the member", () => {
    expect(parseWake(`Hey ${NAME} team Zoya Mirza, what are you working on?`, NAME, TEAM)).toEqual({ member: "producer", command: "what are you working on?" });
    expect(parseWake(`ok ${NAME} status`, NAME, TEAM)).toEqual({ member: "chief", command: "status" });
  });

  it("takes a Hindi spelling of the name and of a member from the pronunciation table", () => {
    const options = { nameAliases: ["फ्राइडे"], memberAliases: { "ज़ोया": "zoya" } };
    expect(parseWake("फ्राइडे टीम ज़ोया रील बनाओ", NAME, TEAM, options)).toEqual({ member: "producer", command: "रील बनाओ" });
  });
});

describe("members, like /model", () => {
  it.each([
    ["kiara", "engineer"],
    ["cto", "engineer"],
    ["engineer", "engineer"],
    ["ananya", "qa"],
    ["qa", "qa"],
    ["meera", "manager"],
    ["manager", "manager"],
    ["zoya", "producer"],
    ["producer", "producer"],
    ["video", "producer"],
    ["chief", "chief"],
    ["zoyaa", "producer"],
    ["meeru", "manager"],
  ])("%s is %s", (word, key) => {
    expect(findMember(word, TEAM)).toBe(key);
  });

  it("knows nobody else", () => {
    expect(findMember("rahul", TEAM)).toBeNull();
    expect(findMember("q", TEAM)).toBeNull();
  });
});

describe("tolerance", () => {
  it("measures edits", () => {
    expect(levenshtein("marven", "marvin")).toBe(1);
    expect(levenshtein("abc", "abc")).toBe(0);
    expect(levenshtein("", "ab")).toBe(2);
  });

  it("derives aliases from any name, never a fixed list", () => {
    const aliases = aliasesFor("marvis");
    expect(aliases).toEqual(expect.arrayContaining(["marves", "marvas", "mervis", "marvez", "mavis", "marwis"]));
    expect(aliases).not.toContain("marvis");
    expect(aliasesFor("Friday")).toEqual(expect.arrayContaining(["fridey", "fredey"]));
    expect(aliasesFor("Al")).toEqual([]);
  });
});

describe("stop words", () => {
  it.each(["stop", "Stop.", "bas", "ruko", "bas karo", "stop it", `${NAME} stop`, "बस"])("'%s' stops", (said) => {
    expect(isStop(said, NAME)).toBe(true);
  });

  it.each(["stop the build and tell me why", "bas ek minute aur", "what's on today", ""])("'%s' does not", (said) => {
    expect(isStop(said, NAME)).toBe(false);
  });
});
