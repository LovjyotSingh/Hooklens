import { describe, expect, it } from "vitest";
import { buildCurl, shellQuote } from "./curl";
import { expiresIn, formatBytes, timeAgo } from "./format";
import { hexDump } from "./hex";
import { prettyJson, tokenizeJson } from "./json";

describe("shellQuote", () => {
  it("wraps in single quotes and escapes embedded ones", () => {
    expect(shellQuote("it's")).toBe(`'it'\\''s'`);
    expect(shellQuote("a b")).toBe("'a b'");
  });
});

describe("buildCurl", () => {
  const base = {
    method: "POST",
    path: "/events",
    query: "x=1",
    headers: [
      ["host", "hooklens.vercel.app"],
      ["content-type", "application/json"],
      ["content-length", "11"],
      ["x-hub-signature-256", "sha256=abc"],
    ] as [string, string][],
    text: '{"a":"b\'c"}',
    bodyBase64: "",
  };

  it("targets the chosen base URL and keeps real headers", () => {
    const curl = buildCurl(base, "http://localhost:3000/");
    expect(curl).toBe(
      [
        "curl -X POST 'http://localhost:3000/events?x=1'",
        "  -H 'content-type: application/json'",
        "  -H 'x-hub-signature-256: sha256=abc'",
        `  --data-raw '{"a":"b'\\''c"}'`,
      ].join(" \\\n"),
    );
  });

  it("omits -X and the body for a plain GET", () => {
    const curl = buildCurl({ ...base, method: "GET", query: "", text: "", headers: [] }, "http://localhost:3000");
    expect(curl).toBe("curl 'http://localhost:3000/events'");
  });

  it("pipes binary bodies through base64 so bytes survive", () => {
    const curl = buildCurl({ ...base, text: null, bodyBase64: "AAEC", headers: [] }, "http://localhost:3000");
    expect(curl).toBe(
      "echo 'AAEC' | base64 -d | curl -X POST 'http://localhost:3000/events?x=1' \\\n  --data-binary @-",
    );
  });

  it("uses -I for HEAD", () => {
    const curl = buildCurl({ ...base, method: "HEAD", text: "", headers: [], query: "" }, "http://localhost:3000");
    expect(curl).toBe("curl -I 'http://localhost:3000/events'");
  });
});

describe("hexDump", () => {
  it("prints offset, hex and printable ascii", () => {
    const bytes = new Uint8Array([0x7b, 0x22, 0x61, 0x22, 0x00, 0xff]);
    expect(hexDump(bytes)).toBe("00000000  7b 22 61 22 00 ff                                {\"a\"..");
  });

  it("stops at the limit and says how much is left", () => {
    const dump = hexDump(new Uint8Array(40), 16);
    expect(dump.split("\n")).toHaveLength(2);
    expect(dump).toContain("24 more bytes");
  });
});

describe("json", () => {
  it("pretty-prints valid JSON and rejects the rest", () => {
    expect(prettyJson('{"a":[1,true,null]}')).toBe('{\n  "a": [\n    1,\n    true,\n    null\n  ]\n}');
    expect(prettyJson("not json")).toBeNull();
    expect(prettyJson("")).toBeNull();
  });

  it("tokenizes keys, strings, numbers and literals", () => {
    const tokens = tokenizeJson('{\n  "k": "v",\n  "n": -1.5e3,\n  "b": false\n}').filter((t) => t.kind !== "plain");
    expect(tokens.map((t) => [t.kind, t.text])).toEqual([
      ["key", '"k"'],
      ["string", '"v"'],
      ["key", '"n"'],
      ["number", "-1.5e3"],
      ["key", '"b"'],
      ["literal", "false"],
    ]);
  });

  it("keeps escaped quotes inside one string token", () => {
    const tokens = tokenizeJson('"a\\"b"');
    expect(tokens).toEqual([{ kind: "string", text: '"a\\"b"' }]);
  });
});

describe("format", () => {
  const now = new Date("2026-12-20T12:00:00Z");
  it("timeAgo", () => {
    expect(timeAgo("2026-12-20T11:59:58Z", now)).toBe("just now");
    expect(timeAgo("2026-12-20T11:59:30Z", now)).toBe("30 s ago");
    expect(timeAgo("2026-12-20T11:55:00Z", now)).toBe("5 min ago");
    expect(timeAgo("2026-12-20T09:00:00Z", now)).toBe("3 h ago");
    expect(timeAgo("2026-12-18T12:00:00Z", now)).toBe("2 d ago");
  });
  it("expiresIn", () => {
    expect(expiresIn("2026-12-27T11:00:00Z", now)).toBe("6d 23h");
    expect(expiresIn("2026-12-20T17:10:00Z", now)).toBe("5h 10m");
    expect(expiresIn("2026-12-20T12:12:00Z", now)).toBe("12m");
    expect(expiresIn("2026-12-20T11:00:00Z", now)).toBe("expired");
  });
  it("formatBytes", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(1048576)).toBe("1.0 MB");
  });
});
