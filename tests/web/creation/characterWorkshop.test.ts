import assert from "node:assert/strict";
import test from "node:test";
import type { CharacterWorkshopData, WorkshopRun, WorkshopSegment } from "../../../apps/web/src/contracts/generated";
import {
  workshopCurrentCandidate, workshopGenerationDiscards, workshopResultAt, workshopRunIndex,
} from "../../../apps/web/src/features/canvas/workshopResults.ts";
import {
  createDocument,
  createNode,
  applyCommand,
} from "../../../apps/web/src/features/providers/model.ts";
import { referenceIssue } from "../../../apps/web/src/features/canvas/connectionPolicy.ts";
import { sameNodeData } from "../../../apps/web/src/features/canvas/dataBoundary.ts";

test("workshops retain image/video connections before opening, with explicit assembly intent", () => {
  const source = createNode("video", undefined, {
    src: "blob:source",
    media: { durationSeconds: 0.8 },
  });
  const image = createNode("image", undefined, { src: "blob:character" });
  const workshop = createNode("character_workshop");
  let doc = { ...createDocument(), nodes: [source, image, workshop] };
  for (const node of [source, image]) {
    assert.equal(referenceIssue(doc, node.id, workshop.id), null);
    doc = applyCommand(doc, {
      type: "add-edge",
      edge: { id: crypto.randomUUID(), source: node.id, target: workshop.id },
    });
  }
  const updated = doc.nodes.find((n) => n.id === workshop.id)!;
  assert.equal(updated.data.workshopSource?.src, "blob:source");
  assert.equal(updated.data.workshopImages?.[0].src, "blob:character");
  assert.ok(doc.edges.every((e) => e.intent === "assembly_input"));
  assert.equal(sameNodeData(workshop.data, updated.data), false);
  doc = applyCommand(doc, {
    type: "remove-edges",
    ids: [doc.edges.find((e) => e.source === source.id)!.id],
  });
  const removed = doc.nodes.find((n) => n.id === workshop.id)!;
  assert.equal(removed.data.workshopSource, undefined);
  assert.equal(removed.data.workshop, undefined);
  assert.equal(removed.data.workshopImages?.length, 1);
});

test("workshop inputs reject audio/text and the workshop is not a generation reference source", () => {
  const workshop = createNode("character_workshop");
  const audio = createNode("audio", undefined, {
    src: "blob:audio",
    media: { durationSeconds: 1 },
  });
  const text = createNode("text", undefined, { text: "hello" });
  const video = createNode("video");
  const doc = { ...createDocument(), nodes: [workshop, audio, text, video] };
  assert.notEqual(referenceIssue(doc, audio.id, workshop.id), null);
  assert.notEqual(referenceIssue(doc, text.id, workshop.id), null);
  assert.notEqual(referenceIssue(doc, workshop.id, video.id), null);
});

test("workshop playback keeps selected and retained runs independent of later attempts", () => {
  const source = { assetId: "src", revision: 1, fingerprint: "original", kind: "video" } as const;
  const segment: WorkshopSegment = {
    id: "s", start: 0, end: 2, intent: "replace", internalCuts: [], bindings: [], adoptedRunId: null,
  };
  const video = (id: string): WorkshopRun => ({
    id, segment, segmentId: segment.id, source, kind: "video", status: "succeeded",
    result: { ...source, assetId: id }, characters: [], modelConfigId: "model", resolution: "480p",
    generationSeconds: 4, previewTime: null, jobId: null, specId: null, prepared: null, raw: null,
    rules: "", modelFingerprint: "", analysisFingerprint: "", requestFingerprint: "",
    analysisFrames: [], analysis: "", prompt: "", error: null,
  });
  const runs: WorkshopRun[] = [
    ...["1", "2", "3", "4", "5"].map(video),
    { ...video("failed"), status: "failed", result: null },
    { ...video("hidden"), candidateHidden: true },
  ];
  const data: CharacterWorkshopData = {
    source, runs, segments: [segment], operations: {}, characters: [], duration: 2, fps: 25,
    width: 832, height: 480, analysisModelId: null, videoModelId: null, imageModelId: null,
    resolution: "480p", rules: "", export: null,
  };
  const index = workshopRunIndex(runs);
  assert.equal(index.latestVideo.get("s")?.id, "failed");
  assert.equal(workshopCurrentCandidate(data, segment, index.bySegment.get("s"))?.id, "5");
  assert.equal(workshopCurrentCandidate(data, { ...segment, selectedRunId: "2" }, index.bySegment.get("s"))?.id, "2");
  assert.deepEqual(workshopGenerationDiscards(data, "s").map(({ run }) => run.id), ["1"]);
  const split = { ...segment, id: "new", start: 1, resultClips: [{ start: 1, end: 2, runId: "hidden" }] };
  assert.equal(workshopResultAt(data, split, 1.5, index)?.asset.assetId, "hidden");
});
