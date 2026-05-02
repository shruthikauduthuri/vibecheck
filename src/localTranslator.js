export const EXAMPLE_PROMPTS = [
  "I was absolutely delighted by the presentation.",
  "This group project is already giving main character energy.",
  "Avery: That strategy seems risky.\nJordan: I think the team can handle it.",
  "No cap, that meeting was low-key a W.",
  "The campaign needs to sound playful without feeling forced.",
];

const glossary = {
  "a W": {
    definition: "A win or positive outcome.",
    origin: "Sports shorthand adopted widely online.",
  },
  "aura farming": {
    definition: "Trying to project confidence or presence.",
    origin: "Short-form video joke format around social status points.",
  },
  bet: {
    definition: "Agreement, approval, or a quick yes.",
    origin: "AAVE; later spread widely through youth internet culture.",
  },
  goated: {
    definition: "Excellent; among the best.",
    origin: "From GOAT, meaning greatest of all time.",
  },
  "low-key": {
    definition: "Somewhat, quietly, or without making a big deal of it.",
    origin: "Long-running internet slang with strong Gen Z usage.",
  },
  "no cap": {
    definition: "Honestly; not exaggerating.",
    origin: "AAVE phrase amplified by hip-hop and social platforms.",
  },
  "rizzed up": {
    definition: "Made more charming, persuasive, or attention-grabbing.",
    origin: "Derived from rizz and remixed by younger users.",
  },
  sigma: {
    definition: "Self-assured, independent, or winning in an exaggerated meme sense.",
    origin: "Meme vocabulary that Gen Alpha often uses ironically.",
  },
  "skibidi-coded": {
    definition: "Chaotic, silly, or absurd in a very-online way.",
    origin: "From Skibidi Toilet and related meme ecosystems.",
  },
  sus: {
    definition: "Suspicious or questionable.",
    origin: "Older abbreviation boosted by Among Us discourse.",
  },
};

const replacements = {
  to_genz: [
    [/\babsolutely\b/gi, "low-key"],
    [/\bdelighted\b/gi, "obsessed"],
    [/\bexcellent\b|\bgreat\b|\bimpressive\b/gi, "a W"],
    [/\bagree\b/gi, "am so here for it"],
    [/\bconfident\b/gi, "has rizz"],
    [/\brisky\b|\bquestionable\b/gi, "sus"],
    [/\bsuccessful\b/gi, "ate"],
    [/\bokay\b|\byes\b/gi, "bet"],
    [/\btruthfully\b|\bhonestly\b/gi, "no cap"],
  ],
  to_genalpha: [
    [/\babsolutely\b|\breally\b/gi, "mega"],
    [/\bdelighted\b|\bexcited\b/gi, "rizzed up"],
    [/\bexcellent\b|\bgreat\b|\bimpressive\b/gi, "sigma"],
    [/\bplayful\b|\bfunny\b/gi, "skibidi-coded"],
    [/\bconfident\b|\bcharismatic\b/gi, "aura farming"],
    [/\bsuccessful\b|\bbest\b/gi, "goated"],
    [/\battention-grabbing\b|\bpersuasive\b/gi, "rizzed up"],
  ],
  to_standard: [
    [/\bno cap\b/gi, "honestly"],
    [/\blow-key\b/gi, "somewhat"],
    [/\bhigh-key\b/gi, "very clearly"],
    [/\bbet\b/gi, "okay"],
    [/\bate\b/gi, "performed exceptionally well"],
    [/\bsus\b/gi, "suspicious"],
    [/\bW\b/g, "win"],
    [/\brizz(?:ed up)?\b/gi, "charm"],
    [/\bsigma\b/gi, "self-assured"],
    [/\bskibidi-coded\b/gi, "chaotic or silly"],
    [/\bgoated\b/gi, "excellent"],
    [/\baura farming\b/gi, "trying to project confidence"],
  ],
};

function glossaryFor(term) {
  return {
    term,
    ...(glossary[term] || {
      definition: "Context-sensitive internet slang.",
      origin: "Current social web usage.",
    }),
  };
}

function transformLine(line, direction) {
  let translated = line;
  const terms = [];
  const seen = new Set();

  replacements[direction].forEach(([pattern, replacement]) => {
    if (pattern.test(translated)) {
      translated = translated.replace(pattern, replacement);
      if (!seen.has(replacement)) {
        seen.add(replacement);
        terms.push(glossaryFor(replacement));
      }
    }
    pattern.lastIndex = 0;
  });

  if (direction === "to_genz" && terms.length === 0) {
    translated = `Low-key, ${translated.replace(/[.!]$/, "")} - no cap.`;
    terms.push(glossaryFor("low-key"), glossaryFor("no cap"));
  }

  if (direction === "to_genalpha" && terms.length === 0) {
    translated = `${translated.replace(/[.!]$/, "")} but make it skibidi-coded.`;
    terms.push(glossaryFor("skibidi-coded"));
  }

  if (direction === "to_standard" && terms.length === 0) {
    translated = `In standard English: ${translated}`;
  }

  return { translated, terms };
}

export function translateLocally(text, direction = "to_genz") {
  const lines = text.split(/\n/);
  const glossaryItems = [];
  const seen = new Set();

  const translatedText = lines
    .map((line) => {
      if (!line.trim()) return line;
      const speaker = line.match(/^(\s*[^:\n]{1,32}:)(\s*)(.*)$/);
      const prefix = speaker ? `${speaker[1]}${speaker[2]}` : "";
      const content = speaker ? speaker[3] : line;
      const { translated, terms } = transformLine(content, direction);

      terms.forEach((term) => {
        const key = term.term.toLowerCase();
        if (!seen.has(key)) {
          seen.add(key);
          glossaryItems.push(term);
        }
      });

      return `${prefix}${translated}`;
    })
    .join("\n");

  return {
    translation_id: `local-${Date.now()}`,
    translated_text: translatedText,
    glossary: glossaryItems,
    source: "browser-demo-translator",
  };
}
