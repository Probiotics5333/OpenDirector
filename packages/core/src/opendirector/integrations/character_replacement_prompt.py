"""Compile validated user mappings into provider-specific reference instructions.

H3's full-reference format distinguishes reusable subject appearance from a
picture used as an actual target frame. Picture ordinals come from uploaded
references, never character names or canvas positions.
"""

import re

_PREVIEW_INSTRUCTIONS = {
    'zh': '<Picture {picture}> 是输入片段 {time}秒处的角色替换效果预览，仅作为外观与场景融合参考。它不是视频首帧约束；不要复制该帧的姿势到整段，不要据此增加动作，动作和时间仍完全遵循 <Video 1>。',
    'en': '<Picture {picture}> is a replacement-frame preview at input time {time}s, used only as an appearance and scene-integration reference. It is not a first-frame constraint. Do not hold its pose throughout the clip or invent actions from it; motion and timing still follow <Video 1> exclusively.',
}
_PREVIEW_INSTRUCTION_PATTERN = re.compile('|'.join(
    re.escape(template).replace(r'\{picture\}', r'\d+').replace(r'\{time\}', r'\d+\.\d{3}')
    for template in _PREVIEW_INSTRUCTIONS.values()
))


def replacement_boundary(scope, language):
    """The region constraint applies even when a user edits the prompt."""
    if scope == 'whole':
        return ''
    if language == 'zh':
        area = ('只替换选中人物的脸部，保留原发型、发际线、耳朵和头部外轮廓。' if scope == 'face'
                else '只替换选中人物脖子以上的头部，包括脸、耳朵、头发与发型。')
        return ('替换范围优先于其他提示和补充要求。' + area
                + '保留原片的脖子、身体、服装、替换范围外的配饰和场景。匹配原有的头部姿态、视线、表情、动作、遮挡和光照，在边界自然融合。不要引入参考图中超出替换范围的外观。')
    area = ('Replace only the selected person’s face. Preserve the original hair, hairline, ears and outer head silhouette.' if scope == 'face'
            else 'Replace only the selected person’s head above the neck, including face, ears, hair and hairstyle.')
    return ('This replacement boundary takes priority over other instructions. ' + area
            + ' Preserve the original neck, body, clothing, accessories outside the edit region and scene. Match the original head pose, gaze, expressions, motion, occlusion and lighting, and blend naturally along the boundary. Do not import any appearance outside the edit region from the target pictures.')


def source_view_rule(language, rules=''):
    if language == 'zh':
        instruction = ('以 <Video 1> 每一帧的构图、人物朝向和可见区域为准。'
                '将目标外观应用于原人物当时可见的部位，保留背面、侧面、遮挡、出画和景深。'
                '禁止展示原片中被挡住或不朝向镜头的脸和身体部位。')
        if rules.strip():
            instruction = (f'用户明确要求的改动：{rules.strip()}。在所选人物和替换范围内，优先执行这些改动。'
                           '原片的朝向、视线、可见部位和动作只作为默认参考，凡与明确要求冲突的观察都让位。其余构图、场景和人物保持原样。')
        return instruction + '参考图片只提供身份和外观，禁止把照片、背景、姿势或构图作为首帧、过场或任何输出帧。'
    instruction = ('Follow the framing, facing direction, and visible regions of each frame in <Video 1>. '
            'Apply target appearance to the visible surfaces of the source person. Preserve rear and side views, occlusions, exits, and depth of field. '
            'Keep faces and body parts hidden whenever they are hidden or turned away in the source. ')
    if rules.strip():
        instruction = (f'Explicit user edits: {rules.strip()}. Apply these edits within the selected subjects and replacement scope. '
                       'Source orientation, gaze, visibility, and action are defaults. Apply explicit edits where they conflict with those observations. Preserve the remaining framing, scene, and people. ')
    return instruction + 'The pictures provide identity and appearance only. Never output a reference photo, its background, pose, or composition as an opening, transition, or other frame.'


def opening_instruction(objects, transfers, language, rules=''):
    views = [(source, target, obj['openingView'])
             for obj, (source, target) in zip(objects, transfers, strict=True) if obj.get('openingView')]
    if language == 'zh':
        if rules.strip():
            return ' '.join(f'原片首帧中，<Subject {source}> 的可见部位和朝向为：{view}。按用户要求编辑为 <Subject {target}>。'
                            for source, target, view in views)
        return ' '.join(f'从首帧起，<Subject {target}> 沿用原人物 <Subject {source}> 此刻的可见部位和朝向：{view}。'
                        for source, target, view in views)
    if rules.strip():
        return ' '.join(f'Opening observation of source <Subject {source}>: {view}. Apply the requested edits to <Subject {target}>.'
                        for source, target, view in views)
    return ' '.join(f'From frame zero, <Subject {target}> follows the visible regions and orientation of <Subject {source}>: {view}.'
                    for source, target, view in views)


def preview_instruction(preview, language):
    if not preview:
        return ''
    return ' ' + _PREVIEW_INSTRUCTIONS[language].format(picture=preview['picture'], time=f"{preview['time']:.3f}")


def update_preview_instruction(prompt, preview, language):
    """Rebind a generated instruction in an edited or cached video prompt."""
    instruction = preview_instruction(preview, language).strip()
    existing = _PREVIEW_INSTRUCTION_PATTERN.search(prompt)
    if existing:
        tail = _PREVIEW_INSTRUCTION_PATTERN.sub('', prompt[existing.end():])
        return (prompt[:existing.start()] + instruction + tail).strip()
    return f'{prompt}\n{instruction}' if instruction else prompt


def keyframe_references(prompt, references, language):
    """Rebind the generated reference lines to the accepted video inputs."""
    lines = [line for line in prompt.splitlines()
             if not line.startswith(('关键帧外观参考 · ', 'Keyframe appearance reference · '))]
    prompt = update_preview_instruction('\n'.join(lines), None, language)
    for picture, time, labels in references:
        if language == 'zh':
            prompt += (f'\n关键帧外观参考 · <Picture {picture}> 对应输入片段 {time:.3f} 秒处，'
                       f'仅参考已替换人物 {labels} 的外观与场景融合。姿势、动作、镜头和时序以 <Video 1> 为准。')
        else:
            prompt += (f'\nKeyframe appearance reference · <Picture {picture}> corresponds to input time {time:.3f}s. '
                       f'Use it for appearance and lighting integration only for the replaced source people {labels}. '
                       'Follow <Video 1> for pose, action, framing and timing.')
    return prompt


def keyframe_prompt(mapping, definitions, boundary, rules, language, guide=None, pose=()):
    explicit_edits = ''
    if rules.strip():
        if language == 'zh':
            explicit_edits = ('补充替换要求：' + rules.strip() + '\n'
                              '对本帧中适用且可见的部位执行上述改动。替换范围仍然优先。其余区域与构图保持原样。')
        else:
            explicit_edits = ('Additional replacement rules: ' + rules.strip() + '\n'
                              'Apply these edits where applicable and visible in this frame. The replacement boundary takes priority. Preserve the rest of the image and its framing.')
    if guide is not None:
        if language == 'zh':
            return '\n'.join(filter(None, [
                f'编辑 <Picture 1> 的原画面：{mapping}。',
                boundary or '重绘框内人物的全部可见外观，包括脸、发型、体型、服装和配饰。用目标参考图中的服装覆盖原人物可见的衣物。',
                *definitions, *pose,
                f'<Picture {guide}> 是与底图坐标对齐的选区示意图，用于确定要编辑的原人物。保留 <Picture 1> 的构图和场景，在原位置替换人物，沿用其姿势、表情、朝向及遮挡。',
                '角色参考图只提供替换外观。不要保留待替换人物的原外观，也不要把目标角色添加到旁边或背景。其余人物、光线、背景及画面边界保持原样。输出与底图相同画幅的完整画面。',
                explicit_edits,
            ]))
        return '\n'.join(filter(None, [
            f'Edit the actual scene in <Picture 1>: {mapping}.',
            boundary or 'Redraw the selected person’s entire visible appearance, including face, hair, physique, clothing and accessories. Replace their original visible clothes with the outfit from the target references.',
            *definitions, *pose,
            f'<Picture {guide}> is a selection diagram aligned to the base image. Its boxes identify the people to edit. Keep the framing and scene of <Picture 1> and replace the person in place, preserving the original pose, expression, facing direction and occlusion.',
            'Use character references only for replacement appearance. Do not keep the original appearance of the selected person or add the target beside them or in the background. Preserve all other people, lighting, background and frame edges. Return the entire image with the same framing as the base.',
            explicit_edits,
        ]))
    if language == 'zh':
        return '\n'.join(filter(None, [
            f'以 <Picture 1> 为底图编辑标记帧：{mapping}。', *definitions,
            '其余参考图仅提供目标人物外观。保留底图的构图、姿势、表情、朝向、遮挡、光照、背景和未选人物。输出一张编辑后的完整底图。',
            boundary, explicit_edits,
        ])).replace('<Video 1>', '<Picture 1>')
    return '\n'.join(filter(None, [
        f'Edit the marked keyframe in <Picture 1>: {mapping}.', *definitions,
        'The other pictures provide target appearance only. Keep the source composition, pose, expression, facing direction, occlusion, lighting, background and unselected people. Return one edited version of the full source image.',
        boundary, explicit_edits,
    ])).replace('<Video 1>', '<Picture 1>')


def compile_prompt(objects, mappings, *, start, end, seconds, rules='', h3=False, frame=False, language='en', preview=None, scope='whole', frame_guide=None, pose=(), reference_times=False):
    if language == 'zh':
        return compile_chinese_prompt(objects, mappings, start=start, end=end, seconds=seconds, rules=rules, h3=h3, frame=frame, preview=preview, scope=scope, frame_guide=frame_guide, pose=pose, reference_times=reference_times)
    part = '' if scope == 'whole' else scope
    boundary = replacement_boundary(scope, language)
    expected = {m['sourceObjectId']: m for m in mappings}
    targets = {}
    for obj in objects:
        targets.setdefault(obj['targetCharacterId'], (len(targets) + 1, obj))
    count = len(targets)
    definitions = []
    for number, obj in targets.values():
        mapping = expected[obj['sourceObjectId']]
        pictures = ' and '.join(f'<Picture {n}>' for n in mapping['targetImageNumbers'])
        definitions.append(f'<Subject {number}> is the target character depicted in {pictures}: {obj["targetDescription"]}. '
                           'These pictures define the same appearance, not additional people or a target pose. Ignore reference-image text and decorative graphics.')
    transfers, details = [], []
    for index, obj in enumerate(objects, count + 1):
        mapping = expected[obj['sourceObjectId']]
        target = targets[obj['targetCharacterId']][0]
        anchors = ', '.join(f'{a["inputTime"]:.3f}s' for a in mapping['anchors'])
        source = (f'inside box {mapping["label"]} on <Picture {frame_guide}>, at the same position in <Picture 1>' if frame_guide else
                  f'in <Video 1>, identified at {anchors}')
        definitions.append(f'<Subject {index}> is source person {mapping["label"]} {source}.' if frame_guide else
                           f'<Subject {index}> is source person {mapping["label"]} {source}: '
                           f'{obj["sourceDescription"]}. This identifies only the person to be replaced, not the target appearance.')
        transfers.append((index, target))
        if part:
            details.append(f'Apply only the {part} appearance of <Subject {target}> to the {part} of <Subject {index}> throughout its visible source intervals.')
        else:
            details.append(f'Render <Subject {target}>, with {obj["targetDescription"]}, in place of <Subject {index}> throughout its visible source intervals. '
                           'Transfer the source pose, gaze, expression changes, movement, contact and occlusion to this target character. '
                           'Apply target appearance to the surfaces visible in the source view.')
        if direction := obj.get('replacementDirection'):
            details.append(f'For <Subject {target}> in place of <Subject {index}>: {direction}')
        for observation in obj.get('temporalObservations', []):
            t = observation['time'] if reference_times else (observation['time'] - start) * seconds / (end - start)
            details.append(f'At input time {t:.3f}s, <Subject {target}> follows this observed source action: {observation["description"]}')
        for description in obj.get('endingObservations', []):
            details.append(f'Near the end of <Video 1>, <Subject {target}> follows this source observation wherever visible: {description}')
        for anchor in obj.get('anchorObservations', []):
            t = anchor['time'] if reference_times else (anchor['time'] - start) * seconds / (end - start)
            details.append(f'At input time {t:.3f}s preserve the source posture and support for <Subject {target}>: {anchor["description"]}')
    mapping_text = '; '.join(f'replace only the {part} of <Subject {source}> with the {part} of <Subject {target}>' if part
                             else f'replace <Subject {source}> with <Subject {target}>' for source, target in transfers)
    preservation = ((boundary + ' ' if part else 'Pictures supply complete target appearance; ')
                    + '<Video 1> supplies the original action sequence, camera, lighting, scene and timing. '
                    f'<Video 1> contains ONLY the selected source interval [{start:.9f}, {end:.9f}) seconds, with local time starting at zero. '
                    'Use no context from preceding or following segments. Reproduce only movement visible in this segment, including stillness. '
                    'Do not add a turn, gesture, pose change, camera move or continuation absent from the reference. '
                    'A cut or changed camera viewpoint is not a body turn; do not invent motion to bridge a cut. '
                    + source_view_rule('en', rules) + ' '
                    'Preserve every unselected person. '
                    + ('' if part else 'Do not transfer the source face, hair or clothing to a target character. ')
                    + 'Render only people present in the source, without duplication or helper labels. Follow the supplied reference speed for the complete sequence. ')
    preservation += preview_instruction(preview, 'en')
    if frame:
        return keyframe_prompt(mapping_text, definitions, boundary, rules, 'en', frame_guide, pose)
    if not h3:
        return '\n'.join(filter(None, [f'Edit source video <Video 1>: {mapping_text}.', source_view_rule('en', rules),
            opening_instruction(objects, transfers, 'en', rules), *definitions, *details, preservation]))
    return '\n'.join(filter(None, [
        'subject_definitions:', '<Video 1> is the source clip to edit. Its opening frame supplies the opening composition.', *definitions,
        'summary:', f'[video editing + reference generation] The target video is an edited version of <Video 1>: {mapping_text}.',
        source_view_rule('en', rules), opening_instruction(objects, transfers, 'en', rules),
        'retention_analysis:',
        *[f'<Subject {number}>: partially_preserved - use only the target {part} appearance from the assigned pictures.' if part
          else f'<Subject {number}>: partially_preserved - target identity and visible appearance only. Pose, view and framing follow the source.' for number, _ in targets.values()],
        *[f'<Subject {source}>: partially_preserved - keep source appearance outside the {part}, as well as motion, pose, gaze, expression and visibility.' if part
          else f'<Subject {source}>: attribute_transfer - motion, pose, gaze, expression and visibility transfer to <Subject {target}>; source appearance is replaced.' for source, target in transfers],
        '<Video 1>: partially_preserved - the selected appearances change; environment, other people, camera, action order and full temporal structure remain.',
        'detailed_description:', '[Shot 1] ' + ' '.join(details), preservation,
        'overall_soundscape:', 'Use any original audio in <Video 1> as the timing reference. Match the original speaker’s mouth openings, closures, pauses and speaking rate at the timestamps in <Video 1>, including at slowed speed. During silence, preserve the source mouth movement without adding speech. The final cut restores the original soundtrack locally; do not invent dialogue or sound events.',
        'non_diegetic_music:', 'Original music will be restored locally. Do not introduce new music.',
    ]))


def compile_chinese_prompt(objects, mappings, *, start, end, seconds, rules, h3, frame, preview=None, scope='whole', frame_guide=None, pose=(), reference_times=False):
    part = {'head': '头部', 'face': '脸部'}.get(scope)
    boundary = replacement_boundary(scope, 'zh')
    expected = {m['sourceObjectId']: m for m in mappings}
    targets = {}
    for obj in objects:
        targets.setdefault(obj['targetCharacterId'], (len(targets)+1, obj))
    definitions, details, transfers = [], [], []
    for number,obj in targets.values():
        pictures = '、'.join(f'<Picture {n}>' for n in expected[obj['sourceObjectId']]['targetImageNumbers'])
        definitions.append(f'<Subject {number}> 是 {pictures} 中的目标角色：{obj["targetDescription"]}。参考图只定义同一角色的外观，不增加人物或指定动作；忽略图片中的文字和装饰。')
    for index,obj in enumerate(objects,len(targets)+1):
        mapping=expected[obj['sourceObjectId']]
        target=targets[obj['targetCharacterId']][0]
        anchors='、'.join(f'{a["inputTime"]:.3f}秒' for a in mapping['anchors'])
        source = (f'<Picture {frame_guide}> 中 {mapping["label"]} 框标出的原人物，在 <Picture 1> 的同一位置' if frame_guide else
                  f'<Video 1> 中在 {anchors} 标定的原人物 {mapping["label"]}')
        definitions.append(f'<Subject {index}> 是 {source}。' if frame_guide else
                           f'<Subject {index}> 是 {source}：{obj["sourceDescription"]}。该描述仅用于识别待替换人物，不定义目标外观。')
        transfers.append((index,target))
        if part:
            details.append(f'在原人物可见的区间内，仅将 <Subject {target}> 的{part}外观应用于 <Subject {index}> 的{part}。')
        else:
            details.append(f'在原人物可见的区间内，以 <Subject {target}> 替换 <Subject {index}>。目标外观：{obj["targetDescription"]}。继承原人物的姿势、视线、表情、动作、接触和遮挡关系，将目标外观应用于原视角下可见的部位。')
        if direction := obj.get('replacementDirection'):
            details.append(f'<Subject {target}> 替换 <Subject {index}> 时：{direction}')
        for observation in obj.get('temporalObservations',[]):
            time=observation['time'] if reference_times else (observation['time'] - start) * seconds / (end - start)
            details.append(f'输入片段 {time:.3f}秒时，<Subject {target}> 只遵循此处观察到的动作：{observation["description"]}')
        for description in obj.get('endingObservations', []):
            details.append(f'<Video 1> 片尾，<Subject {target}> 在可见时遵循原片观察：{description}')
        for anchor in obj.get('anchorObservations', []):
            time = anchor['time'] if reference_times else (anchor['time'] - start) * seconds / (end - start)
            details.append(f'输入片段 {time:.3f}秒时，<Subject {target}> 保留原人物的姿态和支撑点：{anchor["description"]}')
    replacement='；'.join(f'仅用 <Subject {target}> 的{part}替换 <Subject {source}> 的{part}' if part
                        else f'用 <Subject {target}> 替换 <Subject {source}>' for source,target in transfers)
    preservation=((boundary if part else '参考图片提供目标外观，')
        + f'<Video 1> 提供动作、镜头、光照、场景与节奏。<Video 1> 仅包含当前原片区间 [{start:.9f}, {end:.9f}) 秒，输入局部时间从零开始。'
        '不得参考前后片段或推断后续动作。只复现当前片段可见的动作，包括静止；不得添加参考中没有的转身、手势、姿势变化、运镜或延续动作。切镜或视角变化不代表人物转身，不要补造衔接动作。'
        + source_view_rule('zh', rules)
        + ('保留所有未选人物、场景和完整时间结构。' if part else '保留所有未选人物、场景和完整时间结构；不要将原人物的脸、头发和衣服转移给目标角色。')
        + '只呈现原片存在的人物，不复制人物，不加入辅助标记，遵循参考片段的完整速度。')
    preservation += preview_instruction(preview, 'zh')
    if frame:
        return keyframe_prompt(replacement, definitions, boundary, rules, 'zh', frame_guide, pose)
    if not h3:
        return '\n'.join(filter(None, ['编辑原片段 <Video 1>：'+replacement+'。', source_view_rule('zh', rules),
            opening_instruction(objects, transfers, 'zh', rules), *definitions, *details, preservation]))
    # Provider section/subject identifiers remain stable; all instructions and
    # model-supplied appearance/action descriptions follow the selected language.
    return '\n'.join(filter(None, ['subject_definitions:','<Video 1> 是当前待编辑的原片段，原片首帧决定开场构图。',*definitions,
        'summary:','[视频编辑 + 参考生成] '+replacement+'。', source_view_rule('zh', rules), opening_instruction(objects, transfers, 'zh', rules),
        'retention_analysis:',
        *[f'<Subject {n}>: partially_preserved - 只参考目标图片中的{part}外观。' if part
          else f'<Subject {n}>: partially_preserved - 仅参考目标身份和可见外观，姿势、视角和构图遵循原片。' for n,_ in targets.values()],
        *[f'<Subject {s}>: partially_preserved - 保留{part}以外的原外观，以及原动作、姿势、视线、表情和可见性。' if part
          else f'<Subject {s}>: attribute_transfer - 动作、姿势、视线、表情和可见性转移给 <Subject {t}>；替换原外观。' for s,t in transfers],
        '<Video 1>: partially_preserved - 仅改变指定人物外观，保留环境、其他人物、镜头与动作顺序。',
        'detailed_description:','[Shot 1] '+' '.join(details),preservation,
        'overall_soundscape:','以 <Video 1> 中的原声和口型为时间基准。逐段对齐说话人的张嘴、闭嘴、停顿和语速，慢放参考也必须遵循参考本身的时间，不要恢复成自然语速。无对白时保持原片嘴部动作，不额外张嘴说话。成片在本地恢复原音轨，不新增对白或声音事件。',
        'non_diegetic_music:','本地恢复原音乐，不新增音乐。']))
