// 决策日志：每拍记下「给出的候选 / 玩家实际输入 / 系统解析出的意图」。
//
// 为什么单独一个文件：src/engine/trace.ts 记的是提示词与模型原始输出，用来回放一次
// 失败的生成；这里记的是**决策三元组**，用来训练路由器。两者生命周期不同——
// trace 几天就删，决策日志是数据集。
//
// 这个模块不依赖项目里的任何东西（只用 node:fs / node:path），
// 所以可以整段粘进 src/engine/，也可以单独编译。

import fs from "node:fs";
import path from "node:path";

export interface DecisionState {
  chapter: number;
  place: string | null;
  present: string[];
  flags: string[];
  route: string | null;
  phase: string;
}

export interface DecisionRecord {
  v: 1;
  at: string;
  turn: number;
  state: DecisionState;
  /** 这一拍系统给出的一切可选项：choice id、scene:X、线程问句等。 */
  offered: string[];
  /** 玩家的原始输入（点了按钮时是对应的文案）。 */
  input: string;
  /** 玩家点的是哪个按钮；自由输入时为 null。 */
  choiceId: string | null;
  /** 系统最终认定的意图 id；解析不出来时为 null。这一项就是训练标签。 */
  resolved: string | null;
}

/** 只需要这些字段，传 GameState 进来会自动被结构类型收窄。 */
export interface StateLike {
  chapter?: number;
  present?: string[];
  flags?: string[];
  scenePlace?: string;
  canonRoute?: string;
  phase?: string;
}

export function projectState(state: StateLike): DecisionState {
  return {
    chapter: state.chapter ?? 1,
    place: state.scenePlace ?? null,
    present: [...(state.present ?? [])],
    flags: [...(state.flags ?? [])],
    route: state.canonRoute ?? null,
    phase: state.phase ?? "playing",
  };
}

export function decisionDir(dir?: string): string {
  return dir ?? process.env.DSH_DECISION_LOG ?? path.join(process.cwd(), "runtime", "decisions");
}

export function recordDecision(
  session: string,
  record: Omit<DecisionRecord, "v" | "at">,
  dir?: string,
): void {
  try {
    const target = decisionDir(dir);
    fs.mkdirSync(target, { recursive: true });
    const line = JSON.stringify({ v: 1, at: new Date().toISOString(), ...record });
    fs.appendFileSync(path.join(target, `${session}.jsonl`), `${line}\n`, "utf8");
  } catch (err) {
    console.error("决策日志写入失败", err);
  }
}

/** 离线读：给 tools 用，也方便在 node 里先看几行。 */
export function readDecisions(session: string, dir?: string): DecisionRecord[] {
  const file = path.join(decisionDir(dir), `${session}.jsonl`);
  if (!fs.existsSync(file)) return [];
  return fs
    .readFileSync(file, "utf8")
    .split("\n")
    .filter((line) => line.trim().length > 0)
    .flatMap((line) => {
      try {
        return [JSON.parse(line) as DecisionRecord];
      } catch {
        return [];
      }
    });
}

// ---------------------------------------------------------------------------
// 接进 director.ts 的位置（stepInner 里解析出 localId 之后、调用模型之前）。
// 三行，不改变任何现有行为：
//
//   const offered = (state.lastChoices ?? []).map(c => c.id);
//   if (interlude) offered.push(`scene:${interlude.id}`);
//   recordDecision(sessionId, { turn: state.turn, state: projectState(state),
//     offered, input: text, choiceId: choiceId ?? null,
//     resolved: interlude ? `interlude:${interlude.id}` : localId ?? null });
//
// sessionId 用 trace() 那一路上传的同一个值；没有就退化成 state 里的存档 id。
// 用 DSH_DECISION_LOG=<目录> 指定落盘位置，默认 <cwd>/runtime/decisions。
