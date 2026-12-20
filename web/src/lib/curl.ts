export interface CurlSource {
  method: string;
  path: string;
  query: string;
  headers: [string, string][];
  text: string | null;
  bodyBase64: string;
}

const SKIP = new Set(["host", "content-length", "connection", "accept-encoding", "transfer-encoding"]);

export function shellQuote(value: string): string {
  return `'${value.replace(/'/g, `'\\''`)}'`;
}

/** A POSIX-shell cURL command that resends the capture to `base` (e.g. your localhost). */
export function buildCurl(source: CurlSource, base: string): string {
  const url = base.replace(/\/+$/, "") + source.path + (source.query ? `?${source.query}` : "");
  const hasText = source.text !== null && source.text !== "";
  const binary = source.text === null && source.bodyBase64 !== "";
  const method = source.method.toUpperCase();

  let head: string;
  if (method === "HEAD") head = `curl -I ${shellQuote(url)}`;
  else if (method === "GET" && !hasText && !binary) head = `curl ${shellQuote(url)}`;
  else head = `curl -X ${method} ${shellQuote(url)}`;

  const parts = [head];
  for (const [name, value] of source.headers) {
    if (!SKIP.has(name.toLowerCase())) parts.push(`  -H ${shellQuote(`${name}: ${value}`)}`);
  }
  if (hasText) parts.push(`  --data-raw ${shellQuote(source.text!)}`);
  if (binary) parts.push("  --data-binary @-");

  const command = parts.join(" \\\n");
  return binary ? `echo ${shellQuote(source.bodyBase64)} | base64 -d | ${command}` : command;
}
