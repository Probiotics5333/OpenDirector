export const workshop = {
  "workshop.retrySave": "Retry save",
  "workshop.cancelCurrent": "Cancel generation",
  "workshop.cancelBatch": "Cancel bound segment generation",
  "workshop.cancelling": "Cancelling…",
  "workshop.preparing": "Preparing generation…",
  "workshop.status.cancelled": "Cancelled",

  "workshop.addFromLibrary": "Add from asset library",
  "workshop.pickImages": "Add canvas images",
  "workshop.pickImagesEmpty":
    "No images on the canvas yet — upload one with “Upload reference images” first.",
  "workshop.pickImagesAdd": "Add",
  "workshop.localUpload": "Upload locally",
  "workshop.uploadViews": "Upload reference images",
  "workshop.libraryKind":
    "Choose matching media: a video for the source or images for character references.",
  "workshop.previewOnly":
    "Replaced frame candidates are appearance previews and are never used as video first frames.",
  "workshop.cancel": "Request job cancellation",
  "workshop.title": "Character Replacement Workshop",
  "workshop.subtitle":
    "Import a video · Select people · Bind characters · Generate and compare",
  "workshop.overview":
    "{segments} segments · {bound} bound · {done} completed candidates",
  "workshop.open": "Open workshop",
  "workshop.loading": "Loading workshop…",
  "workshop.working": "Working…",
  "workshop.saved": "Changes saved to project",
  "workshop.importVideo": "Import source video",
  "workshop.detect": "Detect scenes",
  "workshop.detecting": "Detecting scenes…",
  "workshop.sensitivity": "Scene detection sensitivity",
  "workshop.importHint":
    "Import a video, or connect a video node to the workshop",
  "workshop.characters": "Character references",
  "workshop.addCharacter": "Add character card (multiple images)",
  "workshop.addView": "Add reference views",
  "workshop.fromProject": "Choose project asset",
  "workshop.characterName": "Character name",
  "workshop.primary": "Set primary reference",
  "workshop.removeImage": "Remove this reference image",
  "workshop.removeCharacter": "Delete this character card",
  "workshop.source": "Source video",
  "workshop.result": "Replacement result",
  "workshop.resultTimeline": "Replacement result timeline",
  "workshop.selectPerson": "Select person",
  "workshop.selectionHint": "Drag to select a person · Right-click before dragging to cancel",
  "workshop.selectReplacement": "Choose character",
  "workshop.savingBinding": "Saving character binding",
  "workshop.bindingInProgress": "Binding…",
  "workshop.boxMaterial": "Replacement character ({label})",
  "workshop.selectionName": "Selection name",
  "workshop.selectionNameHint": "Use the same name for selections of one person in this segment",
  "workshop.closeBox": "Close selection ({label})",
  "workshop.candidates": "Result candidate",
  "workshop.deleteCandidate": "Delete this candidate",
  "workshop.dragPlayhead": "Drag playhead; Left/Right moves one frame",
  "workshop.play": "Play / Pause",
  "workshop.seek": "Source playhead",
  "workshop.previousFrame": "Previous frame",
  "workshop.nextFrame": "Next frame",
  "workshop.timeline": "Segments / seconds",
  "workshop.noCandidate": "No candidate",
  "workshop.resultHint":
    "Select a person in the source video and bind a character, then generate the current segment.",
  "workshop.keyframeResultHint":
    "Keyframe references are optional. Enable them before generating to create replacement images at the binding frames and use them as video references.",
  "workshop.keepHint": "If no character needs replacing in this segment, you can click “Keep source segment” below.",
  "workshop.useKeyframePreviews": "Keyframe references",
  "workshop.tip.useKeyframePreviews": "Generate or reuse keyframe previews as references for video generation.",
  "workshop.framePreviewAt": "Keyframe replacement preview at {time}",
  "workshop.tip.keyframePreview": "Current keyframe replacement preview",
  "workshop.redoKeyframe": "Regenerate this image",
  "workshop.tip.redoKeyframe": "Regenerate the replacement preview at this marker. You can add replacement rules below before regenerating. The next clip generation uses the updated image and reuses valid previews at other markers.",
  "workshop.generatingKeyframeAt": "Generating the keyframe preview at {time}",
  "workshop.keyframePreviewUnavailable": "The preview could not be opened",
  "workshop.keyframeRetryFailed": "The preview at {time} could not be regenerated. The previous image was kept.",
  "workshop.keyframePaused": "Some keyframe previews are missing",
  "workshop.failed.promptWrite": "Prompt writing failed",
  "workshop.error.workshop_prompt_write": "The multimodal model did not return usable editing directions. Try again.",
  "workshop.error.workshop_keyframe_prompt_write": "Could not write the keyframe prompts. Retry the missing images or generate the video with the previews that are ready.",
  "workshop.error.workshop_keyframe_failed": "Some keyframe previews failed. Retry the missing images or generate the video with the previews that are ready.",
  "workshop.retryKeyframes": "Retry missing previews",
  "workshop.continueWithKeyframes": "Continue video generation",
  "workshop.addingKeyframeReference": "Adding the keyframe preview to the video references",
  "workshop.frame": "Preview",
  "workshop.imageAndVideo": "Preview + video",
  "workshop.retrySubmission": "Generate this clip again",
  "workshop.confirmUnconfirmedTitle": "Confirm new generation",
  "workshop.confirmUnconfirmedRetry": "The video model did not return a task ID, so the original submission could not be confirmed. Generating again creates a new task and could duplicate work or charges if the first submission was accepted. Continue?",
  "workshop.failed.submissionUnknown": "Video submission unconfirmed",
  "workshop.error.workshop_submission_unknown": "The video model did not return a task ID, so the original task cannot be tracked. Select Generate current clip to confirm a new submission.",
  "workshop.confirmDiscardTitle": "Confirm candidate removal",
  "workshop.confirmDetectTitle": "Confirm automatic shot detection",
  "workshop.confirmDetectLimit": "The workshop can process up to {seconds} seconds per clip with {model}. Source clips longer than {seconds} seconds will also be split automatically. Detecting shots again resets the current clips, character markers, and adopted results.",
  "workshop.confirmDetectWithoutLimit": "No video model duration limit is available. The workshop will split at shot boundaries. Detecting shots again resets the current clips, character markers, and adopted results.",
  "workshop.skipDetectReminder": "Do not show this again",
  "workshop.confirmGenerationDiscard": "Starting a new generation will remove {candidates}.",
  "workshop.confirmAdoptDiscard": "Adopting this video will remove the other video candidates for this segment.",
  "workshop.skipDiscardReminder": "Do not ask again",
  "workshop.segmentCandidate": "segment {index}, {name} {number}",
  "workshop.video": "Video",
  "workshop.adopt": "Adopt video candidate",
  "workshop.adopted": "Adopted",
  "workshop.resume": "Continue this task",
  "workshop.binding": "Target character binding",
  "workshop.bindingFor": "Target character binding ({label})",
  "workshop.removeBinding": "Remove binding",
  "workshop.keep": "Keep source segment",
  "workshop.unkeep": "Stop keeping source segment",
  "workshop.replacementScope": "Replacement scope",
  "workshop.replacementScope.whole": "Whole character",
  "workshop.replacementScope.head": "Head only",
  "workshop.replacementScope.face": "Face only",
  "workshop.generate": "Generate current segment",
  "workshop.generateAll": "Generate all segments ({count})",
  "workshop.export": "Export video",
  "workshop.exportTimeline": "Export to timeline",
  "workshop.replaceSource": "Replace source video",
  "workshop.replaceFromLibrary": "Replace from library",
  "workshop.replaceFromLocal": "Upload replacement video",
  "workshop.tip.addCharacter":
    "Choose one or more views of the same character from the canvas asset library to create a card.",
  "workshop.tip.selectPerson":
    "Pause and draw a person selection, then choose or drop replacement material into it.",
  "workshop.tip.replaceFromLibrary": "Choose a video from the asset library. Replacing it clears the old selections and detects shots again.",
  "workshop.tip.replaceFromLocal": "Upload a video from your device. Replacing it clears the old selections and detects shots again.",
  "workshop.tip.detect":
    "Redetect shot boundaries; resets segments, anchors and adoption.",
  "workshop.tip.sensitivity":
    "Scene-change threshold; lower values detect cuts more easily.",
  "workshop.tip.keep":
    "Use this segment's original footage as the output and skip replacement generation.",
  "workshop.tip.generate":
    "Generate a new video candidate using this segment, its bindings and prompt.",
  "workshop.tip.generateAll":
    "Generate replacement candidates for every segment with a bound character; segments whose result is already adopted are not regenerated.",
  "workshop.tip.replacementScope":
    "Choose which part of the character to replace.",
  "workshop.tip.export":
    "Join the current result clips, keep the source audio, and export the video to the canvas. Use original footage where no result is available.",
  "workshop.tip.exportTimeline":
    "Send the result track's clips into one timeline node, keeping the shot splits; ranges without a result use the original footage.",
  "workshop.tip.download":
    "Download the current complete video to your device.",
  "workshop.prompt": "Video generation prompt",
  "workshop.generateEnglishPrompt": "Generate English prompt",
  "workshop.generateChinesePrompt": "Generate Chinese prompt",
  "workshop.savePrompt": "Save prompt",
  "workshop.tip.resume":
    "Continue this task from the work it already has (prepared clips, prompt and any submitted remote job) to finish the remaining steps. No new generation is submitted.",
  "workshop.tip.preparePrompt":
    "Analyze this segment and generate a prompt in the selected language, replacing the draft without submitting video generation.",
  "workshop.split": "Split at playhead",
  "workshop.splitHelp":
    "Split source and result together at the playhead; both parts must be at least 0.5 seconds.",
  "workshop.merge": "Merge selected segments",
  "workshop.mergeHelp":
    "Ctrl-click adjacent source segments to merge both tracks while retaining their results.",
  "workshop.keepToResult": "Keep segment in result",
  "workshop.replaceWithSource": "Use original video segment",
  "workshop.changeCandidate": "Switch candidate clip",
  "workshop.adoptCurrentClip": "Adopt current clip",
  "workshop.selectWholeTrack": "Click to select the whole track",
  "workshop.exportClipToCanvas": "Export this clip to canvas",
  "workshop.exportClipsToCanvas": "Export these clips to canvas",
  "workshop.adoptSelectedClips": "Adopt the {count} selected clips",
  "workshop.changeCandidateSingleOnly": "Pick only one clip to change its candidate",
  "workshop.confirmReplace":
    "The result track already contains a clip. Replace it with the corresponding source segment?",
  "workshop.zoomHint": "Ctrl + wheel to zoom",
  "workshop.partialResult": "Partial result",
  "workshop.expandRules": "Expand replacement requirements",
  "workshop.expandAnalysis": "Expand person analysis",
  "workshop.expandPrompt": "Expand video generation prompt",
  "workshop.error.workshop_edit_range":
    "Select adjacent segments. Both split parts must be at least 0.5 seconds.",
  "workshop.error.workshop_replace_confirmation":
    "The result track already contains a clip. Confirm replacement first.",
  "workshop.promptHelp":
    "Editable · The next analysis uses your edits as instructions when writing a fresh video prompt.",
  "workshop.promptPlaceholder":
    "Generate a prompt to edit, or write one directly. Leave empty to compile automatically from this segment.",
  "workshop.analysisRecord": "Person analysis record",
  "workshop.analysisHelp":
    "Read-only · View character matches, appearance and motion in this clip.",
  "workshop.rulesHelp":
    "Additional constraints for automatic prompt writing; does not change selections or character bindings.",
  "workshop.rulesExample":
    "For example: add a black mole to the person's right cheek or remove the watermark in the upper-right corner.",
  "workshop.boundaryHelp":
    "Correct a shot boundary, for example from 5 to 4.8 seconds. Clears anchors, prompt drafts and adoption for this and the next segment. Both must remain at least 0.5 seconds.",
  "workshop.download": "Download video",
  "workshop.toTimeline": "Add to timeline",
  "workshop.sourceTrack": "Source track",
  "workshop.resultTrack": "Result track",
  "workshop.unbound": "Awaiting binding",
  "workshop.readyToGenerate": "Ready to generate",
  "workshop.details": "Execution details",
  "workshop.goToAnchor": "View {label}'s anchor at {time}",
  "workshop.sourceCharacter": "Source character {label}",
  "workshop.analysisModel": "Multimodal analysis model",
  "workshop.videoModel": "Joint reference video model",
  "workshop.imageModel": "Image editing model",
  "workshop.chooseModel": "Choose a model",
  "workshop.resolution": "Output resolution",
  "workshop.auto": "Auto",
  "workshop.rules": "Additional replacement rules (optional)",
  "workshop.originalAudio":
    "Exports use the original audio. Character references apply to selected people in this segment; confirm bindings separately for each segment.",
  "workshop.boundary": "Segment end (seconds; clears adjacent anchors)",
  "workshop.boundaryError":
    "Both adjacent segments must remain at least 0.5 seconds.",
  "workshop.durationPlan":
    "Source {source}s → Generate {generated}s → Restore at {ratio}× speed",
  "workshop.status.queued": "Queued",
  "workshop.status.analyzing": "Analyzing people",
  "workshop.status.needs_anchor": "Needs another anchor",
  "workshop.status.generating": "Generating",
  "workshop.status.restoring": "Restoring duration",
  "workshop.status.succeeded": "Candidate ready",
  "workshop.status.failed": "Failed",
  "workshop.status.binding_warning": "Person analysis warning",
  "workshop.bindingWarningDescription": "Selections identified as the same person are bound to different replacement characters. Choose the same target and generate again. If you continue this task, the result may differ from what you expect.",
  "workshop.failed.referenceFrame": "Candidate contains a reference photo",
  "workshop.error.workshop_reference_frame": "An earlier check found a reference photo in the video. Resume this task to preview the retained result.",
  "workshop.failed.analysis": "Character analysis failed",
  "workshop.error.workshop_analysis_connect": "Could not connect to the analysis model. Test the connection in model settings. If the endpoint uses a local tunnel, restore it, or select another connected model and generate again.",
  "workshop.error.workshop_analysis_timeout": "The analysis model did not respond in time. Retry later or select another analysis model and generate again.",
  "workshop.error.workshop_analysis_auth": "The analysis service denied access. Check the model API key, account, or permissions and retry.",
  "workshop.error.workshop_analysis_incomplete": "The analysis model did not return a complete response. Resume this task or try another analysis model. You can keep the existing selections.",
  "workshop.error.workshop_analysis_response": "The analysis service returned an error or dropped the connection. Test the model in settings and retry.",
  "workshop.error.workshop_analysis_budget": "Character analysis exceeds the model server’s multimodal encoder budget. Check the server configuration or adjust the references.",
  "workshop.failed.analysisIncomplete": "Incomplete analysis response",
  "workshop.failed.analysisAnchor": "Character analysis needs more anchors",
  "workshop.failed.generation": "Video generation failed",
  "workshop.failed.imageGeneration": "Replacement preview generation failed",
  "workshop.error.workshop_image_generation": "The image editing model did not finish. Check the model service or try again.",
  "workshop.error.workshop_image_geometry": "The model returned an unexpected aspect ratio. The original result is retained. Retry or choose another image model.",
  "workshop.error.workshop_image_reference": "The image model rejected its inputs. Check the source keyframe and character reference images.",
  "workshop.error.workshop_image_moderation": "The image service rejected an input during content review. Check the keyframe and character reference images, then retry with images that meet the service’s requirements.",
  "workshop.failed.duration": "Duration restore failed",
  "workshop.failed.interrupted": "Processing was interrupted",
  "workshop.failed.cancelled": "Cancelled",
  "workshop.status.interrupted": "Awaiting recovery",
  "workshop.error.workshop_short":
    "The effective video is shorter than 0.5 seconds.",
  "workshop.error.workshop_media":
    "Media processing failed. Check FFmpeg and the video file.",
  "workshop.error.workshop_scenedetect":
    "Install scenedetect[opencv] and retry.",
  "workshop.error.workshop_duration":
    "The generated clip length does not match the segment. The raw result is retained; continue the task to restore the duration.",
  "workshop.error.workshop_binding":
    "Select a person and bind character references.",
  "workshop.error.workshop_model":
    "Configure an image understanding model and a video model supporting joint video and image references with declared output specifications.",
  "workshop.error.workshop_budget":
    "References or segment duration exceed model limits. Adjust the inputs.",
  "workshop.error.workshop_analysis":
    "Person analysis could not be verified. Add an anchor and retry.",
  "workshop.error.workshop_binding_conflict":
    "Selections of the same person are bound to different replacements. Choose the same replacement and retry.",
  "workshop.error.workshop_anchor_limit":
    "Each segment supports up to 26 source characters, with up to 20 selections per character.",
  "workshop.error.workshop_incomplete":
    "The current clips could not be read. Check that the source and result media are still available.",
  "workshop.error.workshop_no_segments":
    "There are no clips to export. Import and segment the source video first.",
  "workshop.error.workshop_conflict":
    "The workshop changed. Refresh and retry.",
  "workshop.error.workshop_active":
    "This segment already has a running task. Wait for it, or continue the task.",
  "workshop.error.workshop_service":
    "The model service cannot be reached — it may not be running, the address may be wrong, or the network is down. Check the multimodal understanding model in the toolbar, or pick another one.",
  "workshop.error.workshop_generation":
    "The model service failed or timed out, so this generation did not finish. Continue the task to keep working on the submitted job, or choose to generate again.",
  "workshop.error.workshop_interrupted":
    "Processing was interrupted (for example the page closed or the service restarted). The submitted job may still be running; continue the task to finish it.",
  "workshop.error.workshop_cancelled":
    "This task was cancelled. Continue the task to keep working on the part already submitted.",
} as const;
