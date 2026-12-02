# Noisy → Studio: Instrument Restoration Model — Research

Dec 2, 2026 · @shaikds

## The short version

Build a two-step model that turns a noisy phone recording of one instrument into a clean, studio-like recording at full audio quality (48 kHz). Train it on about 350 hours of clean studio recordings of single instruments, which a computer deliberately "damages" to sound like phone recordings. What you release openly: the model, the damage simulator, and a test set of real recordings. Nothing like this exists in the open yet.

- **The model.** Step 1 cleans the recording and stays faithful to what was played. Step 2 polishes the result, adding back fine detail without changing the notes. Step 2 starts as a GAN (a model trained against a "critic" that tries to spot fakes). A slower diffusion-style version comes later as an experiment.
- **The data.** Mostly RawStems (raw studio tracks of single instruments), plus a few smaller sets. Each training example is made on the fly: add room echo, then background noise, then the sound of a phone microphone, then the phone's own processing and compression.
- **The testing.** Three levels: computer-damaged recordings (where we have the clean original), real phone recordings with clean originals (a 2026 challenge set), and real recordings with no clean original, scored by an automatic quality judge. A separate check catches the model changing notes. Finally, people listen blind.
- **Main risk.** The model only ever trains on simulated damage, so it may do worse on real phones. The tests on real recordings show how big that gap is.

## What we decided

One open-source model takes a noisy recording of one instrument, from any phone or recorder, and returns a clean version that sounds as if it was recorded close-up in a studio, at 48 kHz.

| Question | Decision |
| --- | --- |
| Goal | Open-source research release, aiming for the best possible quality. Training data may be non-commercial |
| Task | One model for any single instrument (no singing in version 1) |
| What it fixes | Background noise, room echo, and phone problems: the mic's colored sound, automatic volume changes, clipping (distortion from being too loud), compression, and lost high frequencies |
| What it doesn't do | Mixing or mastering (making it sound "produced"); removing other music playing in the room |
| Faithfulness | Keep the notes, timing, loudness changes and the player's own tone. Only rebuild what was lost |
| Where it runs | On a GPU server, after the recording is done (not live). It hears the whole clip before deciding |
| Instrument detection | An existing ready-made tool, not part of the research |
| Data | Public datasets only, plus computer-made damage |
| Testing | Scores on simulated damage, automatic quality scores on real recordings, and blind listening tests against existing tools |
| Output | 48 kHz mono WAV file; the app puts the clean sound back into your video |
| Computers | The university's RTX 4090 GPU cluster |

## What already exists

No open model today cleans up phone recordings of any solo instrument at full audio quality. That gap is your contribution. The closest music work only handles 16 kHz audio (phone-call quality, missing the upper half of what we hear), only fakes noise and echo, and trained on about 5,000 three-second clips.

The building blocks exist in three neighboring fields: splitting songs into instruments, restoring damaged music, and cleaning up speech.

| Work | What it handles | How it works | What we borrow |
| --- | --- | --- | --- |
| [Kandpal et al., 2022](https://arxiv.org/abs/2204.13289) | Solo instruments, 16 kHz | Cleans a spectrogram (a picture of frequencies over time), then a second model turns it back into sound | The original problem setup; a baseline to beat |
| [DSME, 2026](https://arxiv.org/pdf/2609.03357) | Solo instruments, 16 kHz | A cleaner, plus a critic that listens in musical pitch steps, plus a penalty for changing pitch | The music-aware critic and pitch penalty |
| [MSR Challenge, 2026](https://arxiv.org/html/2601.04343v1) | Single-instrument tracks pulled out of finished songs, 48 kHz | Winner: a chain of BS-RoFormers (transformers that look at each frequency band), trained simply to match the clean answer | The main model design; clean data beats lots of data |
| [Apollo, 2025](https://arxiv.org/abs/2409.08514v2) | Music damaged by MP3-style compression | Band-by-band transformer with a GAN critic | Handling high-quality audio band by band |
| [A2SB, NVIDIA 2025](https://research.nvidia.com/labs/adlr/A2SB) | Music, 44.1 kHz | Diffusion-style model that moves step by step from the damaged sound to the clean one; handles hour-long audio | Diffusion that starts from the damaged audio; long recordings |
| [SonicMaster, 2026](https://arxiv.org/html/2508.03448v1) | Full songs | Generative model working in a compressed audio format; fixes 19 kinds of damage; steerable with text | Its list of damage types (it also masters, which we don't want) |
| [FINALLY, 2024](https://arxiv.org/html/2410.05920v3) | Speech, 48 kHz | GAN, with a pretrained speech model used as a "judge" | GANs aim for the single most likely clean sound, so they invent less |
| [GAP-URGENet, 2026 winner](https://arxiv.org/abs/2604.01832) | Speech with any kind of damage | Combines a faithful cleaner with a generative model | Combining both kinds wins |
| [RE-USE, NVIDIA 2026](https://arxiv.org/html/2603.02641v1) | Speech with any kind of damage | Train a cleaner, freeze it, then train a GAN that adds a small fix on top | The two-step recipe; a better target for echo removal |
| [NPU-ASLP, 2026](https://arxiv.org/pdf/2610.15464) | Music played on speakers and re-recorded on phones, 16 kHz | Small model (3M parameters) predicting the clean sound directly | A small direct model beat a 550M-parameter generative model on real phone recordings |

Three lessons keep repeating:

- **Faithful first.** In the 2026 music restoration challenge, the top two teams used simple "match the answer" training. Teams using GAN critics placed third to fifth, and nobody entered a diffusion model.
- **Generative models as polishers.** Recent speech winners pair a faithful cleaner with a generative model that adds back detail.
- **Clean training data sets the ceiling.** If the "clean" examples contain hiss, the model learns to keep hiss.

## The recommended model

Use two steps. Step 1 cleans faithfully; step 2 polishes. This matches what won the 2026 music and speech challenges, and it fits your "don't invent anything" rule.

&#91;embedded content: model architecture · 2 stages + residual\]

Step 2 sees both the noisy input and step 1's result. Its output is added on top of step 1's result instead of replacing it.

**Step 1: the cleaner.** A band-split transformer ([BS-RoFormer](https://arxiv.org/abs/2309.02612v2) or [Mel-RoFormer](https://arxiv.org/pdf/2310.01809)). It cuts the sound into frequency bands and looks at the whole clip at once.

- Have it output the clean sound directly, not a "mask". A mask can only turn existing parts of the sound up or down. It can't recreate high frequencies the phone threw away or undo the mic's colored tone; [predicting the sound directly](https://arxiv.org/pdf/2610.15464) can.
- Tell it how loud each frequency band is, not just its shape, so it knows which bands the phone weakened.
- Train it to match the clean recording (simple difference scores on the sound wave and on spectrograms) until it stops improving. Then freeze it.

**Step 2: the polisher.** It takes step 1's result and the noisy input, and predicts a small correction to add. Because it only adds a correction, it mostly fixes spots that step 1 made too smooth, instead of re-inventing the sound ([RE-USE](https://arxiv.org/html/2603.02641v1)).

- **Version 1: GAN polisher, one pass.** Critics that listen at several levels of detail and in musical pitch steps, plus a penalty if the notes change ([DSME](https://arxiv.org/pdf/2609.03357)).
- **Version 2: diffusion-style polisher, a few passes.** A Schrödinger bridge or flow-matching model (diffusion methods that move step by step from one sound to another). It starts from step 1's result, not from random noise ([A2SB](https://research.nvidia.com/labs/adlr/A2SB)). Comparing it with the GAN is a good research experiment.

**Instrument label (optional).** The ready-made detector's label is fed to the model as a hint. Report results with and without it.

| Other design | Why it's not the main design |
| --- | --- |
| Diffusion starting from random noise | Invents the most; slow; breaks the "faithful" rule |
| Working in a compressed audio format (SonicMaster-style) | The compression can change the player's exact tone |
| Spectrogram plus a separate sound generator (Kandpal-style) | Loses fine detail; the generator adds glitches on sharp attacks |
| Mask-only cleaner | Can't add back missing highs or undo the mic's tone |
| A chain of single-job models (remove noise, then echo, then...) | Mistakes pile up; one model trained on combined damage handles problems that interact |

Which parts to start from pretrained weights, and how to fine-tune them: Pretrained models

## Training data

Training examples are made on the fly. Take a clean, dry studio recording of one instrument as the "answer", then run it through a simulated phone recording to make the "question". RawStems alone has about 350 hours of raw instrument tracks, enough to start.

**Clean recordings (public)**

| Dataset | What it is | Size | Notes |
| --- | --- | --- | --- |
| [RawStems](https://arxiv.org/html/2505.21827v1) | Raw, unprocessed single-instrument tracks from the Mixing Secrets library, in 8 groups and 17 subgroups | 578 songs, 354 h | Main source. The labels are free to use (Apache 2.0), but the audio still belongs to the musicians, so research use only. Leave out vocals and room-mic tracks |
| [MoisesDB](https://arxiv.org/pdf/2307.15913) | Instrument tracks from songs, with detailed instrument labels | about 14.5 h | Some tracks may have effects applied; filter first |
| [Medley-solos-DB](https://zenodo.org/records/3464194) | 3-second clips of solo studio playing | 21,572 clips | The standard test split used by Kandpal and DSME |
| [GuitarSet](https://arxiv.org/html/2507.01172v1) | Solo acoustic guitar | about 3 h | Clean, one instrument |
| [URMP](https://arxiv.org/html/2507.01172v1) | Classical pieces, each part recorded separately | about 1 h | Adds strings and wind instruments |
| [Spheres](https://arxiv.org/pdf/2511.21247) | Orchestra recordings with a close mic on each instrument, solo passages, and room measurements | 2 pieces + scales and solos | Strings and winds are rare elsewhere |

**Keep the clean recordings truly clean.** If the "answers" contain hiss or other instruments leaking in, the model learns to keep them ([RE-USE](https://arxiv.org/html/2603.02641v1)). Run every track through an automatic quality scorer and keep only the clean ones. Cut silence and leakage. Leave out distorted electric guitar, because its distortion is an effect, not the instrument.

**The damage simulator, in the order sound travels in real life** (based on the [CCF-AATC 2026 phone-music system](https://arxiv.org/pdf/2610.15464) and the [URGENT](https://urgent-challenge.github.io/urgent2026/track1) challenge):

1. **The playing.** Random loudness; 10-second clips where the instrument is actually playing.
2. **The room.** Add room echo using recorded room "fingerprints" (impulse responses): real ones such as the [MIT survey](https://arxiv.org/pdf/2310.13388) of 271 rooms, plus about 60,000 computer-made ones from DNS5, from close up to far away.
3. **Background noise.** Add noise from the DNS5, WHAM!, DEMAND and FSD50K collections, from quiet to loud. Remove any music from these collections, or the model learns to delete instruments.
4. **The microphone.** Apply the sound of real devices ([MicIRP](https://arxiv.org/pdf/2305.07499), 66 devices), plus random bass and treble changes and frequency cut-offs.
5. **The phone's processing.** Automatic volume control, squashing of loud parts, clipping, glitches from the phone's own noise reduction, sample-rate changes, and AAC/Opus compression at several quality levels.

**The right "answer" for echo removal.** Use the dry recording, shifted in time to line up with when the sound first arrives. NVIDIA found this avoids a timing mismatch and gives better quality ([RE-USE](https://arxiv.org/html/2603.02641v1)).

**Real recordings, used only for testing**

- [CCF-AATC 2026 Track 1](https://arxiv.org/pdf/2610.15464): about 10 hours of music played through speakers and re-recorded on real phones, with clean originals. It's 16 kHz and the timing is sometimes off, so line it up first and treat it as a lower-quality real check.
- [Solos](https://arxiv.org/abs/2006.07931v2): YouTube videos of 13 instruments played solo, scored by automatic quality judges.
- The [MSR Challenge hidden test set](https://arxiv.org/html/2601.04343v1): real damaged recordings, such as live concerts and FM radio.

## How to train it

Train in four steps. Each one must pass a measurable check before the next, so if something breaks, you know which step broke it.

1. **Repeat a known result first.** Train step 1 on Medley-solos-DB at 16 kHz with only noise and echo, and compare with the published Kandpal and DSME scores. This proves your setup and scoring work before you scale up.
2. **Step 1 at 48 kHz.** Use the full simulator, starting with light damage and moving to heavy damage. Train it to match the clean recording. To fit the 24 GB RTX 4090s, use half-precision numbers (bf16), recompute some values instead of storing them (gradient checkpointing), and spread batches across several GPUs. The challenge winner found that 3- vs. 10-second training clips made [little difference](https://arxiv.org/html/2602.09042v1), so start short.
3. **Freeze step 1, train the GAN polisher.** It outputs a correction. Its critics listen at several levels of detail and in pitch steps, with a stabilizing tweak (spectral normalization). Add the pitch penalty, and keep step 1's "match the answer" scores as an anchor.
4. **Diffusion-style polisher (version 2).** Same inputs, a few passes, starting from step 1's result.

**Computing time.** Before booking the cluster, run a one-hour test on one 4090 to measure speed. Then plan in GPU-days.

**Experiments worth reporting** (change one thing at a time)

- Mask vs. predicting the sound directly
- With vs. without the instrument label
- GAN vs. diffusion-style polisher, and the number of passes
- Simulator with vs. without the mic and phone-processing stages, tested on real recordings (this shows the simulation carries over to real phones)
- Echo-removal answer: shifted dry recording vs. keeping the first reflections

## How to test it

Test at three levels, from simulated to fully real, plus a check that the model didn't change any notes. Don't rely on SI-SDR, a common "how close is the sound wave" score: restoration systems tested on real recordings get [very poor scores on it](https://arxiv.org/pdf/2610.15464) even when they sound good, because tiny timing shifts punish it.

| Test set | Clean original available? | Scores |
| --- | --- | --- |
| Simulated: unseen tracks, rooms, noises and mics | Yes | Spectrogram match (Multi-Mel-SNR), hearing-based similarity (Zimtohrli, ViSQOL), spectrum distance, and FAD (how "real" the output sounds overall). The same set the [MSR Challenge](https://arxiv.org/html/2601.04343v1) used |
| CCF-AATC 2026 real phone recordings (16 kHz, lined up) | Yes, lower quality | Spectrum distance, ViSQOL, FAD |
| Solos + MSR hidden set (real) | No | An automatic quality judge ([Audiobox Aesthetics](https://arxiv.org/html/2502.05139v1), "Production Quality" score), per-clip FAD against clean music ([fadtk](https://github.com/microsoft/fadtk)), and listening tests |

**Did it change the notes?** Compare the pitches and note start times of input and output on every test clip. A big difference means the model invented something, even if the quality scores look good.

**Listening tests.** On simulated clips, use MUSHRA-style blind ratings: listeners score several versions, including the hidden real one and a deliberately bad one. On real clips, ask which of two versions people prefer. In the MSR Challenge, automatic scores and human ratings [ranked the teams almost the same way](https://arxiv.org/html/2601.04343v1) (correlation 0.9), so the automatic scores are a good guide between listening rounds.

**What to compare against.** Kandpal's model, DSME, SonicMaster (automatic mode; it also masters), Apollo, community cleaning models, and a commercial audio repair tool as a reference point.

## The app

The app is a thin shell around the model: everything before and after the cleaning step uses standard tools.

&#91;embedded content: app pipeline · 6 steps\]

The instrument label is only an optional hint for the model. Long recordings are cleaned in overlapping pieces and stitched back together before the sound goes back into the video.

## Risks, open questions, plan

The biggest risk: every training example is simulated, and the only real test set with clean originals is 16 kHz.

**Risks**

- **Simulation vs. reality.** Reduce the gap with the realistic step-by-step simulator, real device sounds and phone processing. Prove it with the simulator experiment on real recordings. A small set of your own 48 kHz phone + good-mic recordings would settle any remaining doubt.
- **Cleaning too much.** The model might remove sounds that belong to the performance, like breath, finger noise on strings, or the scrape of a bow. The dry studio tracks keep these sounds, so the training answers protect them; check by ear.
- **Some instruments have little data.** Strings and wind instruments are rare in public data. Percussion was the [hardest instrument](https://arxiv.org/html/2601.04343v1) in the MSR Challenge (only 0.29 dB improvement).
- **Other music in the user's recording.** Out of scope; the app should detect it and warn the user instead of quietly failing.

**Open questions**

- Can you publish a model trained on RawStems audio when the musicians still own that audio? Check the Mixing Secrets terms first.
- Should distorted electric guitar be in version 2 (the distortion is part of that instrument's sound)?
- How will you handle recordings longer than the training clips? Start with overlapping pieces; A2SB shows a [seam-free method](https://github.com/nvidia/diffusion-audio-restoration) for hour-long audio.

**Plan (each step has a pass/fail check)**

1. **Setup + repeat a known result.** Pass: 16 kHz Medley-solos-DB scores close to the published DSME scores.
2. **Simulator + clean data.** Pass: 50 random simulated examples sound like real phone recordings.
3. **Step 1 at 48 kHz.** Pass: beats every comparison model on the simulated tests without changing any notes.
4. **GAN polisher.** Pass: higher automatic quality scores on real recordings, with no loss of faithfulness.
5. **App, demo, open release.** Pass: model, simulator and test set public, with an online demo.
6. **Diffusion-style polisher + paper.** Pass: the GAN vs. diffusion comparison is written up.

## Sources

- [Summary of the Inaugural Music Source Restoration Challenge](https://arxiv.org/html/2601.04343v1)
- [Music Source Restoration / RawStems](https://arxiv.org/html/2505.21827v1)
- [SJTU X-LANCE system, MSR Challenge 2025](https://arxiv.org/html/2602.09042v1)
- [NPU-ASLP system, CCF-AATC 2026 music restoration](https://arxiv.org/pdf/2610.15464)
- [DSME: Neural Music Enhancement with Dual Time-Frequency Representations](https://arxiv.org/pdf/2609.03357)
- [Rethinking Training Targets, Architectures and Data Quality for Universal Speech Enhancement (RE-USE)](https://arxiv.org/html/2603.02641v1)
- [Music Enhancement via Image Translation and Vocoding](https://arxiv.org/abs/2204.13289)
- [Apollo: Band-sequence Modeling for High-Quality Audio Restoration](https://arxiv.org/abs/2409.08514v2)
- [A2SB: Audio-to-Audio Schrödinger Bridges](https://research.nvidia.com/labs/adlr/A2SB) and [code](https://github.com/nvidia/diffusion-audio-restoration)
- [SonicMaster](https://arxiv.org/html/2508.03448v1)
- [FINALLY](https://arxiv.org/html/2410.05920v3)
- [GAP-URGENet](https://arxiv.org/abs/2604.01832)
- [URGENT 2026 Track 1](https://urgent-challenge.github.io/urgent2026/track1)
- [BS-RoFormer](https://arxiv.org/abs/2309.02612v2) and [Mel-RoFormer](https://arxiv.org/pdf/2310.01809)
- [MoisesDB](https://arxiv.org/pdf/2307.15913), [Medley-solos-DB](https://zenodo.org/records/3464194), [GuitarDuets (dataset sizes)](https://arxiv.org/html/2507.01172v1), [Spheres](https://arxiv.org/pdf/2511.21247), [Solos](https://arxiv.org/abs/2006.07931v2)
- [Device IR augmentation (MicIRP)](https://arxiv.org/pdf/2305.07499), [MIT IR survey usage](https://arxiv.org/pdf/2310.13388)
- [Meta Audiobox Aesthetics](https://arxiv.org/html/2502.05139v1), [fadtk](https://github.com/microsoft/fadtk)
