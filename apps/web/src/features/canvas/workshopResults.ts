import type {
  CharacterWorkshopData,
  WorkshopRun,
  WorkshopSegment,
} from "../../contracts/generated";

export function workshopCandidates(data: CharacterWorkshopData, segmentId: string, videoOnly = false) {
  return data.runs
    .filter((run) => run.segmentId === segmentId && !run.keyframeOnly && run.kind !== "prompt")
    .map((run, index) => ({ run, number: run.candidateNumber ?? index + 1 }))
    .filter(({ run }) => !run.candidateHidden && (!videoOnly || run.kind === "video"))
    .sort((a, b) => a.number - b.number);
}

export function workshopGenerationDiscards(
  data: CharacterWorkshopData,
  segmentId: string,
  consumedId?: string,
  videoOnly = false,
  excluded?: ReadonlySet<string>,
) {
  const candidates = workshopCandidates(data, segmentId, videoOnly)
    .filter(({ run }) => run.id !== consumedId && !excluded?.has(run.id));
  const failed = candidates.filter(({ run }) =>
    !run.result && ["failed", "cancelled"].includes(run.status) &&
    run.error !== "workshop_binding_conflict",
  );
  const removed = new Set(failed.map(({ run }) => run.id));
  const remaining = candidates.filter(({ run }) => !removed.has(run.id));
  remaining.sort((a, b) => Number(!!a.run.result) - Number(!!b.run.result) || a.number - b.number);
  return [...failed, ...remaining.slice(0, Math.max(0, remaining.length + 1 - 5))]
    .filter(({ run }) => run.result);
}

export function sameWorkshopBindings(a: WorkshopSegment, b: WorkshopSegment) {
  const identity = (segment: WorkshopSegment) => segment.bindings.map(
    ({ id, label, characterId, anchors }) => [id, label, characterId, anchors],
  );
  return JSON.stringify(identity(a)) === JSON.stringify(identity(b));
}

export function workshopResultClips(segment: WorkshopSegment) {
  if (segment.intent === "keep")
    return [{ start: segment.start, end: segment.end, runId: null }];
  if (segment.adoptedRunId)
    return [
      { start: segment.start, end: segment.end, runId: segment.adoptedRunId },
    ];
  return segment.resultClips ?? [];
}
export function workshopResultReady(segment: WorkshopSegment) {
  let end = segment.start;
  for (const clip of workshopResultClips(segment)) {
    if (Math.abs(clip.start - end) > 1e-6) return false;
    end = clip.end;
  }
  return Math.abs(end - segment.end) < 1e-6;
}
export function isWorkshopVideoCandidate(
  run: WorkshopRun,
  segment: WorkshopSegment,
  source: CharacterWorkshopData["source"],
) {
  return (
    !!source &&
    run.segmentId === segment.id &&
    run.kind === "video" &&
    run.status === "succeeded" &&
    run.result?.kind === "video" &&
    run.source.assetId === source.assetId &&
    run.source.revision === source.revision &&
    run.source.fingerprint === source.fingerprint &&
    run.segment.start === segment.start &&
    run.segment.end === segment.end
  );
}

export function workshopCurrentCandidate(
  data: CharacterWorkshopData,
  segment: WorkshopSegment,
) {
  if (segment.intent === "keep" || segment.adoptedRunId || segment.resultClips != null)
    return undefined;
  for (let i = data.runs.length - 1; i >= 0; i--) {
    const run = data.runs[i]!;
    if ((segment.selectedRunId ? run.id === segment.selectedRunId : !run.candidateHidden) &&
        isWorkshopVideoCandidate(run, segment, data.source)) return run;
  }
}

export function workshopPlaybackResult(data: CharacterWorkshopData, segment: WorkshopSegment) {
  const retained = workshopResultAt(data, segment, segment.start);
  return retained?.asset ?? workshopCurrentCandidate(data, segment)?.result;
}

export function workshopLastFrame(segment: WorkshopSegment, fps: number) {
  return Math.max(segment.start, (Math.ceil(segment.end * fps - 1e-6) - 1) / fps);
}

export function workshopResultAt(
  data: CharacterWorkshopData,
  segment: WorkshopSegment,
  time: number,
) {
  const local = Math.max(segment.start, Math.min(segment.end - 1e-7, time));
  const clip = workshopResultClips(segment).find(
    (c) => local >= c.start && local < c.end,
  );
  if (!clip) return undefined;
  const run = clip.runId
    ? data.runs.find((r) => r.id === clip.runId)
    : undefined;
  const asset = clip.runId ? run?.result : data.source;
  return asset
    ? {
        asset,
        offset: run?.segment.start ?? 0,
        start: clip.start,
        end: clip.end,
        key: `${asset.assetId}:${clip.start}:${clip.end}`,
      }
    : undefined;
}
