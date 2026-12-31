import { test } from "node:test";
import assert from "node:assert/strict";
import { displayedInputs, editInputs, supportedInputs, needsCompiler, recommendVideo, saveOptions, videoInputIssue } from "../../../apps/web/src/features/providers/videoInputPlans.ts";
import type { ModelConfig, VideoAdapter } from "../../../apps/web/src/backend/rules.ts";

test("the basic fallback is editable without guessing a reference format", () => {
  const options = recommendVideo("custom");
  assert.equal(options.videoAdapter, "standard");
  assert.equal(options.videoInputs?.interface, "auto");
  assert.equal(options.videoInputs?.source, "pending");
  assert.deepEqual(options.videoInputs?.modes, ["text", "first"]);
  const extended = editInputs("custom", options.videoInputs!, ["text", "image", "video"]);
  assert.equal(needsCompiler(extended), true);
  const confirmed = editInputs("custom", extended.videoInputs!, extended.videoInputs!.modes, "omni_references");
  assert.equal(needsCompiler(confirmed), false);
  assert.equal(confirmed.videoInputs?.source, "manual");
  assert.deepEqual(confirmed.videoInputs?.modes, ["text", "image", "video"]);
  assert.deepEqual(supportedInputs("standard"), ["text", "first"]);
  assert.ok(!supportedInputs("omni_references").includes("last"));
});

test("changing formats keeps the input draft until the user resolves conflicts", () => {
  const mixed = recommendVideo("custom", { image: true, video: true }, "omni_references");
  const basic = editInputs("custom", mixed.videoInputs, mixed.videoInputs.modes, "standard");
  assert.deepEqual(basic.videoInputs?.modes, ["image", "video"]);
  assert.equal(videoInputIssue(basic.videoInputs?.modes, basic.videoAdapter), "models.video.incompatible");
  const restored = editInputs("custom", basic.videoInputs!, basic.videoInputs!.modes, "omni_references");
  assert.equal(videoInputIssue(restored.videoInputs?.modes, restored.videoAdapter), undefined);
  assert.deepEqual(restored.videoInputs?.modes, ["image", "video"]);
});

test("rechecking an alias keeps its resolved format while manual changes replace it", () => {
  for (const format of ["magi2", "omni_references", "minimax_h3", "fasth3", "h3"] as const) {
    const checked = recommendVideo("alias", { image: true }, "auto", format);
    assert.equal(checked.videoInputs.interface, "auto");
    assert.equal(checked.videoInputs.resolvedFormat, format);
    assert.equal(checked.videoAdapter, format);
    assert.deepEqual(saveOptions(checked), { videoInputs: checked.videoInputs });
    const edited = editInputs("alias", checked.videoInputs, ["image", "text"]);
    assert.equal(edited.videoInputs?.resolvedFormat, format);
    const switched = editInputs("alias", checked.videoInputs, ["text"], "standard");
    assert.equal(switched.videoInputs?.resolvedFormat, "standard");
  }
  const unknown = recommendVideo("unknown", { image: true });
  assert.equal(unknown.videoInputs.resolvedFormat, undefined);
  assert.equal(needsCompiler(unknown), true);
  assert.equal(recommendVideo("magi2", {}, "auto", "standard").videoInputs.resolvedFormat, "standard");
  assert.equal(needsCompiler(recommendVideo("alias", { image: true }, "auto", "standard")), true);
});

test("MAGI-2 is an exact preset and declared inputs take precedence", () => {
  for (const id of ["SandAI/MAGI-2", "magi2"]) {
    assert.equal(recommendVideo(id).videoAdapter, "magi2");
    assert.equal(recommendVideo(id).videoInputs?.source, "preset");
    const options = recommendVideo(id, { image: true, text: false });
    assert.equal(options.videoInputs?.source, "service");
    assert.deepEqual(options.videoInputs?.modes, ["image"]);
  }
  assert.equal(videoInputIssue(["audio"], "magi2"), undefined);
  assert.equal(recommendVideo("custom-magi2").videoAdapter, "standard");
  assert.equal(recommendVideo("magi2", {}, "standard").videoAdapter, "standard");
});

test("mixed service declarations stay visible until the user resolves the format conflict", () => {
  const suggested = recommendVideo("magi2", { image: true, last: true });
  const { videoAdapter, videoInputs } = suggested;
  assert.equal(videoInputs.source, "service");
  assert.deepEqual(videoInputs.modes, ["image", "last"]);
  assert.equal(videoInputIssue(videoInputs.modes, videoAdapter), "models.video.incompatible");
  const confirmed = editInputs("magi2", videoInputs, videoInputs.modes, "h3", videoAdapter);
  assert.equal(videoInputIssue(confirmed.videoInputs?.modes, confirmed.videoAdapter), undefined);
  assert.deepEqual(confirmed.videoInputs?.modes, ["image", "last"]);
  const narrowed = editInputs("magi2", videoInputs, ["image"], "auto", videoAdapter);
  assert.equal(narrowed.videoInputs?.source, "manual");
  assert.equal(videoInputIssue(narrowed.videoInputs?.modes, narrowed.videoAdapter), undefined);
  assert.deepEqual(videoInputs.modes, ["image", "last"]);
});

test("MAGI-2.5 on a self-hosted service only uses MAGI fields by explicit choice", () => {
  for (const id of ["magi-2-5", "MAGI-2.5", "sand-ai/MAGI-2.5"]) {
    const automatic = recommendVideo(id);
    assert.equal(automatic.videoAdapter, "standard");
    assert.deepEqual(automatic.videoInputs.modes, ["text", "first"]);
    const manual = recommendVideo(id, {}, "magi2");
    assert.equal(manual.videoInputs.source, "manual");
    assert.deepEqual(manual.videoInputs.modes, ["text", "image", "video", "audio", "first"]);
  }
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
    assert.deepEqual(saveOptions(options), options);
    assert.equal(displayedInputs({...options,videoInputs:null},saved),null);
  }
});

test("Pika does not imply eight steps or both frame slots", () => {
  const id = "Pika-Labs/Pika-H3-Flex";
  assert.equal(recommendVideo(id).videoInputs?.sampling, "default");
  assert.deepEqual(recommendVideo(id, {pair:true}).videoInputs?.modes, ["pair"]);
  assert.equal(recommendVideo("custom", {audio: false}).videoAdapter, "standard");
  assert.equal(recommendVideo("custom", {}, "fasth3").videoInputs?.source, "manual");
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
    const plan = recommendVideo(id, flags);
    assert.equal(plan.videoAdapter, "standard");
    assert.equal(needsCompiler(plan), false);
    const declared = ["text", "first"].filter(key => flags[key]);
    assert.deepEqual(plan.videoInputs?.modes, declared.length ? declared : ["text", "first"]);
  }
});

test("rechecking and selecting the H3 family preserve the deployed request format", () => {
  for (const adapter of ["minimax_h3", "fasth3", "h3"] as const) {
    for (const choice of ["auto", "h3"] as const) {
      const checked = recommendVideo("custom", {image: true}, choice, adapter);
      assert.equal(checked.videoAdapter, adapter);
      assert.equal(checked.videoInputs.interface, choice);
      assert.equal(checked.videoInputs.source, "service");
      assert.equal(needsCompiler(checked), false);
    }
    const plan = recommendVideo("custom", {image: true}, adapter).videoInputs;
    const explicit = editInputs("custom", {...plan, interface: "auto"}, ["image"], "h3", adapter);
    assert.equal(explicit.videoAdapter, adapter);
    assert.equal(editInputs("custom", plan, ["image"], "magi2", adapter).videoAdapter, "magi2");
    assert.equal(editInputs("custom", plan, ["image"], "auto", adapter).videoAdapter, "auto");
  }
});

test("native H3 retains its request compiler on discovery and restore", () => {
  for (const id of ["MiniMaxAI/MiniMax-H3", "MiniMax-H3-Ref2VA"]) {
    assert.equal(recommendVideo(id).videoAdapter, "minimax_h3");
    const model = recommendVideo(id, { first: true, video: true });
    assert.equal(model.videoAdapter, "minimax_h3");
    assert.deepEqual(model.videoInputs.modes, ["video", "first"]);
    assert.equal(videoInputIssue(model.videoInputs.modes, model.videoAdapter), "models.video.incompatible");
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
