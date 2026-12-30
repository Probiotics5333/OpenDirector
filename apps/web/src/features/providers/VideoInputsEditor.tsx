import { useId, useRef } from "react";
import type { ModelOptions } from "../../backend/models.ts";
import type { VideoInput, ModelConfig } from "../../backend/rules.ts";
import { useT } from "../../i18n/I18nProvider.tsx";

import {
  all, displayedInputs, editInputs, formatOf, frames, needsCompiler, recommendVideo,
  reference, supportedInputs, videoInputIssue, type RequestFormat, type VideoSuggestion,
} from "./videoInputPlans.ts";

const formats: RequestFormat[] = ["auto", "standard", "omni_references", "magi2", "h3"];

export function VideoSummary({ options, saved }: {
  options: ModelOptions; saved?: ModelConfig;
}) {
  const t = useT();
  const plan = displayedInputs(options, saved);
  const source = plan?.source ?? "pending";
  const badge = <span data-source={source}>{t(`models.video.${source}`)}</span>;
  const summary = (message: string) => <small className="od-input-summary">{badge}{message}</small>;
  if (!plan) return summary(t("models.video.standard"));
  if (needsCompiler(options)) return summary(t("models.video.chooseCompiler"));
  const issue = videoInputIssue(plan.modes, options.videoAdapter);
  if (issue) return summary(t(issue));
  const has = (keys:VideoInput[]) => keys.some(key=>plan.modes.includes(key));
  const names = [
    has(["text", ...reference]) && t("generation.mode.reference"),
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
  const plan = displayedInputs(options, saved) ?? recommendVideo(id).videoInputs;
  const existing = plan.source === "existing";
  const basicLegacy = existing && saved?.inputRules.profile === "standard-video";
  const legacy = existing && !basicLegacy;
  const selected = basicLegacy ? "auto" : plan.interface;
  const resolved = basicLegacy ? "standard" : legacy ? "h3" : formatOf(options.videoAdapter);
  const unresolved = needsCompiler(options);
  const issue = videoInputIssue(plan.modes, options.videoAdapter);
  const details = useRef<HTMLDetailsElement>(null);
  const formatPicker = useRef<HTMLSelectElement>(null);
  const fallback = selected === "auto" && resolved === "standard";
  const supported = fallback ? all : supportedInputs(options.videoAdapter);
  const incompatible = plan.modes.filter(key => !supported.includes(key));
  const labels: Record<VideoInput, string> = {
    text: t("models.video.text"), image: t("models.video.image"), video: t("models.video.video"),
    audio: t("models.video.audio"), first: t("models.video.first"), last: t("models.video.last"),
    pair: t("models.video.pair"), continuation: t("models.video.continuation"), control: t("models.video.control"),
  };
  const toggle = (keys: VideoInput[], checked: boolean) => {
    if (legacy) return;
    const modes = all.filter(key => keys.includes(key) ? checked : plan.modes.includes(key));
    change(editInputs(id, { ...plan, source: "manual" }, modes, selected, options.videoAdapter));
  };
  const option = (key: VideoInput) => (
    <label key={key}>
      <input type="checkbox" disabled={legacy || !supported.includes(key)}
        checked={plan.modes.includes(key)} onChange={e => toggle([key], e.target.checked)} />
      {labels[key]}
    </label>
  );
  const hintId = useId();
  const group = (key: "references" | "frames" | "continuation" | "control", keys: VideoInput[]) => {
    const title = t(`models.video.${key}`);
    const allowed = keys.filter(k => supported.includes(k));
    return <div className="od-input-row">
      <label>
        <input type="checkbox" disabled={legacy || !allowed.length} aria-describedby={hintId + key}
          checked={keys.some(k => plan.modes.includes(k))} onChange={e => toggle(allowed, e.target.checked)} />
        {title}
      </label>
      <span role="tooltip" id={hintId + key}>{t(`models.video.hint.${key}`)}</span>
      {keys.length > 1 && <div role="group" aria-label={title + " · " + t("models.video.types")}>
        {keys.map(option)}
      </div>}
    </div>;
  };
  const choose = (format: RequestFormat) => {
    if (plan.source === "existing" || plan.source === "pending") {
      change(recommendVideo(id, recommendation?.flags, format, format === "h3" ? options.videoAdapter : undefined));
      return;
    }
    change(editInputs(id, plan, plan.modes, format, options.videoAdapter));
  };
  const showFormat = () => {
    if (details.current) details.current.open = true;
    formatPicker.current?.focus();
  };
  const latest = recommendation?.videoInputs;
  return <fieldset className="cw-video-profile od-inputs" disabled={disabled}>
    <div className="od-input-head od-input-columns">
      <strong>{t("models.video.creation")}</strong>
      <strong>{t("models.video.types")}</strong>
      <span data-source={plan.source}>{t(`models.video.${plan.source}`)}</span>
      <button type="button" onClick={() => refresh()}>{t("models.video.refresh")}</button>
    </div>
    {group("references", ["text", ...reference])}
    {group("frames", frames)}
    {group("continuation", ["continuation"])}
    {group("control", ["control"])}
    {unresolved ? <div className="od-input-head od-format-warning" role="alert">
      <small>{t("models.video.chooseCompiler")}</small>
      <button type="button" onClick={showFormat}>{t("models.video.chooseFormat")}</button>
    </div> : incompatible.length ? <div className="od-input-head od-format-warning" role="alert">
      <small>{t("models.video.incompatible")} {incompatible.map(key => labels[key]).join(" / ")}</small>
      <button type="button" onClick={() => toggle(incompatible, false)}>{t("models.video.removeIncompatible")}</button>
    </div> : issue ? <small role="alert">{t(issue)}</small> : <>
      {legacy && <small>{t("models.video.legacy")}</small>}
      {basicLegacy && <small>{t("models.video.basicLegacy")}</small>}
      {plan.source === "pending" && <small>{t("models.video.pendingHint")}</small>}
      {plan.source === "preset" && <small>{t("models.video.presetHint")}</small>}
      {plan.source === "manual" && <small>{t("models.video.manualHint")}</small>}
    </>}
    {(plan.source === "manual" || existing || selected !== "auto") &&
      <div className="od-input-head">
        <small>{latest?.source === "service" && <>
          {t("models.video.latest")} · {latest.modes.map(k => labels[k]).join(" / ")}
          {plan.modes.some(key => !latest.modes.includes(key)) && <span role="status">{t("models.video.conflict")}</span>}
        </>}</small>
        <button type="button" onClick={() => refresh(true)}>{t("models.video.restore")}</button>
      </div>}
    <details className="od-video-format" ref={details}>
      <summary>{t("models.video.advanced")}</summary>
      <div className="od-input-head">
        <strong>{t("models.video.interface")}</strong>
        <select ref={formatPicker} aria-label={t("models.video.interface")} value={selected}
          onChange={e => choose(e.target.value as RequestFormat)}>
          {formats.map(key => <option value={key} key={key}>{t(`models.video.${key}`)}</option>)}
        </select>
      </div>
      <small>
        {!existing && selected === "auto" && resolved !== "auto" && t(fallback ? "models.video.fallback" : "models.video.matched",
          { format: t(`models.video.${resolved}`) })} {t(`models.video.format.${resolved}`)}
      </small>
    </details>
  </fieldset>;
}
