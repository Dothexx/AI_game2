/* 教会章第二版金标。训练多几种说法，留出是另一批说法。不覆盖第一版的 jsonl。 */

const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const root = path.join(__dirname, '..');
const context = {console, structuredClone};
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(root, 'fate_demo/game.js'), 'utf8'), context);
vm.runInContext(fs.readFileSync(path.join(root, 'fate_demo/chapter.js'), 'utf8'), context);
const vn = fs.readFileSync(path.join(root, 'fate_demo/vn.js'), 'utf8');
const start = vn.indexOf('function sameVal');
const end = vn.indexOf("$('entry').onsubmit");
vm.runInContext(vn.slice(start, end) + '\nthis.frameDelta=frameDelta;', context);

const chains = [
  {
    id: 'guard',
    prefix: [],
    train: [
      '答应契约',
      '我们约定在教会会合',
      '我去教会，Saber 留在仓库',
      '我等她赴约',
      '告诉 Saber 我听到了两声钟',
      '问神父为什么锁门',
      '我来守门',
    ],
    more: [
      ['签订契约', '我愿意缔结契约', '我们缔结契约'],
      ['我们约好在教会会合', '约好在教会见面'],
      ['我前往教会，Saber 留在仓库', '我独自去教会，Saber 留在仓库', '我去教会', '我自己前往教会'],
      ['我在这里等她赴约', '留在门前等她'],
      ['告诉 Saber 钟响过两声', '把两声钟告诉 Saber'],
      ['问神父锁门的原因', '问神父地下室的锁'],
      ['我保护入口', '我来掩护门口'],
    ],
    hold: [
      '我决定缔结契约',
      '跟她约好在教会会合',
      '我赶到教会，Saber 留在仓库',
      '等她来赴约',
      '告诉 Saber 那两声钟响过',
      '向神父问锁门的理由',
      '我掩护这扇门',
    ],
  },
  {
    id: 'open',
    prefix: ['答应契约', '我们约定在教会会合'],
    train: [
      '请 Saber 先去教会，我留下等她的消息',
      '我去教会',
      '问神父钟声意味着什么',
      '打开门',
    ],
    more: [
      ['让 Saber 去教会，我留下', '请剑士前往教会，我留在仓库'],
      ['我前往教会', '我赶到教会'],
      ['问神父第二声钟', '问神父关于钟的事'],
      ['推门', '我去开门'],
    ],
    hold: [
      '派剑士前往教会，我留在原地',
      '我出发去教会',
      '问神父那两声钟',
      '推开门',
    ],
  },
];

function play(state, text) {
  const next = context.chapterTurn(state, text);
  const frames = next.log.slice(state.log.length + 1).filter(beat => beat.route);
  if (!frames.length) throw new Error(text + ' 没有进入手写块');
  const beats = frames.map((beat, index) => ({
    who: beat.who,
    delta: context.frameDelta(beat.route.before, beat.graph, index === frames.length - 1),
  }));
  return {state: next, before: frames[0].route.before, after: frames.at(-1).graph, beats};
}

function sign(graph) {
  const people = {};
  for (const [who, fields] of Object.entries(graph.people)) {
    people[who] = {place: fields.place, affinity: fields.affinity ?? 0};
  }
  const knowledge = {};
  for (const [who, facts] of Object.entries(graph.knowledge || {})) knowledge[who] = [...facts].sort();
  return JSON.stringify({
    place: graph.place,
    present: [...graph.present].sort(),
    people,
    knowledge,
    promise: graph.promise,
    contract: !!graph.contract,
    ended: !!graph.ended,
    clues: graph.clues,
    events: [...(graph.events || [])].sort(),
  });
}

function effects(beats) {
  return JSON.stringify(beats.map(beat => beat.delta).filter(delta =>
    delta.set.length || delta.add.length || delta.affinity.length));
}

function replay(commands) {
  let state = context.chapterStart();
  const rows = [];
  for (const text of commands) {
    const turn = play(state, text);
    rows.push(turn);
    state = turn.state;
  }
  return {state, rows};
}

const train = [];
const holdout = [];
for (const chain of chains) {
  const base = replay(chain.prefix);
  const prefix = base.state;
  let state = prefix;
  const trainedRows = [];
  chain.train.forEach((text, index) => {
    const turn = play(state, text);
    trainedRows.push(turn);
    train.push({
      id: chain.id + '-' + String(index + 1).padStart(2, '0'),
      chain: chain.id,
      text,
      before: turn.before,
      after: turn.after,
      beats: turn.beats,
    });
    state = turn.state;
  });
  chain.more.forEach((texts, index) => {
    let held = prefix;
    for (let step = 0; step < index; step++) held = play(held, chain.train[step]).state;
    texts.forEach((text, extra) => {
      const turn = play(held, text);
      const sameState = sign(turn.after) === sign(trainedRows[index].after);
      const sameEffects = effects(turn.beats) === effects(trainedRows[index].beats);
      if (!sameState || !sameEffects) {
        console.error(chain.id, 'more', index + 1, text);
        console.error('state', sameState, 'effects', sameEffects);
        console.error('train', effects(trainedRows[index].beats));
        console.error('more', effects(turn.beats));
        process.exit(1);
      }
      train.push({
        id: chain.id + '-' + String(index + 1).padStart(2, '0') + 'b' + String(extra + 1),
        chain: chain.id,
        text,
        before: turn.before,
        after: turn.after,
        beats: turn.beats,
      });
    });
  });
  chain.hold.forEach((text, index) => {
    let held = prefix;
    for (let step = 0; step < index; step++) held = play(held, chain.train[step]).state;
    const turn = play(held, text);
    const sameState = sign(turn.after) === sign(trainedRows[index].after);
    const sameEffects = effects(turn.beats) === effects(trainedRows[index].beats);
    if (!sameState || !sameEffects) {
      console.error(chain.id, index + 1, text);
      console.error('state', sameState, 'effects', sameEffects);
      console.error('train', effects(trainedRows[index].beats));
      console.error('hold', effects(turn.beats));
      process.exit(1);
    }
    holdout.push({
      id: chain.id + '-' + String(index + 1).padStart(2, '0'),
      chain: chain.id,
      text,
      before: turn.before,
      after: turn.after,
      beats: turn.beats,
    });
  });
}

const dir = path.join(root, 'data', 'church_delta');
fs.mkdirSync(dir, {recursive: true});
const dump = rows => rows.map(row => JSON.stringify(row)).join('\n') + '\n';
fs.writeFileSync(path.join(dir, 'train_v2.jsonl'), dump(train));
fs.writeFileSync(path.join(dir, 'holdout_v2.jsonl'), dump(holdout));
console.log('train ' + train.length + ', holdout ' + holdout.length);
