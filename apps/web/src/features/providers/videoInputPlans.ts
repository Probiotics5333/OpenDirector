import type { ModelOptions } from "../../backend/models.ts";
import type { ModelConfig, VideoInput } from "../../backend/rules.ts";

export const reference: VideoInput[] = ["image", "video", "audio"];
export const frames: VideoInput[] = ["first", "last", "pair"];
export const all: VideoInput[] = ["text", ...reference, ...frames, "continuation", "control"];

export const nativeInputs: VideoInput[] = ["text", "image", "audio", "first", "continuation"];

function knownAdapter(name: string) {
  if (["minimax-h3", "minimax-h3-ref2va"].includes(name)) return "minimax_h3";
  if (/^fasth3(-|$)/.test(name)) return "fasth3";
  if (name === "minimax-h3-fl2va" || /^pika-h3(-|$)/.test(name)) return "h3";
  return "auto";
}

export type VideoSuggestion = ModelOptions & { flags?: Record<string, boolean> };

export function genericSource(options: ModelOptions, suggestion?: VideoSuggestion) {
  if (options.videoAdapter === "standard") return "manual";
  return suggestion?.flags?.text || suggestion?.flags?.first ? "service" : "pending";
}

export function videoInputIssue(modes?: readonly VideoInput[]) {
  if (!modes) return;
  if (!modes.length) return "models.video.empty";
  if (modes.every(key => key === "audio")) return "models.video.audioOnly";
}

export function needsCompiler(options: ModelOptions) {
  return options.videoAdapter === "auto" && Boolean(options.videoInputs);
}

export function recommendVideo(id: string, flags: Record<string, boolean> = {}, choice: ModelOptions["videoAdapter"] = "auto"): ModelOptions {
  const name = id.split("/").pop()!.toLowerCase();
  const adapter = choice === "auto" ? knownAdapter(name) : choice;
  const declared = all.filter(key => flags[key] === true);
  if (adapter === "standard" || (adapter === "auto" && declared.every(key => key === "text" || key === "first")))
    return {videoAdapter: adapter, videoInputs: null};
  const native = adapter === "minimax_h3";
  const fast = !native && /^fasth3-omni(-|$)/.test(name);
  const ref = name === "minimax-h3-ref2va";
  const fl = name === "minimax-h3-fl2va";
  const defaults: VideoInput[] = native ? (ref ? ["image", "audio"] : nativeInputs)
    : fast ? reference : fl ? ["text", ...frames] : ["text", ...reference];
  return { videoAdapter: adapter, videoInputs: {
    interface: choice === "auto" ? "auto" : "h3",
    source: declared.length ? "service" : fast || native || ref || fl ? "preset" : "pending",
    sampling: "default",
    modes: declared.length ? declared.filter(key => !native || nativeInputs.includes(key)) : defaults.filter(key => flags[key] !== false),
  }};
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
  return {source: "existing" as const, modes, interface: saved.videoAdapter === "auto" ? "auto" as const : "h3" as const};
}
