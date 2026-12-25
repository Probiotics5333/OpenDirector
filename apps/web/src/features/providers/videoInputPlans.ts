import type { ModelOptions } from "../../backend/models.ts";
import type { ModelConfig, VideoInput } from "../../backend/rules.ts";

export const reference: VideoInput[] = ["image", "video", "audio"];
export const frames: VideoInput[] = ["first", "last", "pair"];
export const all: VideoInput[] = ["text", ...reference, ...frames, "continuation", "control"];

export const nativeInputs: VideoInput[] = ["text", "image", "audio", "first", "continuation"];

export function recommendVideo(id: string, flags: Record<string, boolean> = {}, force = false, savedNative = false): ModelOptions {
  const name = id.split("/").pop()!.toLowerCase();
  const native = savedNative || name === "minimax-h3" || name === "minimax-h3-ref2va";
  const known = native || /^(minimax-h3|fasth3|pika-h3)(-|$)/.test(name);
  const declared = all.filter(key => flags[key] === true);
  if (!known && !force && declared.every(key => key === "text" || key === "first"))
    return {videoAdapter: "auto", videoInputs: null};
  const fast = name === "fasth3-omni" || name.startsWith("fasth3-omni-");
  const ref = name === "minimax-h3-ref2va";
  const fl = name === "minimax-h3-fl2va";
  const defaults: VideoInput[] = native ? (ref ? ["image", "audio"] : nativeInputs)
    : fast ? reference : fl ? ["text", ...frames] : ["text", ...reference];
  return { videoAdapter: native ? "minimax_h3" : "fasth3", videoInputs: {
    interface: force ? "h3" : "auto",
    source: declared.length ? "service" : fast || native || ref || fl ? "preset" : "pending",
    sampling: fast && !native ? "eight" : "default",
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
