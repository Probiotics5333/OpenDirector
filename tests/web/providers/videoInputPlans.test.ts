import { test } from "node:test";
import assert from "node:assert/strict";
import { displayedInputs, recommendVideo } from "../../../apps/web/src/features/providers/videoInputPlans.ts";
import type { ModelConfig, VideoAdapter } from "../../../apps/web/src/backend/rules.ts";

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
  assert.equal(recommendVideo("custom", {}, true).videoInputs?.source,"pending");
});

test("custom deployments retain a continuation-only declaration without upgrading generic inputs", () => {
  const id = "my-deployed-model";
  const options = recommendVideo(id, { continuation: true });
  assert.equal(options.videoAdapter, "fasth3");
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
    const model = recommendVideo(id, { first: true, video: true }, true);
    assert.equal(model.videoAdapter, "minimax_h3");
    assert.deepEqual(model.videoInputs?.modes, ["first"]);
  }
  assert.equal(recommendVideo("custom", {}, false, true).videoAdapter, "minimax_h3");
  assert.equal(recommendVideo("FastH3-Omni", { first: true }).videoAdapter, "fasth3");
});
