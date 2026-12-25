// Tests for the link (functions/mcp.js). Run from the repo root after a build:
//   python3 tools/build.py --site . --out dist && node tools/test_mcp.mjs
// They call the same function Cloudflare calls, with the real skills.json. Prints PASS or FAIL per test.
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { handle, onRequest } from '../functions/mcp.js';

const data = JSON.parse(readFileSync(new URL('../dist/skills/files/skills.json', import.meta.url), 'utf8'));
const load = async () => data;
const NEW = '2026-07-28', V = 'io.modelcontextprotocol/protocolVersion', C = 'io.modelcontextprotocol/clientCapabilities';
let good = 0, bad = 0;
const ok = (name, cond, extra = '') => { cond ? good++ : bad++; console.log(`${cond ? 'PASS' : 'FAIL'}  ${name}${cond ? '' : '  ' + extra}`); };

const post = (body, headers = {}, l = load) => handle(new Request('https://dalesai.com/mcp', {
  method: 'POST', body: typeof body === 'string' ? body : JSON.stringify(body),
  headers: { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream', ...headers },
}), l);
const read = async (r) => { const t = await r.text(); return { status: r.status, type: r.headers.get('content-type'), raw: t, body: t ? JSON.parse(t) : null }; };
// a request the way the 2026-07-28 version wants it
const modern = (method, params = {}, change = {}) => {
  const name = params.name ?? params.uri;
  const headers = { 'MCP-Protocol-Version': NEW, 'Mcp-Method': method, ...(name && ['tools/call', 'resources/read'].includes(method) ? { 'Mcp-Name': name } : {}), ...change.headers };
  for (const k of Object.keys(headers)) if (headers[k] === null) delete headers[k];
  return post({ jsonrpc: '2.0', id: 7, method, params: { ...params, _meta: { [V]: NEW, [C]: {}, ...change.meta } } }, headers, change.load).then(read);
};
const old = (method, params, id = 1) => post({ jsonrpc: '2.0', id, method, ...(params && { params }) }, { 'MCP-Protocol-Version': '2025-11-25' }).then(read);
const newest = data.skills[0], first = data.skills.at(-1);

// ---- older apps, which start with a handshake
let r = await old('initialize', { protocolVersion: '2025-11-25', capabilities: {}, clientInfo: { name: 't', version: '1' } });
ok('old: handshake answers with the same version', r.status === 200 && r.body.result.protocolVersion === '2025-11-25' && r.body.result.serverInfo.name === 'dalesai-skills', r.raw);
ok('old: handshake has no 2026 fields', r.body.result.resultType === undefined && !r.body.result.capabilities.extensions);
const intro = r.body.result.instructions;
ok('texts: the introduction fits in the 512 characters that every app reads', intro.length <= 512, `${intro.length} characters`);
ok('texts: it says where the skills are and when to use each tool', ['DalesAI skills', 'not among the skills saved on the computer', 'call list_skills', 'call get_skill first'].every((x) => intro.includes(x)), intro);
for (const v of ['2025-06-18', '2025-03-26', '2024-11-05']) {
  r = await old('initialize', { protocolVersion: v, capabilities: {}, clientInfo: { name: 't', version: '1' } });
  ok(`old: handshake with ${v}`, r.body.result.protocolVersion === v);
}
r = await old('initialize', { protocolVersion: '1900-01-01', capabilities: {}, clientInfo: { name: 't', version: '1' } });
ok('old: an unknown version gets the newest old one', r.body.result.protocolVersion === '2025-11-25');
let raw = await post({ jsonrpc: '2.0', method: 'notifications/initialized' });
ok('old: a notification gets 202 and no body', raw.status === 202 && (await raw.text()) === '');
ok('old: ping', JSON.stringify((await old('ping')).body.result) === '{}');
r = await old('tools/list');
ok('old: two tools, both read-only', r.body.result.tools.length === 2 && r.body.result.tools.every((t) => t.annotations.readOnlyHint && !t.annotations.destructiveHint && !t.annotations.openWorldHint));
ok('old: every skill is named in the tool', data.skills.every((s) => r.body.result.tools[1].description.includes(s.name)));
ok('texts: each tool says when to use it', r.body.result.tools[0].description.includes('which ones you have') && r.body.result.tools[1].description.includes('use it first'));
ok('texts: no em dash', ![intro, ...r.body.result.tools.map((t) => JSON.stringify(t))].some((t) => t.includes('\u2014')));
r = await old('tools/call', { name: 'list_skills', arguments: {} });
ok('old: list_skills lists all of them', r.body.result.structuredContent.skills.length === data.skills.length && data.skills.every((s) => r.body.result.content[0].text.includes(s.title)));
r = await old('tools/call', { name: 'get_skill', arguments: { name: first.name } });
ok('old: get_skill gives the instructions without the file header', r.body.result.content[0].text.startsWith('# ' + first.title) && r.body.result.content[0].text.includes('## The prompt') && !r.body.result.isError);
r = await old('tools/call', { name: 'get_skill', arguments: { name: first.title.toUpperCase() } });
ok('old: get_skill also takes the title', r.body.result.content[0].text.startsWith('# ' + first.title));
r = await old('tools/call', { name: 'get_skill', arguments: { name: 'bad review' } });
ok('old: get_skill finds a part of a name', r.body.result.content[0].text.startsWith('# Reply to a bad review'));
r = await old('tools/call', { name: 'get_skill', arguments: { name: 'make coffee' } });
ok('old: an unknown skill is a helpful error', r.body.result.isError === true && r.body.result.content[0].text.includes(first.name));
for (const a of [undefined, {}, { name: 5 }, { name: ' ' }, { name: '!!!' }]) {
  r = await old('tools/call', { name: 'get_skill', arguments: a });
  ok(`old: get_skill with ${JSON.stringify(a)} is an error, not a crash`, r.status === 200 && r.body.result.isError === true, r.raw);
}
r = await old('tools/call', { name: 'delete_everything', arguments: {} });
ok('old: an unknown tool is refused', r.body.error.code === -32602);
ok('old: an unknown method is refused', (await old('prompts/list')).body.error.code === -32601);
r = await old('resources/read', { uri: `skill://${newest.name}/SKILL.md` });
ok('old: resources/read gives the whole file', r.body.result.contents[0].text === newest.text);
raw = await post([{ jsonrpc: '2.0', id: 1, method: 'ping' }, { jsonrpc: '2.0', method: 'notifications/initialized' }, { jsonrpc: '2.0', id: 'b', method: 'tools/list' }], { 'MCP-Protocol-Version': '2025-03-26' });
r = await read(raw);
ok('old: several requests at once', r.body.length === 2 && r.body[1].id === 'b');

// ---- the 2026-07-28 version
r = await modern('server/discover');
ok('new: discover', r.status === 200 && r.body.result.supportedVersions[0] === NEW && 'io.modelcontextprotocol/skills' in r.body.result.capabilities.extensions && r.body.result.resultType === 'complete' && Number.isInteger(r.body.result.ttlMs) && r.body.result.cacheScope === 'public', r.raw);
ok('new: says who it is', r.body.result._meta['io.modelcontextprotocol/serverInfo'].title === 'DalesAI skills');
ok('new: the same introduction', r.body.result.instructions === intro);
r = await modern('skills/list');
ok('new: skills/list has every skill, newest first', r.body.result.skills.map((s) => s.frontmatter.name).join() === data.skills.map((s) => s.name).join());
let same = true;
for (const s of r.body.result.skills) {
  const got = (await modern('resources/read', { uri: s.uri })).body.result.contents[0];
  const bytes = Buffer.from(got.text, 'utf8');
  const front = /^---\nname: (.*)\ndescription: (.*)\n---\n/.exec(got.text);
  same &&= got.uri === s.uri && s.resources.length === 1 && s.resources[0].size === bytes.length
    && s.resources[0].digest === 'sha256:' + createHash('sha256').update(bytes).digest('hex')
    && front[1] === s.frontmatter.name && JSON.parse(front[2]) === s.frontmatter.description && s.uri.split('/').at(-2) === front[1];
}
ok('new: every file matches its size, fingerprint, name and description', same);
r = await modern('skills/get', { uri: `skill://${newest.name}/SKILL.md` });
ok('new: skills/get', r.body.result.skill.frontmatter.name === newest.name && r.body.result.ttlMs > 0);
r = await modern('skills/get', { uri: 'skill://nope/SKILL.md' });
ok('new: a skill that isn\'t there, and which one', r.status === 400 && r.body.error.code === -32602 && r.body.error.data.uri === 'skill://nope/SKILL.md');
r = await modern('resources/list');
ok('new: the list says when to use each skill', r.body.result.resources.every((x, i) => x.description === data.skills[i].description));
r = await modern('tools/call', { name: 'get_skill', arguments: { name: newest.name } });
ok('new: tools/call', r.body.result.resultType === 'complete' && r.body.result.content[0].text.startsWith('# '));
ok('new: tools/list, resources/list and templates', (await modern('tools/list')).body.result.tools.length === 2 && (await modern('resources/list')).body.result.resources.length === data.skills.length && (await modern('resources/templates/list')).body.result.resourceTemplates.length === 0);
r = await modern('nope/nope');
ok('new: an unknown method is a 404 with a reason', r.status === 404 && r.body.error.code === -32601);
for (const m of ['initialize', 'ping']) ok(`new: ${m} belongs to the old version`, (await modern(m)).status === 404);
r = await modern('tools/list', {}, { headers: { 'MCP-Protocol-Version': '2025-11-25' } });
ok('new: header and message disagree about the version', r.status === 400 && r.body.error.code === -32020);
r = await modern('tools/list', {}, { headers: { 'MCP-Protocol-Version': null } });
ok('new: version header missing', r.status === 400 && r.body.error.code === -32020);
r = await modern('tools/list', {}, { headers: { 'Mcp-Method': 'tools/call' } });
ok('new: header and message disagree about the method', r.status === 400 && r.body.error.code === -32020);
r = await modern('tools/call', { name: 'get_skill', arguments: { name: newest.name } }, { headers: { 'Mcp-Name': 'list_skills' } });
ok('new: header and message disagree about the tool', r.status === 400 && r.body.error.code === -32020);
r = await modern('tools/call', { name: 'list_skills', arguments: {} }, { headers: { 'Mcp-Name': '=?base64?' + Buffer.from('list_skills').toString('base64') + '?=' } });
ok('new: a header in base64 is read', r.status === 200, r.raw);
r = await modern('tools/list', {}, { headers: { 'MCP-Protocol-Version': '2030-01-01' }, meta: { [V]: '2030-01-01' } });
ok('new: a version from the future gets the list of versions', r.status === 400 && r.body.error.code === -32022 && r.body.error.data.supported.includes(NEW));
r = await modern('tools/list', {}, { meta: { [C]: undefined } });
ok('new: capabilities missing', r.status === 400 && r.body.error.code === -32602);

// ---- odd and hostile requests
for (const [name, body, code] of [['not JSON', '{oops', -32700], ['a number', '5', -32600], ['null', 'null', -32600], ['no version', '{"id":1,"method":"ping"}', -32600], ['empty list', '[]', -32600], ['method is a number', '{"jsonrpc":"2.0","id":1,"method":5}', -32600], ['params is a list', '{"jsonrpc":"2.0","id":1,"method":"ping","params":[1]}', -32602], ['id is null', '{"jsonrpc":"2.0","id":null,"method":"ping"}', -32600]]) {
  r = await read(await post(body));
  ok(`odd: ${name}`, r.status === 400 && r.body.error.code === code, r.raw);
}
ok('odd: too big', (await post('x'.repeat(70_000))).status === 413);
let touched = false;
r = await handle({ method: 'POST', headers: new Headers({ 'Content-Length': '9000000' }), text: async () => { touched = true; return ''; } }, load);
ok('odd: far too big isn\'t even read', r.status === 413 && !touched);
for (const name of ['__proto__', 'constructor', '../../_headers', '<script>alert(1)</script>']) {
  r = await old('tools/call', { name: 'get_skill', arguments: { name } });
  ok(`odd: a skill called ${name}`, r.body.result.isError === true);
}
for (const [origin, want] of [['https://claude.ai', 200], ['https://chatgpt.com', 200], ['http://localhost:6274', 200], ['http://evil.example', 403], ['null', 403], ['nonsense', 403]]) {
  ok(`odd: from ${origin} gives ${want}`, (await post({ jsonrpc: '2.0', id: 1, method: 'ping' }, { Origin: origin })).status === want);
}
r = await read(await post({ jsonrpc: '2.0', id: 1, method: 'tools/list' }, {}, async () => { throw new Error('secret path /x'); }));
ok('the skills file is gone: a clear error that gives nothing away', r.body.error.code === -32603 && !r.raw.includes('secret') && r.body.error.message.includes('dalesai.com/skills'));
const get = (accept, method = 'GET') => handle(new Request('https://dalesai.com/mcp', { method, headers: { Accept: accept } }), load);
r = await get('text/html,application/xhtml+xml');
ok('opened in a browser: goes to the help page', r.status === 303 && r.headers.get('location') === '/skills/files/#skills');
ok('an old app asking for a stream gets 405', (await get('text/event-stream')).status === 405 && (await get('application/json', 'DELETE')).status === 405);
r = await handle(new Request('https://dalesai.com/mcp', { method: 'OPTIONS', headers: { Origin: 'https://claude.ai' } }), load);
ok('a browser may ask first', r.status === 204 && r.headers.get('access-control-allow-methods').includes('POST'));

// ---- the way Cloudflare calls it
let reads = 0;
const env = { ASSETS: { fetch: async (u) => { reads++; return u.pathname === '/skills/files/skills.json' && u.host === 'dalesai.com' ? Response.json(data) : new Response('', { status: 404 }); } } };
const call = () => onRequest({ env, request: new Request('https://dalesai.com/mcp', { method: 'POST', body: '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' }) });
r = await read(await call()); await call(); await call();
ok('Cloudflare: reads the skills once for several requests', r.body.result.tools.length === 2 && reads === 1, `${reads} reads`);

console.log(`RESULT: ${bad ? 'FAIL' : 'PASS'} (${good}/${good + bad})`);
process.exit(bad ? 1 : 0);
