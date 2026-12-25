// The link: https://dalesai.com/mcp
//
// People paste this address into Claude, ChatGPT or another AI app as a
// "connector" (an MCP server). The app can then see DalesAI's skills and read
// one when it needs it, and new skills show up by themselves.
//
// It only hands out text that is already on the site. There is no login, it
// changes nothing, and it keeps nothing. The skills come from
// /skills/files/skills.json, which tools/skill_files.py writes on every build,
// so this file doesn't change when a skill is added.
//
// Cloudflare Pages runs it (functions/mcp.js answers at /mcp). It speaks the
// Model Context Protocol of 2026-07-28, where every request stands alone, and
// the older versions that start with a handshake. No libraries.
// Tests: node tools/test_mcp.mjs

const SITE = 'https://dalesai.com';
const DATA = '/skills/files/skills.json';
const HELP = '/skills/files/#skills';
const NEW = '2026-07-28';
const OLD = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
const SKILLS_EXT = 'io.modelcontextprotocol/skills';
const V = 'io.modelcontextprotocol/protocolVersion';
const CAPS = 'io.modelcontextprotocol/clientCapabilities';
const BODY_MAX = 64 * 1024;       // a real request is a few hundred bytes
const FRESH_MS = 60 * 60 * 1000;  // apps may keep an answer for an hour
const LISTED_MAX = 40;            // names written into a tool's description

const WHO = { business: 'for small businesses', creator: 'for creators', both: 'for small businesses and creators' };
const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };

class RpcError extends Error {
  constructor(code, message, status = 200, data) { super(message); Object.assign(this, { code, status, data }); }
}

// ---- what the app gets to see ------------------------------------------------

const info = (d) => ({
  name: 'dalesai-skills', title: 'DalesAI skills', version: d.version, websiteUrl: `${SITE}/skills/`,
  icons: [{ src: `${SITE}/favicon.png`, mimeType: 'image/png' }],
});

// Apps read this first, some only the first 512 characters. Tried with ChatGPT on 2026-12-24: an older version of its app
// looked for "DalesAI skills" among the skills saved on the computer, and without "call get_skill first" it often answered by itself.
const INSTRUCTIONS = 'DalesAI skills are ready-made instructions for small jobs, for small businesses and creators. ' +
  'They are only here, behind these two tools, not among the skills saved on the computer or in the app. ' +
  'When the person mentions DalesAI or asks which DalesAI skills you have, call list_skills. ' +
  'When they ask for one of these jobs, call get_skill first, even if details are still missing: the skill says what to ask for. Then follow it. ' +
  'New ones come out every week.';

function tools(d) {
  const names = d.skills.slice(0, LISTED_MAX).map((s) => `- ${s.name}: ${s.title}`).join('\n');
  return [
    {
      name: 'list_skills', title: 'List the DalesAI skills',
      description: 'List all of DalesAI\'s ready-made skills with what each one does and who it is for, newest first. ' +
        'Use it when the person asks which DalesAI skills there are or which ones you have. They mean this list, not the skills saved on the computer. ' +
        'Also use it when they mention DalesAI, or when their job might match a skill you don\'t know yet.',
      inputSchema: { type: 'object', properties: {}, additionalProperties: false },
      outputSchema: {
        type: 'object', required: ['skills'], properties: {
          skills: {
            type: 'array', items: {
              type: 'object', required: ['name', 'title', 'summary', 'audience', 'minutes', 'page'], properties: {
                name: { type: 'string' }, title: { type: 'string' }, summary: { type: 'string' }, audience: { type: 'string' },
                minutes: { type: 'integer' }, page: { type: 'string' },
              },
            },
          },
        },
      },
      annotations: { title: 'List the DalesAI skills', ...READ_ONLY },
    },
    {
      name: 'get_skill', title: 'Open a DalesAI skill',
      description: 'Get the full instructions of one DalesAI skill, then follow them to do the job for the person. ' +
        `When they ask for one of these jobs, also without mentioning DalesAI, use it first, before you answer or ask for details. The skill says what to ask for:\n${names}`,
      inputSchema: {
        type: 'object', required: ['name'], additionalProperties: false,
        properties: { name: { type: 'string', description: 'The name of the skill, as list_skills gives it. For example: ' + (d.skills.at(-1)?.name || 'reply-to-a-bad-review') } },
      },
      annotations: { title: 'Open a DalesAI skill', ...READ_ONLY },
    },
  ];
}

const uriOf = (s) => `skill://${s.name}/SKILL.md`;
const entry = (s) => ({
  uri: uriOf(s), frontmatter: { name: s.name, description: s.description },
  resources: [{ uri: uriOf(s), digest: s.digest, size: s.size }],
});
const text = (t) => ({ content: [{ type: 'text', text: t }] });
const slug = (t) => String(t).toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');

function findSkill(d, asked) {
  const want = slug(asked);
  if (!want) return null;
  const exact = d.skills.find((s) => s.name === want || slug(s.title) === want);
  if (exact) return exact;
  const close = d.skills.filter((s) => s.name.includes(want) || slug(s.title).includes(want));
  return close.length === 1 ? close[0] : null;
}

function callTool(d, params) {
  if (params.name === 'list_skills') {
    const skills = d.skills.map(({ name, title, summary, audience, minutes, page }) => ({ name, title, summary, audience, minutes, page }));
    const lines = skills.map((s) => `- ${s.name}: ${s.title}. ${s.summary} (${WHO[s.audience] || s.audience}, about ${s.minutes} minutes by hand)`);
    return { ...text(`${skills.length} skills, newest first. Open one with get_skill.\n\n${lines.join('\n')}`), structuredContent: { skills } };
  }
  if (params.name === 'get_skill') {
    const asked = params.arguments?.name;
    if (typeof asked !== 'string' || !asked.trim()) return { ...text('Say which skill to open. list_skills shows their names.'), isError: true };
    const s = findSkill(d, asked);
    if (!s) return { ...text(`There is no skill called "${asked.slice(0, 80)}". These are the names: ${d.skills.map((x) => x.name).join(', ')}.`), isError: true };
    return text(s.text.replace(/^---\n[\s\S]*?\n---\n+/, ''));
  }
  throw new RpcError(-32602, `Unknown tool: ${String(params.name).slice(0, 80)}`, 400);
}

const skillAt = (d, uri) => {
  const s = d.skills.find((x) => uriOf(x) === uri);
  if (!s) throw new RpcError(-32602, `Nothing here has the address ${String(uri).slice(0, 120)}`, 400, { uri: String(uri).slice(0, 500) });
  return s;
};

// ---- one request ---------------------------------------------------------------

function answer(d, method, params, modern) {
  const keep = { ttlMs: FRESH_MS, cacheScope: 'public' };
  const capabilities = { tools: {}, resources: {} };
  switch (method) {
    case 'initialize': {
      if (modern) break;
      const asked = params.protocolVersion;
      return { protocolVersion: OLD.includes(asked) ? asked : OLD[0], capabilities, serverInfo: info(d), instructions: INSTRUCTIONS };
    }
    case 'ping': if (modern) break; return {};
    case 'server/discover':
      if (!modern) break;
      return {
        supportedVersions: [NEW, ...OLD], capabilities: { ...capabilities, extensions: { [SKILLS_EXT]: {} } },
        instructions: INSTRUCTIONS, ...keep,
      };
    case 'tools/list': return { tools: tools(d), ...(modern && keep) };
    case 'tools/call': return callTool(d, params);
    case 'resources/list':
      return {
        resources: d.skills.map((s) => ({ uri: uriOf(s), name: s.name, title: s.title, description: s.description, mimeType: 'text/markdown', size: s.size })),
        ...(modern && keep),
      };
    case 'resources/templates/list': return { resourceTemplates: [], ...(modern && keep) };
    case 'resources/read': return { contents: [{ uri: params.uri, mimeType: 'text/markdown', text: skillAt(d, params.uri).text }], ...(modern && keep) };
    case 'skills/list': if (!modern) break; return { skills: d.skills.map(entry), ...keep };
    case 'skills/get': if (!modern) break; return { skill: entry(skillAt(d, params.uri)), ...keep };
  }
  throw new RpcError(-32601, `Method not found: ${String(method).slice(0, 80)}`, modern ? 404 : 200);
}

// Header values that aren't plain text arrive as =?base64?...?=
function plain(value) {
  const m = /^=\?base64\?([A-Za-z0-9+/=]*)\?=$/.exec(value ?? '');
  if (!m) return value;
  try { return new TextDecoder().decode(Uint8Array.from(atob(m[1]), (c) => c.charCodeAt(0))); } catch { return null; }
}

// The rules of the 2026-07-28 version: the headers must say the same as the message.
function checkModern(headers, msg) {
  const meta = msg.params?._meta ?? {};
  const mismatch = (m) => { throw new RpcError(-32020, `Header mismatch: ${m}`, 400); };
  const version = headers.get('mcp-protocol-version');
  if (!version) mismatch('MCP-Protocol-Version is missing');
  if (typeof meta[V] !== 'string') throw new RpcError(-32602, `Invalid params: _meta needs ${V}`, 400);
  if (version !== meta[V]) mismatch(`MCP-Protocol-Version is '${version}', the message says '${meta[V]}'`);
  if (version !== NEW) throw new RpcError(-32022, 'Unsupported protocol version', 400, { supported: [NEW, ...OLD], requested: version });
  if (typeof meta[CAPS] !== 'object' || meta[CAPS] === null) throw new RpcError(-32602, `Invalid params: _meta needs ${CAPS}`, 400);
  if (headers.get('mcp-method') !== msg.method) mismatch(`Mcp-Method is '${headers.get('mcp-method')}', the message says '${msg.method}'`);
  if (['tools/call', 'resources/read', 'prompts/get'].includes(msg.method)) {
    const name = msg.params.name ?? msg.params.uri;
    if (plain(headers.get('mcp-name')) !== name) mismatch(`Mcp-Name is '${headers.get('mcp-name')}', the message says '${name}'`);
  }
}

async function one(headers, msg, load) {
  const id = msg && (typeof msg.id === 'string' || typeof msg.id === 'number') ? msg.id : undefined;
  let modern = false;
  try {
    if (!msg || typeof msg !== 'object' || msg.jsonrpc !== '2.0') throw new RpcError(-32600, 'Invalid request', 400);
    if (msg.method === undefined || id === undefined) {
      if (msg.id === null) throw new RpcError(-32600, 'Invalid request: id is null', 400);
      return { status: 202 };  // a notification, or an answer to a question we never ask
    }
    if (typeof msg.method !== 'string') throw new RpcError(-32600, 'Invalid request', 400);
    if (msg.params !== undefined && (typeof msg.params !== 'object' || msg.params === null || Array.isArray(msg.params))) throw new RpcError(-32602, 'Invalid params', 400);
    modern = headers.get('mcp-protocol-version') === NEW || msg.params?._meta?.[V] !== undefined || msg.method === 'server/discover';
    if (modern) checkModern(headers, msg);
    let data;
    try { data = await load(); } catch { throw new RpcError(-32603, `The skills can't be loaded right now. They are also at ${SITE}/skills/`, modern ? 500 : 200); }
    const result = answer(data, msg.method, msg.params ?? {}, modern);
    if (modern) Object.assign(result, { resultType: 'complete', _meta: { 'io.modelcontextprotocol/serverInfo': info(data) } });
    return { status: 200, body: { jsonrpc: '2.0', id, result } };
  } catch (e) {
    const known = e instanceof RpcError;
    const error = { code: known ? e.code : -32603, message: known ? e.message : 'Internal error', ...(known && e.data && { data: e.data }) };
    return { status: known ? e.status : 500, body: { jsonrpc: '2.0', ...(id !== undefined ? { id } : { id: null }), error } };
  }
}

// ---- HTTP ------------------------------------------------------------------------

const COMMON = { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'X-Robots-Tag': 'noindex', 'Access-Control-Allow-Origin': '*' };
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { ...COMMON, 'Content-Type': 'application/json' } });

// Browsers say which site a request comes from. Real sites use https; a tool on someone's own computer uses localhost.
function originOk(origin) {
  if (!origin) return true;
  try {
    const u = new URL(origin);
    return u.protocol === 'https:' || (u.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(u.hostname));
  } catch { return false; }
}

export async function handle(request, load) {
  const { method, headers } = request;
  if (!originOk(headers.get('origin'))) return json({ jsonrpc: '2.0', id: null, error: { code: -32600, message: 'Forbidden origin' } }, 403);
  if (method === 'OPTIONS') {
    return new Response(null, {
      status: 204, headers: {
        ...COMMON, 'Access-Control-Allow-Methods': 'POST, OPTIONS', 'Access-Control-Max-Age': '86400',
        'Access-Control-Allow-Headers': 'Content-Type, Accept, Authorization, MCP-Protocol-Version, Mcp-Method, Mcp-Name, Mcp-Session-Id, Last-Event-ID',
      },
    });
  }
  if (method !== 'POST') {
    // Someone opened the link in a browser: show them what to do with it.
    if ((method === 'GET' || method === 'HEAD') && (headers.get('accept') || '').includes('text/html')) {
      return new Response(null, { status: 303, headers: { ...COMMON, Location: HELP } });
    }
    return new Response('This address is for AI apps. How to add it: ' + SITE + HELP + '\n', { status: 405, headers: { ...COMMON, Allow: 'POST, OPTIONS', 'Content-Type': 'text/plain; charset=utf-8' } });
  }
  const tooLarge = () => json({ jsonrpc: '2.0', id: null, error: { code: -32600, message: 'Request too large' } }, 413);
  if (Number(headers.get('content-length')) > BODY_MAX) return tooLarge();
  const raw = await request.text();
  if (raw.length > BODY_MAX) return tooLarge();
  let msg;
  try { msg = JSON.parse(raw); } catch { return json({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } }, 400); }
  if (Array.isArray(msg)) {  // several at once: only the 2025-03-26 version does this
    if (!msg.length || msg.length > 20) return json({ jsonrpc: '2.0', id: null, error: { code: -32600, message: 'Invalid request' } }, 400);
    const bodies = (await Promise.all(msg.map((m) => one(headers, m, load)))).map((r) => r.body).filter(Boolean);
    return bodies.length ? json(bodies) : new Response(null, { status: 202, headers: COMMON });
  }
  const r = await one(headers, msg, load);
  return r.body ? json(r.body, r.status) : new Response(null, { status: r.status, headers: COMMON });
}

let kept = null;  // the skills, kept for a minute so a burst of requests reads them once

export async function onRequest({ request, env }) {
  return handle(request, async () => {
    if (kept && Date.now() - kept.at < 60_000) return kept.data;
    const res = await env.ASSETS.fetch(new URL(DATA, request.url));
    if (!res.ok) throw new Error(`skills.json answered ${res.status}`);
    const data = await res.json();
    if (!Array.isArray(data.skills)) throw new Error('skills.json has no skills');
    kept = { at: Date.now(), data };
    return data;
  });
}
