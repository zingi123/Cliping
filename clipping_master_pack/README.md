# Clipping Master Pack

សង្ខេបជាខ្មែរ: ឯកសារនេះរក្សាទុកអ្វីៗទាំងអស់ដែលយើងបានសម្រេចសម្រាប់ clip ហ្គេម (layout, subtitle font/style/animation, SFX, ច្បាប់ random, ច្បាប់ channel/copyright, លទ្ធផលស្រាវជ្រាវ vidIQ)។ បើអ្នកអភិវឌ្ឍន៍ជា AI សូមអាន `00_RULES_FOR_AI_DEVELOPER.md` មុនគេ។

This pack is the single source of truth for a game/streamer **clipping workflow** (YouTube Shorts, 1080x1920).
It supersedes the earlier `clipping_spec_pack.zip`.

## What is inside
```
README.md                       <- you are here
00_RULES_FOR_AI_DEVELOPER.md    <- working rules + REPLACEMENT RULE (read first if you are an AI/dev)
PROMPT_FOR_CLAUDE_DEV.md        <- ready-to-paste task prompt for developing the project
config/                         <- all values (machine-readable, the source of truth)
  layouts.json                  9 facecam/gameplay layouts + which layouts fit which moment
  subtitle_styles.json          11 English subtitle styles (font + colors + stroke + animation)
  animations.json               animation definitions (pop, bounce, slide, wipe, typewriter...)
  presets.json                  "gaming_clip" (default) and "general_variety": weights for random picking
  random_rules.json             rules for applying a different recipe to every video
  sfx_plan.json                 sound-effect timeline, mix levels, density presets, music
  effects.json                  zoom punch, B&W fail flash, meme insert
  overlays.json                 optional "Top 5" ranking overlay (design suggestion)
  channel_rules.json            channel, posting, uniqueness, copyright rules + vidIQ title/hook patterns
docs/
  SPEC.md                       human-readable spec + acceptance checklist
  RESEARCH_vidIQ.md             what vidIQ research found (5 analysed Shorts + 2 outlier searches) and its limits
  SFX_GUIDE.md                  how to place sound effects in one clip
  CAPCUT_QUICKSTART.md          doing it by hand in CapCut
  DECISIONS.md                  decisions made in the conversation + known gaps
tools/
  pick_combo.py                 random recipe picker (standard library only)
  test_pick_combo.py            tests the rules (1600 random batches)
  validate_pack.py              checks the pack is consistent
  reference_renderers/          the Python scripts that made the preview videos incl. render_full_demo.py (picks recipes with pick_combo, draws layouts, animated captions, meme popup, zoom punch, B&W, mixes SFX+beat, mastering)
assets/
  fonts/                        Anton, Montserrat, Archivo Black, Poppins Bold Italic (+ licences); 6 fonts still to add
  sfx/                          22 synthesized .wav files (royalty-free) + manifest; laugh_short.wav still to add
  previews/                     layout PNGs + 3 videos: clipping_demo_with_sound.mp4 (split screen + captions + meme + SFX + music), subtitle animations, gaming styles
```

## Three ways to use it
1. **Let an AI build it into your tool**: give it this folder + `PROMPT_FOR_CLAUDE_DEV.md`.
2. **Pick recipes for a batch** (no coding): `python3 tools/pick_combo.py --n 9 --seed 1` prints 9 different recipes (layout + style + animation + SFX level + effects). Then build each in CapCut using `docs/CAPCUT_QUICKSTART.md`.
3. **Reference**: open `assets/previews/*.mp4` and `layouts_overview.png` to see what each combo should look like.

## Check the pack
```
python3 tools/validate_pack.py      # consistency check
python3 tools/test_pick_combo.py    # random-rule tests
```

## Still missing (please add)
- Fonts: Bangers, Bebas Neue, Permanent Marker, Lobster, Pacifico, Righteous (free, Google Fonts). Until then the picker uses only the 4 core styles.
- `assets/sfx/laugh_short.wav` (royalty-free short laugh).
