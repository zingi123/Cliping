# Decisions from the conversation and known gaps
- Goal: one main YouTube channel doing game/streamer clip Shorts; 8-9 clips from each 1-2 hour live; many posts per day but quality over quantity (see config/channel_rules.json).
- Same outfit of the streamer is NOT a problem; keep layout, subtitle style, animation, hook, title and thumbnail different between clips.
- Layouts: 9 facecam/gameplay layouts (final). Subtitles: English only, no background boxes, mixed colors and fonts; Oswald removed; Poppins italic added; the table of 9 combos pasted by the user was merged with our list.
- Final subtitle library = 11 styles (4 core confirmed by vidIQ research + 7 extra). The earlier 9-style and "clean" lists are superseded.
- Animations: word pop, bounce in, slide up, fade+stretch, pop+wobble, minimal fade, wipe, typewriter+bounce, bounce out (+ optional zoom_punch, glitch, key_shake). Max 0.5 s.
- SFX: royalty-free only; synthesized starter pack included; default density "light" because breakout streamer clips mostly kept original stream audio.
- Developer prompt: ask first, phases, use only these values, and DELETE older conflicting features (replacement rule).
## Known gaps
- 6 fonts missing (Bangers, Bebas Neue, Permanent Marker, Lobster, Pacifico, Righteous); Poppins ExtraBold Italic uses Poppins Bold Italic as approved fallback.
- laugh_short.wav missing; synthesized SFX are basic and unreviewed by ear; sad_trombone is crude.
- Style sizes for fonts not rendered here are estimates. Preview videos use placeholder shapes, not real footage, and have no audio.
- Khmer subtitles are not covered (English only, as requested).
- vidIQ findings come from a handful of videos; use them as hints, not rules.
