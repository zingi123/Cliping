# SPEC (config/*.json wins in any conflict)

Canvas 1080x1920 (9:16). Rects are [x,y,w,h] px, origin top-left. Safe zone: keep faces and key text out of the bottom 15% and right 12%.

## A. Layouts (config/layouts.json)
split_50, game_big, cam_bottom, cam_circle, cam_corner, blur_bg, player_big, three_stack, cam_full. Each clip's moment type (punchline, face_reaction, gameplay_action, calm_story, wide_16_9) limits which layouts may be chosen. cam_src/game_src crops are per source video.
Observed in vidIQ research: top-facecam/bottom-content split is the most common; some start with a fullscreen face hook; PiP facecam top-right also occurs.

## B. Subtitles (config/subtitle_styles.json + animations.json)
11 styles = 4 core (montserrat_pop, anton_bounce, archivo_glow, poppins_italic_bounce) + 7 extra. English only, word-level sync, y=62%, <=2 lines, <=4 words per line, always black stroke, NO background box. Animation in <= 0.5 s. One key word per line in a contrasting color. font_mix only on punchlines. Size = largest <= size_max that keeps the longest line <= 88% width.

## C. Sound (config/sfx_plan.json, effects.json)
Voice loudest. Final -14 LUFS. SFX 12-18 dB under voice; music 25-30 dB under voice, ducked -8 dB for 0.3 s on big SFX; SFX high-pass 150 Hz (except hit, boom, bass_drop, heartbeat, ambient_hum, sad_trombone). SFX starts 2 frames before the visual event, never on a key word. 3 variants per type, random pitch +-5%, volume +-2 dB. Density: minimal (<=3/30 s), light (<=5, default for reaction clips, keep original stream audio), standard (<=8). 0.5 s silent tail. Mastering: compressor -> limiter -> two-pass loudnorm (see sfx_plan.json 'mastering_chain'). Royalty-free sounds only.
Punchline timeline: riser (1.5 s) -> music mute 0.4 s -> hit + bass_drop + air + zoom punch -> reaction SFX -> silence.

## D. Random recipe per video (config/random_rules.json, presets.json)
Per clip pick layout, style (font+animation), SFX density, effects, music. Never the same layout/style/animation twice in a row; batch of 9 uses >=5 layouts and >=5 styles (relaxed while fonts are missing); weights from the preset; locks allowed; optional seed; pass the last recipe as history across batches.

## E. Acceptance checklist
[ ] 9 layouts render at 1080x1920 without overlap/clipping and match assets/previews/
[ ] Every style renders with its exact font, no background box, readable on dark and bright frames
[ ] Animations finish within 0.5 s and are word-synced
[ ] SFX follow sfx_plan.json; voice loudest; final -14 LUFS; 0.5 s tail
[ ] Picker passes tools/test_pick_combo.py logic in the new language (no repeats, 5/5 rule, seed)
[ ] Old layouts/styles/SFX logic and their UI/config deleted; unrelated features still work
[ ] Changelog (added/modified/deleted) delivered
