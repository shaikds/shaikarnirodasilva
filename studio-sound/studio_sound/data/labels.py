"""Music / instrument / singing detection for noise-set labels and file names.

Noise clips that contain music teach the model to delete instruments, so any clip
with a musical label is dropped. The rule is deliberately greedy: losing a few
harmless clips costs nothing, keeping one guitar clip costs fidelity.

Run ``python -m studio_sound.data.manifest fsd50k --report-labels`` on the cluster
to print every label with its keep/drop decision for a human check.
"""

from __future__ import annotations

import re

# FSD50K / AudioSet labels under "Music" (instruments, genres, singing) plus
# vocal-music classes. Matched case-insensitively against whole labels.
MUSIC_LABELS = frozenset(s.lower() for s in {
    "Music", "Musical_instrument", "Plucked_string_instrument", "Guitar", "Electric_guitar",
    "Bass_guitar", "Acoustic_guitar", "Strum", "Piano", "Keyboard_(musical)", "Organ",
    "Harmonica", "Accordion", "Harp", "Bowed_string_instrument", "Violin_and_fiddle",
    "Brass_instrument", "Trumpet", "Wind_instrument_and_woodwind_instrument",
    "Drum_kit", "Drum", "Snare_drum", "Bass_drum", "Cymbal", "Hi-hat", "Crash_cymbal",
    "Tabla", "Percussion", "Mallet_percussion", "Marimba_and_xylophone", "Glockenspiel",
    "Gong", "Tambourine", "Rattle_(instrument)", "Shaker", "Bell", "Church_bell",
    "Bicycle_bell", "Chime", "Wind_chime", "Scratching_(performance_technique)",
    "Singing", "Male_singing", "Female_singing", "Choir", "Chant", "Yodeling",
    "Humming", "Whistling", "Rapping", "Song", "Musical_note",
})

# Token patterns for free-form names (DNS/AudioSet file names, folder names).
# "horn" alone is NOT here: car horns are noise we want.
_MUSIC_TOKENS = re.compile(
    r"(^|[^a-z])("
    r"music|musical|instrument|guitar|piano|keyboard|organ|harmonica|accordion|harp|"
    r"violin|fiddle|cello|viola|contrabass|double_bass|bowed|brass|trumpet|trombone|tuba|"
    r"french_horn|saxophone|sax|clarinet|flute|oboe|bassoon|woodwind|"
    r"drum|snare|cymbal|hi-hat|hihat|tabla|percussion|marimba|xylophone|glockenspiel|"
    r"vibraphone|gong|tambourine|singing|singer|choir|chant|yodel|humming|rapping|song|"
    r"orchestra|band|concert|melody|chord|ukulele|banjo|mandolin|sitar|synth"
    r")(s)?($|[^a-z])"
)


def is_music_label(label: str) -> bool:
    return label.strip().lower() in MUSIC_LABELS


def has_music(labels) -> bool:
    """True if any label (iterable or comma-separated string) is a musical class.

    Exact label match only: curated label sets have names like
    ``Computer_keyboard`` or ``Bird_..._song`` that the token heuristic would
    wrongly drop.
    """
    if isinstance(labels, str):
        labels = labels.split(",")
    return any(is_music_label(l) for l in labels if l.strip())


def looks_musical(name: str) -> bool:
    """Heuristic for free-form names: file names, folder names, label strings."""
    s = name.lower().replace(" ", "_")
    return bool(_MUSIC_TOKENS.search(s))
