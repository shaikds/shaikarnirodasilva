# Licenses

Generated from `studio_sound/data/registry.py` by `python scripts/make_licenses.py`; edit the registry, not this file. Confidence "high" = well-known license, consistent across sources; "verify" = sources conflict or were not reachable from the cloud session. Nothing here was read off the dataset pages themselves (those hosts are blocked in the cloud session): confirm every row on the cluster before release.

The project release is research / non-commercial (CLAUDE.md). Every non-commercial (NC) and share-alike (SA) term below applies to anything derived from that item.

## Decision needed

**Open decision for the project owner: may model weights trained on RawStems be published?** RawStems audio comes from the Mixing Secrets multitrack library; the artists keep the rights and the material is offered free for academic use. Neither the RawStems card (not reachable from the cloud session) nor the paper, as far as checked, says whether *trained weights* may be redistributed. Claude Code has not decided this. Options: (a) ask the RawStems authors / Mixing Secrets owner; (b) release weights under a non-commercial research license with a data statement; (c) release code + simulator only, with weights trained on clearer-licensed data (PRD fallback).

## Clean targets

| Name | License | Link | Phase 1 | Confidence | Notes |
| --- | --- | --- | --- | --- | --- |
| Medley-solos-DB (`medley_solos`) | CC BY 4.0 | [link](https://zenodo.org/records/3464194) | yes | high | 16 kHz reproduction run (task 5). 21,572 clips of 2.97 s at 22.05 kHz, official train/val/test split in the metadata CSV. Drop 'distorted electric guitar'. |
| RawStems (`rawstems`) | Annotations: open (see card). Audio: Mixing Secrets multitracks, rights stay with the artists; free for academic/research use only | [link](https://huggingface.co/datasets/yongyizang/RawStems) | yes | high | Main clean targets, 578 songs / 354 h. Six zips of ~31 GB (187.5 GB, checked 2026-12-04): over the 50 GB limit, ask before the download. Fetched and extracted one zip at a time, each deleted after extraction (peak disk ~220 GB). The repo's msr_test_set.zip (26 GB, real-world TEST set) is not fetched here. Layout: <Artist\|Song>/<Group>/<Sub>/NN_Name.flac, one file per mic (drums too). Drop vocals, room mics, FX and distorted tracks. PUBLISHING WEIGHTS TRAINED ON IT IS AN OPEN DECISION FOR THE PROJECT OWNER. |
| MoisesDB (`moisesdb`) | Moises research license (non-commercial) | [link](https://github.com/moises-ai/moises-db) | later | verify | Extra clean targets; stems may contain effects: filter. |
| GuitarSet (`guitarset`) | CC BY 4.0 | [link](https://zenodo.org/records/3371780) | later | verify | Solo acoustic guitar, ~3 h. |
| URMP (`urmp`) | Research use (no explicit license found) | [link](https://labsites.rochester.edu/air/projects/URMP.html) | later | verify | Separately recorded strings and winds, ~1 h. |
| Spheres (`spheres`) | CC BY-SA 4.0 | [link](https://zenodo.org/records/17347681) | later | high | Orchestra close mics and solos (Multichannel 25.25 GB) + room measurements (RIRs 0.02 GB). Open on Zenodo (checked 2026-12-11), not manual. Skipped: ClapsAndSweeps 18.56 GB, StereoMix 2.8 GB (ensemble mixes, not stems). |

## Noise

| Name | License | Link | Phase 1 | Confidence | Notes |
| --- | --- | --- | --- | --- | --- |
| DEMAND (`demand`) | CC BY-SA 3.0 | [link](https://zenodo.org/records/1227121) | yes | high | Used by the DSME reproduction protocol (task 5). 16 environments; no music classes. |
| WHAM! noise (`wham_noise`) | CC BY-NC 4.0 | [link](http://wham.whisper.ai/) | yes | verify | Urban ambience (cafes, bars, parks), speech removed. 16 kHz zip; a 48 kHz version exists. Download URL is from memory, not confirmed: check it on the WHAM! site before downloading. |
| FSD50K (`fsd50k`) | CC BY 4.0 (dataset); per clip CC0 / CC BY / CC BY-NC / Sampling+ (recorded per row in the manifest) | [link](https://zenodo.org/records/4060432) | yes | high | Exclude every Music / instrument / singing label (see studio_sound/data/labels.py). Audio comes as split zips; the downloader joins them. |
| DNS Challenge 5 noise (fullband) (`dns5_noise`) | CC BY 4.0 (data), MIT (code) | [link](https://github.com/microsoft/DNS-Challenge) | yes | verify | 9 archives, ~39 GB compressed (per Microsoft's download-dns-challenge-5-noise-ir.sh), more unpacked. Includes AudioSet-derived clips: run the music-label filter on file names. |

## Room impulse responses

| Name | License | Link | Phase 1 | Confidence | Notes |
| --- | --- | --- | --- | --- | --- |
| MIT IR Survey (Traer & McDermott 2016) (`mit_ir`) | CC BY 4.0 (per mirrors; confirm on the MIT page) | [link](https://mcdermottlab.mit.edu/Reverb/IR_Survey.html) | yes | verify | 271 real IRs from everyday spaces. Cite the PNAS paper. |
| DNS Challenge 5 impulse responses (`dns5_rir`) | CC BY 4.0 (SLR26 simulated, SLR28 real) | [link](https://github.com/microsoft/DNS-Challenge) | yes | verify | Simulated + real RIRs; also the DSME protocol's RIR source. |
| Simulated shoebox RIRs (pyroomacoustics) (`pra_rir`) | Generated by this project; pyroomacoustics is MIT | [link](https://github.com/LCAV/pyroomacoustics) | yes | high | Image-source shoebox rooms, RT60 0.2-1.2 s, distance 0.3-5 m. |

## Microphone / device IRs

| Name | License | Link | Phase 1 | Confidence | Notes |
| --- | --- | --- | --- | --- | --- |
| MicIRP (Microphone Impulse Response Project) (`micirp`) | CC BY-SA 4.0 | [link](https://micirp.blogspot.com/p/about-micirp.html) | yes | high | 66 devices, measured in a booth. Credit MicIRP and Xaudia.com. |

## Real-world test sets (never used for training)

| Name | License | Link | Phase 1 | Confidence | Notes |
| --- | --- | --- | --- | --- | --- |
| CCF-AATC 2026 Track 1 (`ccf_aatc_2026`) | Unknown: check the challenge terms | [link](https://arxiv.org/abs/2610.15464) | later | verify | 16 kHz, timing offsets: align before scoring. Testing only. |
| Solos (`solos`) | Unknown: YouTube videos, rights stay with uploaders | [link](https://arxiv.org/abs/2006.07931) | later | verify | 13 instruments, real recordings. Testing only. |
| MSR Challenge blind test set (`msr_blind`) | Unknown: check the challenge terms | [link](https://arxiv.org/abs/2601.04343) | later | verify | Real damaged recordings (live, FM radio). Testing only. |

## Pretrained checkpoints

| Name | License | Link | Phase 1 | Confidence | Notes |
| --- | --- | --- | --- | --- | --- |
| BS-RoFormer-SW checkpoint (`bs_roformer_sw`) | CC BY-NC-SA 4.0 per the brief; the original HF card listed 'unknown' | [link](https://huggingface.co/enerjazzer/BS-ROFO-SW-Fixed) | yes | verify | 6-stem separator, ~699 MB. Original host (jarredou) was deleted; keep a local copy. |
| A2SB (Audio-to-Audio Schrödinger Bridges) (`a2sb`) | Weights: NVIDIA OneWay Noncommercial License; code: NVIDIA Source Code License-NC | [link](https://github.com/NVIDIA/diffusion-audio-restoration) | later | high | Polisher v2 (later phase). |
| MERT-v1-95M (`mert`) | CC BY-NC 4.0 | [link](https://huggingface.co/m-a-p/MERT-v1-95M) | later | verify | Optional feature-loss ablation; runs at 24 kHz. |

## Evaluation tools

| Name | License | Link | Phase 1 | Confidence | Notes |
| --- | --- | --- | --- | --- | --- |
| Audiobox Aesthetics (`audiobox_aesthetics`) | CC BY 4.0 (check repo) | [link](https://github.com/facebookresearch/audiobox-aesthetics) | later | verify | No-reference quality score for the real-world tier. |
| fadtk (`fadtk`) | MIT | [link](https://github.com/microsoft/fadtk) | later | high | FAD computation. |
