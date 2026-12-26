import { useId } from "react";
import type { ModelOptions } from "../../backend/models.ts";
import type { VideoInput, VideoInputs } from "../../backend/rules.ts";
import { useT } from "../../i18n/I18nProvider.tsx";

import type { ModelConfig } from "../../backend/rules.ts";
import { type VideoSuggestion, genericSource, videoInputIssue, needsCompiler, nativeInputs, all, reference, frames, recommendVideo, displayedInputs } from "./videoInputPlans.ts";

export function VideoSummary({ options, saved, recommendation }: {
  options: ModelOptions; saved?: ModelConfig; recommendation?: VideoSuggestion;
}) {
  const t = useT();
  const plan = displayedInputs(options, saved);
  const source = plan?.source ?? genericSource(options, recommendation);
  const badge = <span data-source={source}>{t(`models.video.${source}`)}</span>;
  const summary = (message: string) => <small className="od-input-summary">{badge}{message}</small>;
  if (!plan) return summary(t("models.video.standard"));
  if (needsCompiler(options)) return summary(t("models.video.chooseCompiler"));
  const issue = videoInputIssue(plan.modes);
  if (issue) return summary(t(issue));
  const has = (keys:VideoInput[]) => keys.some(key=>plan.modes.includes(key));
  const names = [
    has(reference) ? t("generation.mode.reference") : has(["text"]) ? t("models.service.textVideo") : "",
    has(frames) && t("generation.mode.firstLast"),
    has(["continuation"]) && t("generation.mode.continuation"),
    has(["control"]) && t("generation.mode.control"),
  ].filter(Boolean);
  return summary(names.join("  ·  "));
}

export function VideoInputsEditor({ id, options, recommendation, disabled, change, refresh, saved }:{
  id: string; options: ModelOptions; recommendation?: VideoSuggestion; disabled: boolean;
  change: (patch: ModelOptions) => void; refresh: (restore?: boolean) => void; saved?: ModelConfig;
}) {
  const t = useT();
  const plan = displayedInputs(options, saved);
  const source = plan?.source ?? genericSource(options, recommendation);
  const issue = videoInputIssue(plan?.modes);
  const legacy = plan?.source === "existing";
  const h3 = Boolean(options.videoAdapter && options.videoAdapter !== "auto" && options.videoAdapter !== "standard");
  const selected = options.videoAdapter === "standard" ? "standard" :
    h3 && plan?.interface !== "auto" ? "h3" : "auto";
  const labels: Record<VideoInput, string> = {
    text: t("models.video.text"), image: t("models.video.image"), video: t("models.video.video"),
    audio: t("models.video.audio"), first: t("models.video.first"), last: t("models.video.last"),
    pair: t("models.video.pair"), continuation: t("models.video.continuation"), control: t("models.video.control"),
  };
  const sources = { existing: t("models.video.existing"), manual: t("models.video.manual"), service: t("models.video.service"),
    preset: t("models.video.preset"), pending: t("models.video.pending") };
  const native = options.videoAdapter === "minimax_h3";
  const update = (patch: Partial<VideoInputs>) => plan && !legacy && change({videoAdapter:options.videoAdapter, videoInputs:{...plan,...patch,source:"manual"}});
  const toggle = (keys: VideoInput[], checked: boolean) => update({ modes: all.filter(key =>
    keys.includes(key) ? checked : plan?.modes.includes(key)) });
  const option = (key: VideoInput) => <label key={key}><input type="checkbox" disabled={legacy} checked={plan?.modes.includes(key) ?? false}
    onChange={e=>toggle([key],e.target.checked)} />{labels[key]}</label>;
  const hintId = useId();
  const group = (key: "references" | "frames" | "continuation" | "control", keys: VideoInput[]) => {
    if (native) keys = keys.filter(key => nativeInputs.includes(key));
    if (!keys.length) return null;
    const title = t(`models.video.${key}`);
    const id = hintId + key;
    return <div className="od-input-row">
      <label>
        <input type="checkbox" disabled={legacy} aria-describedby={id} checked={keys.some(k => plan?.modes.includes(k))}
          onChange={e => toggle(keys, e.target.checked)} />
        {title}
      </label>
      <span role="tooltip" id={id}>{t(`models.video.hint.${key}`)}</span>
      {(keys.length > 1 || key === "frames") && <div role="group" aria-label={title + " · " + t("models.video.types")}>
        {keys.map(option)}
      </div>}
    </div>;
  };
  const choose = (type: string) => {
    const source = options.videoInputs;
    const flags = recommendation?.flags ??
      (source?.source === "service" ? Object.fromEntries(source.modes.map(key => [key, true])) : {});
    const choice = type === "standard" || type === "h3" ? type : "auto";
    const next = recommendVideo(id, flags, choice);
    if (choice === "h3" && h3 && source) {
      change({ videoAdapter: options.videoAdapter, videoInputs: {...source, interface: "h3"} });
      return;
    }
    if (source?.source === "manual" && next.videoInputs && choice !== "auto") {
      next.videoInputs.source = "manual";
      next.videoInputs.modes = source.modes;
    }
    change(next);
  };
  return <fieldset className="cw-video-profile od-inputs" disabled={disabled}>
    <div className="od-input-head">
      <strong>{t("models.video.interface")}</strong>
      <select aria-label={t("models.video.interface")} value={selected} onChange={e=>choose(e.target.value)}>
        <option value="auto">{t("models.video.auto")}{selected === "auto" && h3 && " · " + t("models.video.h3")}</option>
        <option value="h3">{t("models.video.h3")}</option>
        <option value="standard">{t("models.video.standard")}</option>
      </select>
    </div>
    {needsCompiler(options) && <small role="alert">{t("models.video.chooseCompiler")}</small>}
    <div className="od-input-head od-input-columns">
      <strong>{t("models.video.creation")}</strong>
      {plan && <strong>{t("models.video.types")}</strong>}
      <span data-source={source}>{sources[source]}</span>
      <button type="button" onClick={()=>refresh()}>{t("models.video.refresh")}</button>
    </div>
    {plan ? <>
      {group("references", ["text", ...reference])}
      {group("frames", frames)}
      {group("continuation", ["continuation"])}
      {group("control", ["control"])}
      {legacy && <small>{t("models.video.legacy")}</small>}
      {issue && <small role="alert">{t(issue)}</small>}
      {plan.source==="pending" && <small>{t("models.video.pendingHint")}</small>}
      {plan.source==="preset" && <small>{t("models.video.presetHint")}</small>}
      {plan.source==="manual" && <small>{t("models.video.manualHint")}</small>}
      {plan.source==="manual" && recommendation?.videoInputs?.source==="service" &&
        plan.modes.some(key=>!recommendation.videoInputs?.modes.includes(key)) &&
        <small role="status">{t("models.video.conflict")}</small>}
    </> : <small>{t("models.video.generic")}</small>}
    {(plan?.source==="manual" || legacy || selected==="standard") &&
      <div className="od-input-head"><small>{recommendation?.videoInputs ? t("models.video.latest")+" · "+recommendation.videoInputs.modes.map(k=>labels[k]).join(" / ") : ""}</small>
        <button type="button" onClick={()=>refresh(true)}>{t("models.video.restore")}</button></div>}
  </fieldset>;
}
