# Pretrained models: what to reuse, and how

Dec 2, 2026

## The best combination

Reuse a pretrained model's weights (what it has already learned) only where its old job is close to yours: the core of step 1. Use other pretrained models as frozen "judges" during training, and build the rest yourself. Don't build on a pretrained compressed audio format or a giant generative model, because both can change the sound.

| Part | Start from | Why |
| --- | --- | --- |
| Core of step 1 | The inner layers of [BS-RoFormer-SW](https://arxiv.org/html/2602.09042v1), a model that splits songs into 6 instruments. Compare with a community noise-removal model | The top two teams in the MSR Challenge built on [community separation models](https://msrchallenge.com/). They already understand how instruments sound across time and frequency |
| First and last layers of step 1 | New: an input layer for your audio format, and an output layer that starts by copying the input unchanged | The original output layer [makes masks](https://arxiv.org/abs/2309.02612v2), and masks can't add back lost high frequencies |
| Training scores | Match-the-answer scores, plus a frozen [MERT](https://arxiv.org/html/2306.00107v5) "judge" (a model pretrained to understand music) | [FINALLY](https://arxiv.org/html/2410.05920v3) used a frozen speech model this way. MERT is the music version, and using it like this is new |
| Step 2, version 1: GAN polisher | Train from scratch, small | No pretrained model does "fix step 1's over-smoothing on instruments" |
| Step 2, version 2: diffusion-style polisher | Fine-tune [A2SB](https://github.com/nvidia/diffusion-audio-restoration) | Already trained to restore lost highs in 44.1 kHz music, and comes with fine-tuning instructions. Its license is non-commercial, which is fine for research |
| Instrument label | Ready-made detector, frozen | Already decided |

**One change to the plan.** Run the model at 44.1 kHz, the format all the useful pretrained models use, and convert to 48 kHz only when putting the sound back into the video. The [MSR winner did the same](https://arxiv.org/html/2602.09042v1). 44.1 kHz already covers everything up to 22 kHz, above what humans can hear.

## Six ways to use a pretrained model

Every "use a pretrained model" idea comes down to six options. They differ in what you borrow: its weights, its judgment, a whole restorer, its compressed audio format, a huge foundation model, or its sense of what clean music sounds like.

| Option | What it means | Evidence | Cost on your 4090s | Verdict |
| --- | --- | --- | --- | --- |
| 1. Start from its weights | Copy a related model, replace the first and last layers, and keep training on your task | Top MSR teams built on separation models; one froze the frequency-band layer and [kept training the rest](https://arxiv.org/html/2610.08284v1) | Low | **Yes**, step 1 |
| 2. Use it as a frozen judge | Compare output and answer the way the pretrained model "hears" them, as an extra training score | [FINALLY](https://arxiv.org/html/2410.05920v3) did this with a speech model. [MERT](https://arxiv.org/pdf/2604.20270) works at 24 kHz, so it only hears up to 12 kHz; keep regular spectrogram scores for the highs | Low | **Yes**, training scores |
| 3. Fine-tune a whole restorer | Start from a model that already restores audio | One paper started [Apollo from its official weights](https://arxiv.org/html/2610.08284v1), freezing the first three blocks. [A2SB](https://github.com/nvidia/diffusion-audio-restoration) comes with fine-tuning instructions | Medium | **Yes** for step 2, version 2 (A2SB); SonicMaster only as a comparison |
| 4. Work in its compressed format | Clean the sound inside a codec's compressed version, then decode it back | NVIDIA dropped a spectrogram-plus-sound-generator approach because it [limits quality](https://arxiv.org/html/2409.16117v2). Compressed formats carry the same risk ([Stable Audio Open](https://arxiv.org/html/2407.14358v2)'s compressor alone has 156M parameters) | Medium | **No** for the main model: compression can change the player's tone |
| 5. Build your own foundation model, then fine-tune | Pretrain a big generative model on huge amounts of unlabeled audio, then adapt it to each task | On speech it beat the same model trained from scratch on every task, e.g. restoring lost highs: 8.5 vs. 6.2 dB. But it took [60,000 hours of audio and 32 H100 GPUs for 600,000 steps](https://arxiv.org/html/2409.16117v2) | Very high | **Not now**; doing this for music is a research project of its own |
| 6. Zero-shot with a music prior | No training pairs: steer a diffusion model trained only on clean music until it explains the damaged recording | Works for [restoring the highs of old historical recordings](https://arxiv.org/html/2306.01433v2) and is [still being researched](https://arxiv.org/pdf/2608.01972) | Cheap to train, slow to run | **No** as the main approach; phone recordings have too many problems at once |

## Map: benefit vs. cost

&#91;embedded content: six options · gain vs. cost\]

The positions follow the verdicts in the table above: they are judgment calls, not measurements. Option 5's benefit is proven on speech but unknown for music.

## How to fine-tune step 1

Unlock the model from the outside in: train the new parts first, then let the borrowed parts change slowly. That protects what the pretrained model already knows while the new output layer learns its job.

1. **Load and rewire.** Take BS-RoFormer-SW. Keep its frequency-band input layer and its transformer layers, and remove its mask outputs. Add one new output layer that starts at zero, so the model begins by copying the input unchanged and only learns the correction.
2. **Phase A: new layer only.** Freeze everything borrowed, and train the new output layer on the full simulator until it stops improving.
3. **Phase B: transformer layers.** Unfreeze the transformer layers with a learning rate (the size of each training update) about 10× smaller than the new layer's. One MSR system kept its frequency-band layer frozen at this stage ([Restore, Separate, Restore](https://arxiv.org/html/2610.08284v1)).
4. **Phase C: everything.** Unfreeze the frequency-band layer too, for a final round at a low learning rate.
5. **Specialists only if needed.** If the all-instrument model is weak on one family (say strings), add small add-on modules (LoRA adapters) for that family. One challenge team [used them](https://msrchallenge.com/) but placed last, so treat this as optional, not proven.

**Fitting on 24 GB cards.** The pretrained model is big: one paper's 9-instrument version of it had [248M parameters](https://arxiv.org/html/2610.08284v1). Use half-precision numbers (bf16), recompute values instead of storing them (gradient checkpointing), use short clips, or keep the early layers frozen longer.

**Optional step 0: more data.** [MTG-Jamendo](https://arxiv.org/pdf/2409.09601) has 3,777 hours of Creative Commons music, but as MP3 files (320 kbps) that have already lost their highest frequencies. Use it only if step 1 isn't learning enough, and don't score the model on the frequencies the MP3 removed. Otherwise the model learns to stop where MP3 stops.

## Experiments that prove the choice

I found no published comparison of "pretrained vs. from scratch" for music restoration. The music papers above start from pretrained weights but [don't test what that adds](https://arxiv.org/html/2610.08284v1). Measuring it is a cheap result you can publish.

- **Starting point:** from scratch vs. BS-RoFormer-SW vs. a noise-removal model, with the same training time and data.
- **Data needs:** each of those trained on 25%, 50% and 100% of the tracks. This shows how much pretraining helps when data is scarce.
- **Judge:** with vs. without the frozen MERT judge.
- **Unlocking order:** step-by-step unfreezing vs. unfreezing everything at once.
- **Polisher:** GAN trained from scratch vs. fine-tuned A2SB.

Score every run on the three test levels from the main tab, including the "did it change the notes" check.

## Sources

- [Restore, Separate, Restore (checkpoints, freezing, schedules)](https://arxiv.org/html/2610.08284v1)
- [MSR Challenge system descriptions](https://msrchallenge.com/)
- [SJTU X-LANCE MSR system](https://arxiv.org/html/2602.09042v1)
- [Generative Speech Foundation Model Pretraining (NVIDIA)](https://arxiv.org/html/2409.16117v2)
- [Generative Pre-training for Speech with Flow Matching (SpeechFlow)](https://arxiv.org/html/2310.16338v2)
- [A2SB code, license and fine-tuning](https://github.com/nvidia/diffusion-audio-restoration)
- [FINALLY](https://arxiv.org/html/2410.05920v3)
- [MERT](https://arxiv.org/html/2306.00107v5) and [MERT embeddings at 24 kHz](https://arxiv.org/pdf/2604.20270)
- [BS-RoFormer](https://arxiv.org/abs/2309.02612v2)
- [Stable Audio Open](https://arxiv.org/html/2407.14358v2)
- [BABE zero-shot bandwidth extension](https://arxiv.org/html/2306.01433v2), [Music restoration via latent operator optimization](https://arxiv.org/pdf/2608.01972)
- [Survey of music foundation models (MTG-Jamendo size)](https://arxiv.org/pdf/2409.09601)
