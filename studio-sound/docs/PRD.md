# PRD: Studio Sound from a Phone

Dec 2, 2026 · @shaikds

## Summary

Musicians record themselves on their phones every day, and it sounds poor: background noise, room echo, a cheap microphone and the phone's own processing. Studio Sound lets them upload that video and get the same video back with clean, studio-like sound, for any single instrument, without a single note changed.

- **Product:** a free, open-source AI model plus a simple web app: upload, clean, download.
- **For:** musicians who record on phones (students, teachers, hobbyists, creators), and developers and researchers who build on the open model.
- **Why now:** 2026 research made each piece workable, but no open tool combines them for solo instruments at full audio quality.
- **Success:** listeners prefer our result over existing tools in blind tests, the notes never change, and most people who try it download their result.
- **Constraint:** a research release under non-commercial licenses. No paid product in version 1.

## Problem and opportunity

No option today gives a musician studio-quality sound from a phone recording quickly, cheaply and without changing the performance. Each existing option fails on at least one of those.

The damage in a phone recording stacks up: the room adds echo, the background adds noise, the small microphone colors the tone, and the phone adds automatic volume swings, clipping and compression. Fixing one problem at a time doesn't work well, because they interact.

| What people use today | What it does well | Why it falls short |
| --- | --- | --- |
| The phone's own recording | Instant, free | Its processing is tuned for speech and adds volume swings and compression |
| Speech cleanup tools | Excellent on voices | Built for voices, not instruments |
| Professional audio repair software | Powerful and precise | Needs an expert, time and a paid license |
| Music AI restorers such as [SonicMaster](https://arxiv.org/html/2508.03448v1) | Fix many problems at once | Also re-master the sound, which changes the performance |
| Research models for solo instruments ([DSME](https://arxiv.org/pdf/2609.03357)) | Prove the idea works | 16 kHz audio only, noise and echo only, no app |
| A studio or a good microphone | The best sound | Costs money and planning; kills spontaneous recording |

**The opportunity:** be the first open tool that restores solo-instrument phone recordings at full quality while keeping the performance exactly as played.

## Goals and non-goals

Version 1 wins on sound quality and faithfulness, not on features or speed.

**Goals**

1. **Studio-like sound from any phone:** remove background noise and room echo, and undo phone-mic coloring, volume swings, clipping, compression and lost high frequencies.
2. **Faithful:** the notes, timing, dynamics and the player's own tone stay exactly as played.
3. **Any single instrument** with one model, with no setup by the user.
4. **Effortless:** upload a video, get the same video back with clean sound.
5. **Open:** release the model, the training simulator and a real-world test set so others can build on them.

**Non-goals for version 1**

- Singing voice
- Mixing or mastering (making it sound "produced")
- Removing other music playing in the room, such as a backing track or band
- Live, real-time cleanup or on-phone processing
- A paid or commercial product
- Stereo output

## Users and use cases

The primary user is a musician who already records on a phone and wants it to sound professional without learning audio engineering. These personas are working assumptions; validate them with 5–10 short interviews before beta.

| Persona | Situation | What they need most | Priority |
| --- | --- | --- | --- |
| Social media musician | Posts covers and performances as short videos | Video stays in sync; sound that stands out in the feed | Primary |
| Music student | Records practice, assignments and audition tapes at home | Sounds like them, only cleaner; free | Primary |
| Music teacher | Records demos and reviews students' phone recordings | Hears every detail of the playing, nothing invented | Secondary |
| Hobbyist | Records for fun, family or friends | Zero settings, one button | Secondary |
| Developer or researcher | Builds on the open model, simulator and test set | Weights, code, documentation, reproducible scores | Secondary |

**User stories**

- As a social media musician, I want to upload my phone video and get it back with clean sound, so I can post it without re-recording.
- As a music student, I want my audition tape to sound like a studio take of my own playing, so judges hear my skill, not my room.
- As a music teacher, I want cleaned recordings to keep every mistake and nuance, so my feedback stays honest.
- As any user, I want to hear before and after side by side, so I trust the result before I download it.
- As any user, I want a clear warning when my recording has other music in it, so I know why the result isn't perfect.
- As a developer, I want to run the model from a script on my own GPU, so I can clean recordings in bulk or build my own app.

## Scope

Version 1 is one excellent path: a single solo instrument, uploaded, cleaned and returned. Everything that widens the path waits. Limits marked "proposed" are product decisions to confirm.

| Area | Version 1 | Later |
| --- | --- | --- |
| Input | Video (MP4, MOV) or audio (WAV, MP3, M4A), up to 10 minutes (proposed) | Longer files, batch upload |
| Instruments | Any single instrument, except singing (owner decision 2026-12-11: distorted electric guitar and drums are in scope) | Singing voice |
| What it fixes | Noise, room echo, mic coloring, volume swings, clipping, compression, lost highs | Removing a backing track or other players |
| Output | Original video with the new sound, plus a 48 kHz mono WAV | Stereo, MP3 export, loudness presets for social platforms |
| Quality engine | Cleaner + GAN polisher | Optional "maximum quality" mode with the diffusion polisher |
| Where it runs | Web app on a GPU server; open model with a command line, Python package and hosted demo | Phone app; live cleanup; on-device processing |
| User controls | None needed; optional instrument override | A "faithful ↔ polished" strength slider |

## User flow

The user never makes a technical choice: they upload, wait, compare and download. The only question the app may ask is whether to continue when it hears other music.

&#91;embedded content: user flow · upload to download, with warning and error paths\]

Requirement IDs (F1–F12) point to the functional requirements below. Cancelling at the warning ends the flow with nothing processed.

## Functional requirements

Sixteen requirements cover the app and the open release; twelve are must-haves for version 1. Priorities are dropdowns, so you can re-rank them in place.

| ID | Requirement | Priority | Done when |
| --- | --- | --- | --- |
| F1 | Upload video or audio (MP4, MOV, WAV, MP3, M4A) from a phone or computer | P0: must have | Uploads work in mobile and desktop browsers; unsupported files get a clear message |
| F2 | Extract the audio and keep it in sync with the video | P0: must have | The returned video drifts by no more than one frame from start to end |
| F3 | Detect the instrument automatically | P1: should have | The detected instrument is shown; a failed detection never blocks cleaning |
| F4 | Let the user correct the instrument | P2: later | One tap changes it and re-runs the cleaning |
| F5 | Warn when other music or singing is present | P0: must have | The warning shows before processing, and the user can continue anyway |
| F6 | Clean the sound with the cleaner and polisher | P0: must have | Meets every quality requirement in the next section |
| F7 | Show progress while processing | P0: must have | A progress bar and a time estimate are visible throughout |
| F8 | Compare before and after | P0: must have | One toggle switches between original and cleaned at the same playback position |
| F9 | Download the video with the new sound | P0: must have | Same resolution and frame rate as the upload; only the audio changes |
| F10 | Download the cleaned audio | P0: must have | 48 kHz mono WAV, 24-bit (proposed) |
| F11 | Handle long recordings in overlapping pieces | P0: must have | No audible seams where pieces join, in listening checks |
| F12 | Show clear errors | P0: must have | Every failure (too long, no audio, processing error) gives a plain message and a next step |
| F13 | Return to a result later | P1: should have | A private link works until the file is deleted (see retention) |
| F14 | Open model as a Python package and command line | P0: must have | One install and one command clean a file on a single GPU |
| F15 | Hosted public demo | P1: should have | Accepts short clips without an account |
| F16 | Publish the damage simulator and real-world test set | P0: must have | Released with documentation and baseline scores |

## Quality and non-functional requirements

Faithfulness is a hard gate: a cleaner-sounding result that changes a note fails. Numbers marked "proposed" are starting targets to confirm after the first GPU test run.

| ID | Requirement | Priority | Done when |
| --- | --- | --- | --- |
| Q1 | Listeners prefer our result | P0: must have | In blind A/B tests on real recordings, ours wins at least 60% of comparisons against every baseline (proposed) |
| Q2 | No changed notes | P0: must have | The pitch-and-timing checker flags no note changes on any test clip |
| Q3 | Better than the input on real recordings | P0: must have | Higher automatic quality score ([Audiobox Aesthetics](https://arxiv.org/html/2502.05139v1)) than the input for every instrument family |
| Q4 | Beats published research | P0: must have | Better than published baselines on the simulated test set, using the [MSR Challenge](https://arxiv.org/html/2601.04343v1) scores |
| Q5 | Fast enough | P1: should have | Processing takes no more than twice the clip's length on one server GPU (proposed) |
| Q6 | Size limits | P0: must have | Up to 10 minutes and 1 GB per file (proposed) |
| Q7 | Privacy | P0: must have | Uploads and results deleted after 24 hours (proposed); never used for training without opt-in |
| Q8 | License-compliant release | P0: must have | Release terms are non-commercial, matching the borrowed models' licenses (BS-RoFormer-SW: CC-BY-NC-SA-4.0; A2SB: NVIDIA non-commercial) |
| Q9 | Works on phones and is accessible | P1: should have | Usable in mobile browsers; every control works by keyboard and screen reader |
| Q10 | Reproducible | P1: should have | Training settings and scores published; results can be reproduced on a 24 GB GPU |

## Model and system

The product is a two-step model inside a thin app. We fine-tune the part that understands instruments and build everything that makes it a phone-to-studio tool. Full design: [Reuse vs. Build Architecture](https://claude.ai/artifact/2VTrYEqy9GFVL7CvK1t1ny).

| Part | What it does | Origin |
| --- | --- | --- |
| Instrument detector | Labels the instrument as an optional hint | Used as-is (ready-made tagger) |
| Step 1: cleaner | Removes noise, echo and phone damage while keeping every note | Core fine-tuned from BS-RoFormer-SW; new output layer |
| Step 2: polisher | Adds back fine detail as a small correction | Version 1 built new (GAN); version 2 fine-tuned from A2SB |
| Damage simulator | Turns clean studio tracks into realistic fake phone recordings for training | Built new from public room, noise and mic recordings |
| Note-change checker | Proves no note or timing changed | Built new |
| App shell | Upload, music check, processing in pieces, video re-assembly | Built new around standard audio and video tools |

**Key design facts.** The model works at 44.1 kHz and the app delivers 48 kHz inside the video; the difference is inaudible. Processing runs on a GPU server after upload and hears the whole clip at once. Training uses about 350 hours of public studio recordings and the university's RTX 4090 cluster.

## Success metrics

The north star is simple: after hearing the result, does the user download it? A download means the cleaned sound beat their original in their own ears. All targets are proposed starting points for the beta.

| Type | Metric | Target (proposed) | How we measure |
| --- | --- | --- | --- |
| North star | Share of finished cleanings that get downloaded | 70% or more | App events |
| Quality | Blind A/B wins against each baseline | 60% or more | Listening tests on real recordings |
| Faithfulness | Clips with a flagged note change | Zero | Note-change checker on the full test set |
| Real-world lift | Automatic quality score, output vs. input | Higher for every instrument family | Audiobox Aesthetics on real recordings |
| Reliability | Uploads that finish without an error | 95% or more | App events |
| Speed | Median processing time | No more than twice the clip length | Server logs |
| Retention | Users who clean a second recording within 30 days | 30% or more | App events |
| Guardrail | Beta users who say the result sounds worse than their original | 10% or less | Short beta survey |
| Community | Model downloads, code stars, citations | Set after launch | Hugging Face and GitHub stats |

## Release plan

Five phases, each opened by a measurable gate. No dates yet: a one-hour test run on the GPU cluster in phase 1 sets the schedule.

&#91;embedded content: release plan · 5 phases, 4 gates\]

The quality gate after phase 2 is the go/no-go for showing the product to anyone outside the team.

## Dependencies, risks and open questions

The riskiest item isn't technical: whether we may publish model weights trained on RawStems audio. Check it in stage 1, before training at scale.

**Dependencies**

| Dependency | Needed for | Status |
| --- | --- | --- |
| University RTX 4090 cluster | All training | Booking to confirm |
| [BS-RoFormer-SW](https://arxiv.org/html/2602.09042v1) weights (CC-BY-NC-SA-4.0) | The cleaner | Public; keep our own copy, since its host has moved once |
| [A2SB](https://github.com/nvidia/diffusion-audio-restoration) weights (NVIDIA non-commercial) | Polisher version 2 | Public |
| [RawStems](https://arxiv.org/html/2505.21827v1) studio tracks | Training data | Public for research; publication terms to check |
| Public noise, room and microphone recordings | The damage simulator | Public |
| Real-world test sets (CCF-AATC 2026, Solos, MSR Challenge) | Testing | Public; confirm access |
| A GPU server for the app and demo | Hosting | Not chosen; cost unknown |

**Risks**

| Risk | What it would hurt | How we reduce it |
| --- | --- | --- |
| Training on simulated damage doesn't carry over to real phones | Quality on real uploads | Realistic simulator; tests on real recordings; optional small set of our own recordings |
| The model removes sounds that belong to the music (breath, finger noise) | Faithfulness and trust | Dry studio tracks as targets; note-change checker; listening reviews |
| We can't publish the model weights | The open release | Check terms in stage 1; fallback is releasing code and simulator, with weights trained on clearer-licensed data |
| GPU hosting costs | Demo availability | Short-clip limit and a queue on the public demo |
| Users upload clips with background music | Results and reviews | Detect it and warn (F5) |

**Open questions**

- [ ] Confirm the proposed limits: 10 minutes, 1 GB, deletion after 24 hours
- [ ] Confirm the targets: 60% A/B wins, 70% download rate
- [ ] Choose where to host the app and demo, and the monthly budget
- [ ] Check the RawStems / Mixing Secrets terms for publishing weights
- [ ] Pick the product name
- [ ] Revisit recording a small real phone-plus-good-mic test set (declined for now)

## Related documents

- [Studio Sound Summary](https://claude.ai/artifact/47Q1YkY3c2wLYGTvNqzxee): one-page executive summary
- [Reuse vs. Build Architecture](https://claude.ai/artifact/2VTrYEqy9GFVL7CvK1t1ny): what is fine-tuned, built new or used as-is
- [Noisy → Studio research doc](https://claude.ai/artifact/8NQSCAsH4n6ugDS6hynFMr): state of the art, data, training, testing and sources
