import { test } from "node:test";
import assert from "node:assert/strict";
import { displayedInputs, genericSource, needsCompiler, recommendVideo, videoInputIssue } from "../../../apps/web/src/features/providers/videoInputPlans.ts";
import type { ModelConfig, VideoAdapter } from "../../../apps/web/src/backend/rules.ts";

test("generic model source is visible without turning discovery into an H3 plan", () => {
  const options = recommendVideo("custom");
  assert.equal(genericSource(options), "pending");
  assert.equal(genericSource(options, { flags: {} }), "pending");
  assert.equal(genericSource(options, { flags: { text: false, first: true } }), "service");
  assert.equal(genericSource(options, { flags: { text: true } }), "service");
  assert.equal(genericSource({ videoAdapter: "standard" }, { flags: { first: true } }), "manual");
  assert.equal(options.videoInputs, null);
});

test("an audio-only video selection cannot be saved", () => {
  assert.equal(videoInputIssue([]), "models.video.empty");
  assert.equal(videoInputIssue(["audio"]), "models.video.audioOnly");
  assert.equal(videoInputIssue(["image", "audio"]), undefined);
  assert.equal(videoInputIssue(["video", "audio"]), undefined);
  assert.equal(videoInputIssue(["continuation"]), undefined);
  assert.equal(videoInputIssue(undefined), undefined);
});

test("legacy modes follow the saved profile without changing save options", () => {
  for (const adapter of ["standard", "auto", "fasth3", "fasth3_dual", "minimax_h3"] as VideoAdapter[]) {
    const options = {videoAdapter: adapter};
    const saved = {videoAdapter: adapter, inputRules: {
      videoModes: adapter === "standard" ? ["first_frame"] : adapter === "fasth3" ? ["reference"] : ["reference", "first_frame"],
      maxImages: 9, maxVideos: adapter === "minimax_h3" ? 0 : 3, maxAudios: 3,
    }} as ModelConfig;
    const modes = displayedInputs(options, saved)!.modes;
    assert.equal(modes.includes("pair"), adapter === "fasth3_dual");
    assert.equal(modes.includes("first"), !["fasth3", "fasth3_dual"].includes(adapter));
    assert.equal(modes.includes("video"), !["standard", "minimax_h3"].includes(adapter));
    assert.deepEqual(options, {videoAdapter:adapter});
    assert.equal(displayedInputs({...options,videoInputs:null},saved),null);
  }
});

test("Pika does not imply eight steps or both frame slots", () => {
  const id = "Pika-Labs/Pika-H3-Flex";
  assert.equal(recommendVideo(id).videoInputs?.sampling, "default");
  assert.deepEqual(recommendVideo(id, {pair:true}).videoInputs?.modes, ["pair"]);
  assert.equal(recommendVideo("custom", {audio: false}).videoAdapter, "auto");
  assert.equal(recommendVideo("custom", {}, "fasth3").videoInputs?.source,"pending");
});

test("custom deployments retain a continuation-only declaration without upgrading generic inputs", () => {
  const id = "my-deployed-model";
  const options = recommendVideo(id, { continuation: true });
  assert.equal(options.videoAdapter, "auto");
  assert.equal(needsCompiler(options), true);
  assert.equal(options.videoInputs?.source, "service");
  assert.deepEqual(displayedInputs(options)?.modes, ["continuation"]);
  const generic: Record<string, boolean>[] = [
    {}, { continuation: false }, { text: true }, { first: true },
    { text: true, first: true, continuation: false },
  ];
  for (const flags of generic) {
    assert.deepEqual(recommendVideo(id, flags), { videoAdapter: "auto", videoInputs: null });
  }
});

test("native H3 retains its request compiler on discovery and restore", () => {
  for (const id of ["MiniMaxAI/MiniMax-H3", "MiniMax-H3-Ref2VA"]) {
    assert.equal(recommendVideo(id).videoAdapter, "minimax_h3");
    const model = recommendVideo(id, { first: true, video: true });
    assert.equal(model.videoAdapter, "minimax_h3");
    assert.deepEqual(model.videoInputs?.modes, ["first"]);
  }
  assert.equal(recommendVideo("custom", {}, "minimax_h3").videoAdapter, "minimax_h3");
  assert.equal(recommendVideo("FastH3-Omni", { first: true }).videoAdapter, "fasth3");
});

test("capability flags cannot choose a compiler for a custom deployment", () => {
  for (const id of ["custom", "MiniMax-H3-Turbo"]) {
    for (const mode of ["image", "continuation"] as const) {
      const flags = { [mode]: true };
      assert.equal(needsCompiler(recommendVideo(id, flags)), true);
      for (const adapter of ["h3", "minimax_h3", "fasth3"] as const) {
        const selected = recommendVideo(id, flags, adapter);
        assert.equal(selected.videoAdapter, adapter);
        assert.equal(needsCompiler(selected), false);
        assert.deepEqual(selected.videoInputs?.modes, [mode]);
      }
    }
  }
});

test("new Pika and manually selected H3 use mode-based requests and server sampling", () => {
  for (const model of [recommendVideo("Pika-Labs/Pika-H3-Flex"), recommendVideo("My-H3", {}, "h3")]) {
    assert.equal(model.videoAdapter, "h3");
    assert.equal(model.videoInputs?.sampling, "default");
    assert.deepEqual(model.videoInputs?.modes, ["text", "image", "video", "audio"]);
  }
  assert.equal(recommendVideo("FastH3-Omni").videoInputs?.sampling, "default");
  assert.equal(recommendVideo("Pika-Labs/Pika-H3-Flex", {}, "fasth3").videoAdapter, "fasth3");
});
