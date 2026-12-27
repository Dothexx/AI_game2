/* Opus 扮演玩家的驱动器：在 vm 里跑真实前端，把画面文本经 stdin/stdout 交给外部循环。
   用法: node tools/opus_play_driver.cjs <服务端口>
   每行输入是一条玩家输入（\n 转义），输出单行 JSON：{error, ended, place, present, beats, diary} */
const fs = require('node:fs'), vm = require('node:vm'), http = require('node:http'), readline = require('node:readline');
const PORT = process.argv[2] || '8767';
const storage = new Map(), elements = new Map();
const localStorage = { getItem: k => storage.get(k) ?? null, setItem: (k, v) => storage.set(k, v), removeItem: k => storage.delete(k) };
function element(id) {
  if (!elements.has(id)) elements.set(id, { style: {}, value: '', checked: false, hidden: false, focus() {}, replaceChildren() {}, showModal() {}, close() {} });
  return elements.get(id);
}
const document = { getElementById: element, querySelector: () => element('main'), body: { style: {} }, addEventListener() {} };
async function fetchLocal(url, options = {}) {
  if (url === '/capabilities') return { ok: true, json: async () => ({ ai: true }) };
  return new Promise((resolve, reject) => {
    const body = options.body || '';
    const req = http.request({ host: '127.0.0.1', port: PORT, path: url, method: options.method || 'GET',
      headers: { ...options.headers, Origin: 'http://127.0.0.1:8767', Host: '127.0.0.1:8767', 'Content-Length': Buffer.byteLength(body) } }, res => {
      let data = ''; res.setEncoding('utf8'); res.on('data', c => data += c);
      res.on('end', () => resolve({ ok: res.statusCode === 200, json: async () => JSON.parse(data) }));
    });
    req.on('error', reject); req.end(body);
  });
}
const ctx = vm.createContext({ document, localStorage, location: { protocol: 'http:' }, structuredClone, AbortSignal, fetch: fetchLocal, console, confirm: () => true, alert() {} });
const run = s => vm.runInContext(s, ctx);
for (const f of ['events', 'game', 'chapter', 'world_events', 'scene_people', 'world_clock', 'school_story', 'vn']) run(fs.readFileSync('fate_demo/' + f + '.js', 'utf8'));
(async () => {
  await run('churchReady');
  run("state=chapterStart();cursor=0;element_dummy=0");
  element('ai').checked = true;
  // 开局画面
  const opening = run('JSON.stringify(state.log.map(b=>({who:personName(state,b.who),text:b.text})))');
  process.stdout.write(JSON.stringify({ ready: true, beats: JSON.parse(opening) }) + '\n');
  const rl = readline.createInterface({ input: process.stdin });
  for await (const line of rl) {
    const text = line.replace(/\\n/g, '\n');
    if (text === '__QUIT__') break;
    element('command').value = text;
    const before = run('state.log.length');
    try { await element('entry').onsubmit({ preventDefault() {} }); } catch (e) { /* vn.js 自己 catch */ }
    const out = run(`JSON.stringify((()=>{const s=state,news=s.log.slice(${before});return{
      error:document.getElementById('error').textContent,
      ended:s.ended,place:places[s.place],present:s.present.map(id=>personName(s,id)),worldTime:s.worldTime,
      beats:news.map(b=>({who:personName(s,b.who),text:b.text})),
      diary:s.diary.at(-1)?.event??null}})())`);
    process.stdout.write(out + '\n');
  }
  process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
