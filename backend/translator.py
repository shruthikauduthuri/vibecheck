from __future__ import annotations

import re
import uuid
from typing import Dict, List, Tuple

MAX_CHARS = 1000

EXAMPLES = [
    "I was absolutely delighted by the presentation.",
    "This group project is already giving main character energy.",
    "Avery: That strategy seems risky.\nJordan: I think the team can handle it.",
    "No cap, that meeting was low-key a W.",
    "The campaign needs to sound playful without feeling forced.",
]

GLOSSARY = {
    "genz": {
        "ate": {
            "definition": "Did exceptionally well or delivered with confidence.",
            "origin": "Popularized through social video and stan communities.",
        },
        "bet": {
            "definition": "Agreement, approval, or a quick yes.",
            "origin": "AAVE; later spread widely through youth internet culture.",
        },
        "low-key": {
            "definition": "Somewhat, quietly, or without making a big deal of it.",
            "origin": "Long-running internet slang with strong Gen Z usage.",
        },
        "no cap": {
            "definition": "Honestly; not exaggerating.",
            "origin": "AAVE phrase amplified by hip-hop and social platforms.",
        },
        "rizz": {
            "definition": "Charm or charisma, especially in social situations.",
            "origin": "Shortened from charisma and popularized online.",
        },
        "slay": {
            "definition": "To do something impressively or stylishly.",
            "origin": "Ballroom and queer culture, then broader internet usage.",
        },
        "sus": {
            "definition": "Suspicious or questionable.",
            "origin": "Older abbreviation boosted by Among Us discourse.",
        },
        "W": {
            "definition": "A win or positive outcome.",
            "origin": "Sports shorthand adopted widely online.",
        },
    },
    "genalpha": {
        "aura": {
            "definition": "A playful score for someone's confidence or presence.",
            "origin": "Short-form video joke format around social status points.",
        },
        "fanum tax": {
            "definition": "Taking a bite or share of someone else's food.",
            "origin": "Creator-driven slang from streaming culture.",
        },
        "goated": {
            "definition": "Excellent; among the best.",
            "origin": "From GOAT, meaning greatest of all time.",
        },
        "rizzed up": {
            "definition": "Made more charming, persuasive, or attention-grabbing.",
            "origin": "Derived from rizz and remixed by younger users.",
        },
        "sigma": {
            "definition": "Self-assured, independent, or winning in an exaggerated meme sense.",
            "origin": "Meme vocabulary that Gen Alpha often uses ironically.",
        },
        "skibidi-coded": {
            "definition": "Chaotic, silly, or absurd in a very-online way.",
            "origin": "From Skibidi Toilet and related meme ecosystems.",
        },
    },
}

REPLACEMENTS = {
    "to_genz": [
        (r"\babsolutely\b", "low-key"),
        (r"\bdelighted\b", "obsessed"),
        (r"\bexcellent\b|\bgreat\b|\bimpressive\b", "a W"),
        (r"\bagree\b", "am so here for it"),
        (r"\bconfident\b", "has rizz"),
        (r"\brisky\b|\bquestionable\b", "sus"),
        (r"\bsuccessful\b", "ate"),
        (r"\bokay\b|\byes\b", "bet"),
        (r"\btruthfully\b|\bhonestly\b", "no cap"),
        (r"\bstylish\b|\bwell done\b", "slay"),
    ],
    "to_genalpha": [
        (r"\babsolutely\b|\breally\b", "mega"),
        (r"\bdelighted\b|\bexcited\b", "rizzed up"),
        (r"\bexcellent\b|\bgreat\b|\bimpressive\b", "sigma"),
        (r"\bplayful\b|\bfunny\b", "skibidi-coded"),
        (r"\bconfident\b|\bcharismatic\b", "aura farming"),
        (r"\bsuccessful\b|\bbest\b", "goated"),
        (r"\btake a share\b|\bborrow\b", "fanum tax"),
        (r"\battention-grabbing\b|\bpersuasive\b", "rizzed up"),
    ],
    "to_standard": [
        (r"\bno cap\b", "honestly"),
        (r"\blow-key\b", "somewhat"),
        (r"\bhigh-key\b", "very clearly"),
        (r"\bbet\b", "okay"),
        (r"\bate\b", "performed exceptionally well"),
        (r"\bslay\b", "do very well"),
        (r"\bsus\b", "suspicious"),
        (r"\bW\b", "win"),
        (r"\brizz(?:ed up)?\b", "charm"),
        (r"\bsigma\b", "self-assured"),
        (r"\bskibidi-coded\b", "chaotic or silly"),
        (r"\bgoated\b", "excellent"),
        (r"\bfanum tax\b", "taking a portion of someone else's food"),
        (r"\baura farming\b", "trying to project confidence"),
    ],
}


def glossary_for(term: str, direction: str) -> Dict[str, str]:
    normalized = term.strip().lower()
    source = "genalpha" if direction == "to_genalpha" else "genz"
    if direction == "to_standard":
        source = "genalpha" if normalized in GLOSSARY["genalpha"] else "genz"

    entry = GLOSSARY.get(source, {}).get(normalized)
    if not entry:
        entry = {"definition": "Context-sensitive internet slang.", "origin": "Current social web usage."}
    return {"term": term, **entry}


def apply_replacements(text: str, direction: str) -> Tuple[str, List[Dict[str, str]]]:
    translated = text
    used_terms: List[Dict[str, str]] = []
    seen = set()

    for pattern, replacement in REPLACEMENTS[direction]:
        regex = re.compile(pattern, flags=re.IGNORECASE)
        if regex.search(translated):
            translated = regex.sub(replacement, translated)
            key = replacement.lower()
            if key not in seen:
                seen.add(key)
                used_terms.append(glossary_for(replacement, direction))

    if direction == "to_genz" and not used_terms:
        translated = f"Low-key, {translated.rstrip('.!')} - no cap."
        used_terms.extend([glossary_for("low-key", direction), glossary_for("no cap", direction)])

    if direction == "to_genalpha" and not used_terms:
        translated = f"{translated.rstrip('.!')} but make it skibidi-coded."
        used_terms.append(glossary_for("skibidi-coded", direction))

    if direction == "to_standard" and not used_terms:
        translated = f"In standard English: {translated}"

    return translated, used_terms


def translate_preserving_conversation(text: str, direction: str) -> Tuple[str, List[Dict[str, str]]]:
    lines = text.splitlines() or [text]
    translated_lines = []
    glossary: List[Dict[str, str]] = []
    seen_terms = set()

    for line in lines:
        if not line.strip():
            translated_lines.append(line)
            continue

        speaker_match = re.match(r"^(\s*[^:\n]{1,32}:)(\s*)(.*)$", line)
        prefix = ""
        content = line
        if speaker_match:
            prefix = f"{speaker_match.group(1)}{speaker_match.group(2)}"
            content = speaker_match.group(3)

        translated, terms = apply_replacements(content, direction)
        translated_lines.append(f"{prefix}{translated}")

        for term in terms:
            key = term["term"].lower()
            if key not in seen_terms:
                seen_terms.add(key)
                glossary.append(term)

    return "\n".join(translated_lines), glossary


def build_translation_response(text: str, direction: str, include_glossary: bool = True) -> Dict[str, object]:
    translated_text, glossary = translate_preserving_conversation(text, direction)
    return {
        "translation_id": str(uuid.uuid4()),
        "translated_text": translated_text,
        "glossary": glossary if include_glossary else [],
        "source": "local-demo-translator",
    }
