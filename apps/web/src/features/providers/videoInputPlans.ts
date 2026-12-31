import type { ModelOptions } from "../../backend/models.ts";
import type { ModelConfig, VideoAdapter, VideoInput, VideoInputs } from "../../backend/rules.ts";

export const reference: VideoInput[] = ["image", "video", "audio"];
export const frames: VideoInput[] = ["first", "last", "pair"];
export const all: VideoInput[] = ["text", ...reference, ...frames, "continuation", "control"];

const basic: VideoInput[] = ["text", "first"];
const mixed: VideoInput[] = ["text", ...reference, "first"];
export const nativeInputs: VideoInput[] = ["text", "image", "audio", "first", "continuation"];

function knownAdapter(name: string) {
  if (/^magi-?2$/.test(name)) return "magi2";
  if (["minimax-h3", "minimax-h3-ref2va"].includes(name)) return "minimax_h3";
  if (/^fasth3(-|$)/.test(name)) return "fasth3";
  if (name === "minimax-h3-fl2va" || /^pika-h3(-|$)/.test(name)) return "h3";
  return "auto";
}

export type VideoSuggestion = ModelOptions & { flags?: Record<string, boolean> };

export type RequestFormat = VideoInputs["interface"];

export function formatOf(adapter: VideoAdapter = "auto"): RequestFormat {
  if (adapter === "minimax_h3" || adapter === "fasth3" || adapter === "fasth3_dual") return "h3";
  return adapter;
}

export function supportedInputs(adapter: VideoAdapter = "auto") {
  if (adapter === "standard") return basic;
  if (adapter === "magi2" || adapter === "omni_references") return mixed;
  if (adapter === "minimax_h3") return nativeInputs;
  return all;
}

export function videoInputIssue(modes?: readonly VideoInput[], adapter?: VideoAdapter) {
  if (!modes) return;
  if (!modes.length) return "models.video.empty";
  if (modes.some(key => !supportedInputs(adapter).includes(key))) return "models.video.incompatible";
  if (adapter === "magi2") return;
  if (modes.every(key => key === "audio") ||
      (adapter === "omni_references" && modes.includes("audio") && !modes.some(key => key === "image" || key === "video")))
    return "models.video.audioOnly";
}

export function needsCompiler(options: ModelOptions) {
  return options.videoAdapter === "auto" && Boolean(options.videoInputs?.modes.some(mode => !basic.includes(mode)));
}

function fallback(modes: VideoInput[]): VideoAdapter {
  return modes.every(mode => basic.includes(mode)) ? "standard" : "auto";
}

function resolve(id: string, choice: VideoAdapter, modes: VideoInput[], current?: VideoAdapter): VideoAdapter {
  if (current && current !== "auto" && current !== "fasth3_dual") {
    if (choice === "auto") return current === "standard" ? fallback(modes) : current;
    if (choice === formatOf(current)) return current;
  }
  if (choice !== "auto") return choice;
  const known = knownAdapter(id.split("/").pop()!.toLowerCase());
  return known === "auto" ? fallback(modes) : known;
}

function defaultInputs(name: string, adapter: VideoAdapter): VideoInput[] {
  if (adapter === "minimax_h3") return name === "minimax-h3-ref2va" ? ["image", "audio"] : nativeInputs;
  if (adapter === "fasth3" && /^fasth3-omni(-|$)/.test(name)) return reference;
  if (adapter === "h3" && name === "minimax-h3-fl2va") return ["text", ...frames];
  if (adapter === "h3" || adapter === "fasth3") return ["text", ...reference];
  return supportedInputs(adapter);
}

function withFormat(plan: VideoInputs, adapter: VideoAdapter) {
  const resolvedFormat = adapter === "auto" || adapter === "fasth3_dual" ? undefined : adapter;
  return { videoInputs: { ...plan, resolvedFormat }, videoAdapter: adapter };
}

export function saveOptions(options: ModelOptions): ModelOptions {
  if (!options.videoInputs?.resolvedFormat) return options;
  const { videoAdapter, ...selection } = options;
  return selection;
}

export function recommendVideo(id: string, flags: Record<string, boolean> = {}, choice: VideoAdapter = "auto",
  current?: VideoAdapter): { videoAdapter: VideoAdapter; videoInputs: VideoInputs } {
  const name = id.split("/").pop()!.toLowerCase();
  const declared = all.filter(key => flags[key] === true);
  const adapter = resolve(id, choice, declared, current);
  const defaults = defaultInputs(name, adapter);
  const modes = declared.length ? declared : defaults.filter(key => flags[key] !== false);
  const source = declared.length ? "service" : choice !== "auto" ? "manual"
    : knownAdapter(name) === "auto" ? "pending" : "preset";
  return withFormat({ interface: formatOf(choice), source, sampling: "default", modes }, adapter);
}

export function editInputs(id: string, plan: VideoInputs, modes: VideoInput[], choice = plan.interface, current?: VideoAdapter): ModelOptions {
  const keep = choice === plan.interface || choice === "h3";
  const adapter = resolve(id, choice, modes, keep ? plan.resolvedFormat ?? current : undefined);
  return withFormat({ ...plan, interface: choice, source: "manual", modes }, adapter);
}

export function displayedInputs(options: ModelOptions, saved?: ModelConfig) {
  if (options.videoInputs !== undefined) return options.videoInputs;
  if (!saved || saved.videoAdapter !== options.videoAdapter) return;
  const rules = saved.inputRules;
  if (rules.videoInputs) return rules.videoInputs;
  const modes: VideoInput[] = ["text"];
  if (rules.videoModes.includes("reference")) {
    if (rules.maxImages) modes.push("image");
    if (rules.maxVideos) modes.push("video");
    if (rules.maxAudios) modes.push("audio");
  }
  if (rules.videoModes.includes("first_frame"))
    modes.push(saved.videoAdapter === "fasth3_dual" ? "pair" : "first");
  if (rules.videoModes.includes("continuation")) modes.push("continuation");
  if (rules.videoModes.includes("control")) modes.push("control");
  const legacyFormat: RequestFormat = rules.profile === "standard-video" ? "standard" : formatOf(saved.videoAdapter);
  return {source: "existing" as const, modes, interface: legacyFormat, sampling: "default" as const};
}
