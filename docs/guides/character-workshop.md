# Character Replacement Workshop

[中文](character-workshop.zh-CN.md)

Create **Character Replacement Workshop** from the canvas creation menu. Connect image and video nodes before opening it, or import media inside the workshop. Connections retain project assets and never start generation.

Open the workbench using the fixed **Open workshop** footer, or double-click its preview. Double-clicking the title still renames the node.

The workshop shares the timeline's neutral palette. Scene detection, keep, generation and export controls sit below the videos. A selection icon stays in the source player's upper left. A source replacement icon appears in its upper right on hover; it also selects the initial source video. Use **Add character card (multiple images)** in the sidebar for character references. Hover over buttons for short descriptions.

Split and merge icons share the scene-detection command row. The binding strip sits directly below the two tracks; model, resolution and additional-rule settings remain visible. Analysis and prompt headings stay at the bottom, each independently opening downward or in a large text dialog. Bindings retain target selection, anchor thumbnails/time buttons and removal. Clicking an anchor returns to its annotated frame.

Bindings show a thumbnail-equipped Source character A → target character relationship. Click the source button to visit its selected anchor, choose the target through its thumbnail selector, or remove the binding with the small cross. Ruler dots represent individual anchors; clicking a dot seeks to that frame and highlights its binding. With multiple anchors, the source button's tooltip follows the selected anchor. The prompt language button appears on the expanded heading and in the large prompt dialog.

The empty source offers **Add from asset library** and **Upload locally**. Hovering over a character card reveals a plus icon for library reference images and an upload icon for local images. Overlay buttons use translucent black backgrounds and brighten their icons on hover. Compact playback controls appear over hovered video surfaces, supporting play, seeking, mute and fullscreen; keyboard focus can also reveal them.

Playback and seeking controls appear inside the source video. Both bottom lanes align to source time: click a segment to select it, scrub the ruler or drag the playhead while playing or paused. Scrubbing pauses playback. Playback continues into the next segment when it has a video candidate, adopted result, or an explicitly kept source. Otherwise it stops on the current segment’s last frame. After clicking a track, Left/Right moves one frame per press; holding a key continues stepping. Model, resolution and requirement controls stay visible at the bottom. Long character lists scroll within their own area, and the result header contains the candidate selector and adoption controls.

After **Select person**, drag within the actual video picture. Selection pauses playback and uses its own input layer; releasing outside the picture clamps the box to video bounds. Analysis, anchor frames and generation references stay inside the selected `[start, end)` interval, and prompts do not continue actions from adjacent segments. After a sampling or prompt correction, use **Generate current segment** to create a new candidate; **Resume task** retains the original execution snapshot.

1. Import a source video and run scene detection. PySceneDetect's AdaptiveDetector proposes cuts; short brightness flashes are filtered conservatively. Intervals shorter than 0.5 seconds are merged with a neighbor, keeping internal cuts and all footage. The effective video stream must be at least 0.5 seconds. Detection can split long intervals to fit the selected model; choose the model before detecting when its maximum duration matters.
2. Add a character with one or several images. Select a primary reference, rename the card, paste images, or connect project image nodes. A character card can be reused across segments.
3. Choose a segment and pause on a clear frame. Enable **Select person** and draw a rectangle within the video image. Right-click before dragging to exit selection mode. New rectangles start with names such as **Source character A** and **Source character B**. Edit the name and press Enter or move focus to commit it. Rectangles with the same name within a segment share a character binding. Choose a character in the dropdown or drag in a character card to save the binding. Clicking empty video space keeps the rectangles. Use a rectangle's close button to remove it. Rectangles appear near their annotated frames.

   Person analysis can report that differently named rectangles identify one person. When they share a replacement, the prompt uses one source subject. When they have different replacements, the workshop shows a warning. You can align the bindings and generate again or resume with the original bindings. Different source people can share a replacement character.
4. In the bottom configuration bar, choose an image-capable analysis model and a video model that actually accepts both video and image references. Model capability declarations determine available resolutions and durations. Image editing is optional.
5. Generate the current segment or all bound segments. There is no prompt-writing or keyframe-generation prerequisite. With a video-capable analysis model such as Qwen3.8-27B or Qwen3.8-Max, segment analysis sends the exact clip prepared for video generation, one marked frame per anchor, and the bound characters' reference pictures. Analysis and video prompts use seconds on that clip's timeline directly. Image-based analysis uses sampled frames and anchor images. The backend validates the mapping, compiles the prompt, and submits the source clip and target images through shared generation services. H3 uses explicit source/target subjects and its six-section full-reference format.

   **Generate all bound segments** records all selected attempts together before any of them starts. A bound segment with no submitted attempt shows **Ready to generate** in the result track.

   Automatic prompts give the source clip control over facing direction, visibility, framing, and the opening frame. The analyzer describes the visible parts and orientation of each selected person it can identify at the opening. Character photos supply appearance. Review the returned candidates to decide whether to adopt or generate again.
6. Inspect candidates using the source playhead. Success means that the file passed technical checks. **Adopt video candidate** is a separate operation; generation never replaces an existing adopted result. Appearance, actions and identity still require visual review.
7. **Export video** joins the clips currently placed in the result track, including selected candidates, and uses original footage wherever there is no result. It restores the original audio, downloads an MP4 and creates a video node. **Export as clips** uses the same rule to publish one node per segment with its source audio. Both modes create independent material nodes named after the workshop they came from. **Download video** downloads the last complete export again.

**Keyframe references**, to the right of **Replacement scope**, is off by default. The workshop remembers your choice. When enabled, one analysis supplies the video prompt and individual prompts for the marked frames. A video-capable analyzer uses the selected source clip to identify posture, movement, and points of support. The image model receives the selected frame, a selection diagram, and character references for that frame. The workshop generates missing previews and reuses valid ones before adding their actual image numbers and timestamps to the video prompt.

A preview appears in the upper-left corner of the result monitor when the playhead is at its marked frame and the current video candidate uses keyframe references. Click a thumbnail or hover for 0.8 seconds to enlarge it and connect its image node to the workshop on the canvas. Use the button next to a thumbnail to regenerate that image. If automatic preview generation leaves images missing, retry the missing previews or continue with the ones that are ready.

Each segment has five slots for video candidates. A new generation clears failed and cancelled attempts and prioritizes candidates without output when space is needed. The confirmation lists the oldest candidate numbers when a result must be removed. Adopting a video clears the other video candidates for that segment. **Do not ask again** is stored separately for each confirmation.

The current-segment action becomes **Cancel generation** while running; the batch action becomes **Cancel bound segment generation**. Other command-row actions are disabled. The result monitor shows rotating ticks and the queue, analysis, generation or restoration stage. Cancellation stops local follow-up work and remaining batch admissions, and requests cancellation of submitted jobs; remote confirmation remains in the shared job record. The header's resume action continues the same task or restores its postprocessing, while its cancellation action targets the selected original attempt.

## Requirements, boundaries and prompts

**Replacement scope**, below the previews, applies to the next frame preview, prompt, single video run or batch. **Whole character** is the default. **Head only** replaces the face, ears and hair above the neck while retaining the original neck, body and outfit. **Face only** also keeps the original hair, hairline, ears and head outline. The scope guides the model; it does not apply a pixel mask. Changing it leaves existing candidates and adopted results intact and excludes previews made with a different scope. Agents can set the same workshop field through `save`: `replacementScope` is `whole`, `head` or `face`.

**Additional replacement rules** are saved per segment and guide video and keyframe prompts. Each new clip generation analyzes the source again. Missing images use that analysis, and valid images are reused. Regenerating a single image or retrying missing previews also starts a fresh analysis. Head-only and face-only runs add the scope boundary to the submitted text.

Ctrl-click source clips to select multiple clips. Click a clip on either track to move both previews and the playhead to its first frame. Ctrl-click and right-click preserve the playhead position. Select a ruler marker and press Delete to remove it and its binding box. Press Ctrl+Z to undo or Ctrl+Y to redo. With the source track selected, use the toolbar or context menu to **Split at playhead** or **Merge selected segments**. Both split parts must be at least 0.5 seconds, and merged clips must be adjacent. Both operations update the result track and retain the corresponding generated and source ranges. Export fills gaps left by a merge with original footage.

On the source track, right-click a clip and choose **Export this clip to canvas** to publish its original footage and audio as a standalone video node. The source context menu's **Keep segment in result** places the original footage at that position and confirms before overwriting existing results. In the result menu, **Use original video segment** places the source, **Switch candidate clip** opens a list of completed video candidates on hover, and **Adopt current clip** accepts the candidate currently on the track. Ctrl + wheel zooms horizontally around the pointer.

With the track focused, Ctrl + Z undoes track edits made during this workshop session; Ctrl + Y redoes them. Both tracks are restored together through project history version/conflict checks. Operation receipts, generation attempts and candidates remain intact, and the playhead stays in place. Text fields retain their native editing shortcuts. A new edit clears the redo branch.

**Person analysis record (read-only)** contains the understanding model's mappings, appearance and timestamped observations. **Video generation prompt (editable)** saves automatically after edits, on blur and before generation, track edits or closing the workshop. The next analysis extracts explicit editing instructions from the draft and uses the current media to write a fresh video prompt.

The prompt button initially offers the other canvas language. Clicking it analyzes the current segment and generates a new draft in the named language. After a successful result the button offers the opposite language. The requirements field is a single line with an expanded multiline editor. Analysis and prompts both expand downward when their headings are clicked, and matching icon buttons open larger text dialogs. Those icons blend into their background until hovered. The workshop does not display internal task IDs.

Each new segment generation calls the selected multimodal model to analyze the current clip and then write track-specific video directions. The workshop keeps the six H3 sections, verified character bindings and actual reference numbering. A third call writes one direction for each missing keyframe in a single batch; existing valid images are reused. Redoing a single keyframe analyzes again and writes a fresh direction for that frame. Only the preview images actually submitted are cited in the video prompt, and the source clip remains a required input.

## Timing and recovery

If the source has audio, both models receive it inside the same reference MP4, at the same speed as the picture. Short source segments are slowed to the smallest legal model duration, then the complete generated sequence is sped back to the source duration. The finished video uses the original soundtrack. This is not a prefix trim. For example, 0.8 seconds becomes 4 seconds for a model whose minimum is 4 seconds, then returns to 0.8 seconds. Input and output durations are probed from actual frames. Unexplained duration mismatches retain the raw result and fail postprocessing.

Each attempt retains its source and character versions, anchors, analysis frames, prompt, model fingerprints, prepared input and shared job ID. Editing later does not change an accepted attempt. Closing the panel does not stop backend processing. After a process restart, use **Resume task / postprocessing** to continue the same job or restore a retained result. Unknown submissions are not automatically retried under another ID. Confirmed failures can be retried as new attempts. Cancellation requests use the shared job service; they do not imply confirmed remote cancellation or stopped billing.

Splitting assigns existing anchors to their ranges, clears the old prompt draft and retains corresponding result slices; merging combines anchors and results. Historical attempts remain available. Changing a source or character does not make an old candidate valid for the new inputs.

## Agent and HTTP operations

The UI and agent call `CharacterWorkshop` in the application layer. The document is a typed `character_workshop` editor document, displayed by a canvas item of the same kind. Assets, operation receipts, optimistic revisions, locks, notifications, generation specs/jobs/results and timeline documents use the common project aggregate.

Use normal `editor.create` and `canvas.show` operations to create a workshop, then:

```sh
opendirector --project PROJECT_UUID workshop run EDITOR_UUID
opendirector --project PROJECT_UUID workshop run EDITOR_UUID --file action.json
```

The agent gateway exposes the same `workshop` business tool. HTTP uses `GET` and `POST /api/creation/projects/{projectId}/workshops/{editorId}`. Mutations require an edit-session header and a typed `WorkshopRequest`: `operationId`, the last observed document `revision`, and an `action`. Replays must have identical input. Supported actions are `save`, `detect`, `anchor`, `deleteAnchor`, `split`, `merge`, `keep`, `deleteResult`, `prompt`, `generate`, `frame`, `resume`, `cancel`, `selectCandidate`, `adopt`, `export`, and `exportSegments`. Discover exact fields in the generated contracts; never fabricate user-confirmed anchors. Execution facts and new decoded-frame anchors cannot be written through ordinary editor saves.

The `prompt` action analyzes this segment and compiles a prompt without video submission; `exportSegments` publishes adopted replacement clips separately. Use `save` to edit `promptLanguageOverride` (`zh`/`en`; unset follows the canvas) and each segment's `promptOverride`. Accepted tasks freeze those inputs; later edits do not rewrite historical tasks.

Pass `useKeyframePreviews: true` to `generate` or `generateBatch` to prepare preview references automatically. To redo a single preview, use `frame` with the same setting and an `anchorId`. When preview preparation fails, `resume` retries missing previews. With `skipFailedKeyframes: true`, it continues with the previews that are ready.

## Runtime and limits

Install the project's dependencies, including `scenedetect[opencv]`, and make FFmpeg/FFprobe available on PATH. Task files prefer `OPENDIRECTOR_TEMP_DIR`, then `D:\CodexCache\Temp` on Windows. If Python cannot write there, a task directory under the working directory's `.cache/character-workshop` is used. Temporary processing files are removed after use; managed inputs, raw outputs and candidates remain recoverable project assets.

The first version uses manual anchors and bounded image sampling, without continuous tracking, segmentation masks or automatic cross-shot identity association. Image-guided previews do not guarantee unchanged pixels outside a rectangle. Large appearance changes, occlusion, rapid action and internal cuts remain model quality constraints. See the [validation record](../development/character-workshop-validation.md) for observed service results rather than treating technical success as creative acceptance.
