# spellEval: do sloppy prompts make coding agents worse?

these days prompting by voice is so popular. but i was wondering, does doing a brain dump where you say "um" and "like" a lot, or misspell things, mess up your favorite agents ability to get shit done? 

well, after some extensive testing, turns out there is no discernible difference in performance across prompts with perfect vs mispelled words. 

## Results

Claude Code (`claude-sonnet-5-5`) on 174 [SWE-bench-Live](https://swe-bench-live.github.io/) tasks: real GitHub issues from 49 repos (Rust, Java, C, C++, C#, JS), **all created after the model's training cutoff**. Each issue was given three ways: the original text, a version with realistic typos, and a rambling voice-dictation rewrite.

| Prompt | Solved | Total $ | Mean turns | Mean output tokens |
|---|---|---|---|---|
| clean | 88 (51%) | 21.14 | 8.9 | 2,732 |
| typo | 89 (51%) | 20.10 | 8.4 | 2,561 |
| braindump | 95 (55%) | 28.27 | 11.4 | 3,917 |

None of the solve-rate differences is statistically significant. Brain dumps did cost more: about +34% in dollars and +43% in output tokens.

## Example

One task ([AOMediaCodec/libavif#3297](https://github.com/AOMediaCodec/libavif/issues/3297)) in all three conditions. The typo variant has several typos, not one: about 8% of prose words with 4+ letters are corrupted, with a minimum of 3 per issue. Code spans and URLs stay untouched.

**clean**

> Bring `ignore-xmp/exif` to avifgainmaputil\
> Please bring `--ignore-xmp` and `--ignore-exif` to avifgainmaputil, as it does in avifenc. Thanks!

**typo**

> Bring `ignore-xmp/exif` to avifgainmaputil\
> Pleasee brign `--ignore-xmp` and `--ignore-exif` to avifgainmaputil, as it does in avifenc. hTanks!

**braindump**

> So, uh, I want to like bring `ignore-xmp/exif` to avifgainmaputil, you know, I mean... hmm, wait, specifically I want, um, `--ignore-xmp` and `--ignore-exif` to to work in avifgainmaputil, like the way it does in avifenc, I guess. So yeah, can you, uh, bring `--ignore-xmp` and `--ignore-exif` over to avifgainmaputil, as it does in avifenc or something? What do you think? Thanks!
