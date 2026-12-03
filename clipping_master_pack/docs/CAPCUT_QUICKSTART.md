# Doing a recipe by hand in CapCut
1. Run `python3 tools/pick_combo.py --n 9` to get 9 recipes (layout, style, animation, SFX level, effects).
2. Layout: use the rectangles in config/layouts.json (canvas 1080x1920). Compare with assets/previews/layouts_overview.png.
3. Captions: Auto Captions -> English. Text -> Style: font from the recipe, fill/key color, black outline, shadow (see config/subtitle_styles.json; CapCut outline numbers are roughly 1/3 of the px values here). No background.
4. Animation: Text -> Animation -> In: pick the matching preset (word_pop = Pop, bounce_in = Bounce/Spring, slide_up = Slide Up, fade_stretch = Fade, wipe = Wipe, typewriter = Typewriter). Duration <= 0.5 s. "Highlight" in the caption panel can imitate the active-word color.
5. Sound: add SFX from assets/sfx following docs/SFX_GUIDE.md; voice loudest; keep a 0.5 s silent end.
6. Save each as a preset only if you want to reuse it; otherwise vary per clip as the recipes say.
