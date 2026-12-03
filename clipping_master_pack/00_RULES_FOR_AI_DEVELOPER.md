# WORKING RULES (obey before doing anything)

This folder is the SINGLE SOURCE OF TRUTH for: layouts, English subtitle styles + animations, sound effects/mix, random recipe picking.

1. Do NOT write or delete any code yet. First reply with:
   a) what you found in the project (language, framework, video engine),
   b) the exact list of files you will ADD, MODIFY and DELETE,
   c) anything unclear or conflicting between this pack and the existing code.
   Then STOP and wait for my reply "approved".
2. Work in phases, stop after each: Phase 1 layouts -> Phase 2 subtitle styles + animations -> Phase 3 SFX + mix + effects -> Phase 4 random picker (port tools/pick_combo.py logic) -> Phase 5 optional overlays.
   After each phase show proof (rendered sample frames/video or test output) and wait for "next".
3. Use ONLY the values in config/*.json. Do not improve, rename, reorder or reinterpret them. Read values from the config files, never hard-code. If a value looks wrong or impossible, ask.
4. Do NOT add features, options, presets, dependencies or UI that are not in this pack. Do NOT touch anything unrelated.
5. REPLACEMENT RULE: anything in the current project that does the same job as layouts / subtitle styles / animations / SFX-mix / random picking but differs from this pack (old layouts, old subtitle styles, old SFX logic, their presets, UI options, config, unused code) must be DELETED and replaced by this pack. Do not keep legacy options and do not merge old with new. Before deleting, list the items and wait for approval (rule 1). If unsure whether something is related, keep it and ask.
6. Fonts: use exactly the font in each style. If a font file is missing, STOP and report it. The only allowed fallback is the one marked "approved_fallback" in subtitle_styles.json. Never substitute silently.
7. Subtitles: English only, NO background boxes/bars/pills; readability from stroke and shadow only.
8. Never claim something works unless you ran it. If you could not test it, say so.
9. Every phase report: files added / modified / deleted + which checks pass/fail (docs/SPEC.md checklist).
