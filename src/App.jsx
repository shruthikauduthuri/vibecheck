import { useEffect, useMemo, useState } from "react";
import confetti from "canvas-confetti";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowDown,
  ArrowRightLeft,
  Check,
  ChevronDown,
  Copy,
  Github,
  MessageCircle,
  RefreshCcw,
  Send,
  Share2,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Wand2,
  Zap,
} from "lucide-react";
import { getExamples, submitFeedback, translateText } from "./api.js";
import vibeGrid from "./assets/vibe-grid.png";

const MAX_CHARS = 1000;

const MODES = {
  to_genz: {
    label: "Gen Z",
    eyebrow: "English -> Gen Z",
    helper: "Polished copy becomes fluent internet-casual energy.",
    icon: Sparkles,
    accent: "#7C3AED",
  },
  to_genalpha: {
    label: "Gen Alpha",
    eyebrow: "English -> Gen Alpha",
    helper: "Turn standard phrasing into newer, meme-native slang.",
    icon: Zap,
    accent: "#EC4899",
  },
  to_standard: {
    label: "Standard English",
    eyebrow: "Slang -> English",
    helper: "Decode slang-heavy posts, chats, and comment threads.",
    icon: MessageCircle,
    accent: "#10B981",
  },
};

const defaultInput = "I was absolutely delighted by the presentation.";

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function HighlightedText({ text, glossary }) {
  const terms = useMemo(
    () => glossary.map((item) => item.term).filter(Boolean).sort((a, b) => b.length - a.length),
    [glossary],
  );

  if (!terms.length) {
    return text;
  }

  const matcher = new RegExp(`(${terms.map(escapeRegExp).join("|")})`, "gi");
  return text.split(matcher).map((part, index) => {
    const isTerm = terms.some((term) => term.toLowerCase() === part.toLowerCase());
    if (!isTerm) {
      return part;
    }
    return (
      <mark key={`${part}-${index}`} className="slang-mark">
        {part}
      </mark>
    );
  });
}

function SkeletonOutput() {
  return (
    <div className="skeleton-stack" aria-label="Loading translation">
      <span />
      <span />
      <span />
      <span />
    </div>
  );
}

export default function App() {
  const [mode, setMode] = useState("to_genz");
  const [input, setInput] = useState(defaultInput);
  const [output, setOutput] = useState("");
  const [translationId, setTranslationId] = useState("");
  const [glossary, setGlossary] = useState([]);
  const [examples, setExamples] = useState([defaultInput]);
  const [exampleIndex, setExampleIndex] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [explainOpen, setExplainOpen] = useState(true);
  const [feedback, setFeedback] = useState("");
  const [copyState, setCopyState] = useState("");
  const [sharedState, setSharedState] = useState("");
  const [hasCelebrated, setHasCelebrated] = useState(false);

  const activeMode = MODES[mode];
  const charsLeft = MAX_CHARS - input.length;
  const canTranslate = input.trim().length > 0 && input.length <= MAX_CHARS && !loading;

  useEffect(() => {
    getExamples().then(setExamples);
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const sharedInput = params.get("text");
    const sharedOutput = params.get("output");
    const sharedMode = params.get("mode");

    if (sharedMode && MODES[sharedMode]) setMode(sharedMode);
    if (sharedInput) setInput(sharedInput.slice(0, MAX_CHARS));
    if (sharedOutput) setOutput(sharedOutput);
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setExampleIndex((current) => (current + 1) % examples.length);
    }, 3600);
    return () => window.clearInterval(timer);
  }, [examples.length]);

  async function handleTranslate(event) {
    event?.preventDefault();
    if (!canTranslate) return;

    setLoading(true);
    setError("");
    setCopyState("");
    setSharedState("");
    setFeedback("");

    try {
      const result = await translateText({
        text: input,
        direction: mode,
        include_glossary: true,
      });

      setOutput(result.translated_text);
      setTranslationId(result.translation_id);
      setGlossary(result.glossary || []);
      setExplainOpen(Boolean(result.glossary?.length));

      if (!hasCelebrated) {
        confetti({
          particleCount: 80,
          spread: 64,
          origin: { y: 0.68 },
          colors: ["#7C3AED", "#EC4899", "#10B981", "#F9FAFB"],
        });
        setHasCelebrated(true);
      }
    } catch (translationError) {
      setError(translationError.message || "Translation failed. Try again.");
    } finally {
      setLoading(false);
    }
  }

  function handleSwap() {
    if (mode === "to_standard") {
      setMode("to_genz");
    } else {
      setMode("to_standard");
      if (output) setInput(output.slice(0, MAX_CHARS));
    }
  }

  async function handleCopy() {
    if (!output) return;
    await navigator.clipboard.writeText(output);
    setCopyState("Copied");
    window.setTimeout(() => setCopyState(""), 1600);
  }

  async function handleShare() {
    if (!output) return;
    const params = new URLSearchParams({
      mode,
      text: input,
      output,
    });
    const shareUrl = `${window.location.origin}${window.location.pathname}?${params.toString()}`;

    if (navigator.share) {
      await navigator.share({
        title: "VibeCheck translation",
        text: output,
        url: shareUrl,
      });
      return;
    }

    await navigator.clipboard.writeText(shareUrl);
    setSharedState("Link copied");
    window.setTimeout(() => setSharedState(""), 1600);
  }

  async function handleFeedback(rating) {
    setFeedback(rating);
    await submitFeedback({ translation_id: translationId, rating });
  }

  return (
    <div className="app-shell" style={{ "--mode-accent": activeMode.accent }}>
      <header className="site-header">
        <a className="brand" href="#top" aria-label="VibeCheck home">
          <span className="brand-bolt" aria-hidden="true" />
          <span>VibeCheck</span>
        </a>
        <nav className="nav-links" aria-label="Primary navigation">
          <a href="#top">Home</a>
          <a href="#about">About</a>
          <a href="https://github.com/" target="_blank" rel="noreferrer">
            <Github size={16} aria-hidden="true" />
            GitHub
          </a>
        </nav>
      </header>

      <main id="top">
        <section className="hero-layout" aria-labelledby="hero-title">
          <div className="hero-copy">
            <p className="eyebrow">Gen Z & Gen Alpha translator</p>
            <h1 id="hero-title">
              Speak Every <span>Generation</span>
            </h1>
            <p className="hero-subtitle">Translate between standard English and Gen Z or Gen Alpha slang instantly.</p>
            <div className="hero-metrics" aria-label="Product goals">
              <span>3 modes</span>
              <span>1000 chars</span>
              <span>Glossary built in</span>
            </div>
            <a className="scroll-cue" href="#translator" aria-label="Jump to translator">
              <ArrowDown size={18} aria-hidden="true" />
            </a>
          </div>

          <div className="visual-panel" aria-hidden="true">
            <img src={vibeGrid} alt="" />
            <div className="signal-card top-card">No cap, that launch plan ate.</div>
            <div className="signal-card bottom-card">Standard: The plan was excellent.</div>
          </div>
        </section>

        <section id="translator" className="translator-section" aria-label="Translator">
          <div className="mode-tabs" role="tablist" aria-label="Translation modes">
            {Object.entries(MODES).map(([key, item]) => {
              const Icon = item.icon;
              const isActive = mode === key;
              return (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  className={isActive ? "mode-tab active" : "mode-tab"}
                  onClick={() => setMode(key)}
                >
                  <Icon size={18} aria-hidden="true" />
                  <span>{item.label}</span>
                </button>
              );
            })}
          </div>

          <form className="translator-grid" onSubmit={handleTranslate}>
            <div className="panel input-panel">
              <div className="panel-heading">
                <div>
                  <p>{activeMode.eyebrow}</p>
                  <h2>Input</h2>
                </div>
                <button className="icon-button" type="button" onClick={() => setInput(examples[exampleIndex])}>
                  <RefreshCcw size={18} aria-hidden="true" />
                  <span className="tooltip">Try example</span>
                </button>
              </div>
              <textarea
                value={input}
                maxLength={MAX_CHARS}
                onChange={(event) => setInput(event.target.value)}
                placeholder={`Try: ${examples[exampleIndex]}`}
                aria-label="Text to translate"
              />
              <div className="panel-footer">
                <span className={charsLeft < 80 ? "char-count warning" : "char-count"}>
                  {input.length}/{MAX_CHARS}
                </span>
                <span>Conversation lines preserved</span>
              </div>
            </div>

            <div className="swap-column">
              <button className="swap-button" type="button" onClick={handleSwap} aria-label="Swap translation direction">
                <ArrowRightLeft size={19} aria-hidden="true" />
              </button>
            </div>

            <div className="panel output-panel">
              <div className="panel-heading">
                <div>
                  <p>{activeMode.helper}</p>
                  <h2>Output</h2>
                </div>
                <div className="result-actions">
                  <button className="icon-button" type="button" onClick={handleCopy} disabled={!output}>
                    {copyState ? <Check size={18} aria-hidden="true" /> : <Copy size={18} aria-hidden="true" />}
                    <span className="tooltip">{copyState || "Copy output"}</span>
                  </button>
                  <button className="icon-button" type="button" onClick={handleShare} disabled={!output}>
                    <Share2 size={18} aria-hidden="true" />
                    <span className="tooltip">{sharedState || "Share link"}</span>
                  </button>
                </div>
              </div>

              <div className={output ? "output-box has-output" : "output-box"}>
                <AnimatePresence mode="wait">
                  {loading ? (
                    <motion.div key="loading" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                      <SkeletonOutput />
                    </motion.div>
                  ) : (
                    <motion.div
                      key={output || "empty"}
                      initial={{ opacity: 0, y: 8 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -8 }}
                      className="output-text"
                    >
                      {output ? <HighlightedText text={output} glossary={glossary} /> : "Your translated vibe lands here."}
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>

              {error ? <p className="error-message">{error}</p> : null}

              <div className="output-controls">
                <button className="explain-toggle" type="button" onClick={() => setExplainOpen((value) => !value)} disabled={!glossary.length}>
                  <Wand2 size={17} aria-hidden="true" />
                  Explain it
                  <ChevronDown className={explainOpen ? "chevron open" : "chevron"} size={17} aria-hidden="true" />
                </button>
                <div className="feedback" aria-label="Translation feedback">
                  <button
                    type="button"
                    className={feedback === "up" ? "selected" : ""}
                    onClick={() => handleFeedback("up")}
                    disabled={!output}
                    aria-label="Rate translation thumbs up"
                  >
                    <ThumbsUp size={17} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className={feedback === "down" ? "selected" : ""}
                    onClick={() => handleFeedback("down")}
                    disabled={!output}
                    aria-label="Rate translation thumbs down"
                  >
                    <ThumbsDown size={17} aria-hidden="true" />
                  </button>
                </div>
              </div>

              <AnimatePresence initial={false}>
                {explainOpen && glossary.length ? (
                  <motion.div
                    className="glossary"
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                  >
                    {glossary.map((item) => (
                      <article key={`${item.term}-${item.definition}`}>
                        <h3>{item.term}</h3>
                        <p>{item.definition}</p>
                        <small>{item.origin}</small>
                      </article>
                    ))}
                  </motion.div>
                ) : null}
              </AnimatePresence>
            </div>

            <button className="translate-button" type="submit" disabled={!canTranslate}>
              <Send size={18} aria-hidden="true" />
              Translate
            </button>
          </form>
        </section>

        <section id="about" className="about-section" aria-labelledby="about-title">
          <div>
            <p className="eyebrow">Built from the PRD</p>
            <h2 id="about-title">For parents, marketers, educators, creators, and anyone decoding the timeline.</h2>
          </div>
          <div className="about-grid">
            <article>
              <h3>Bidirectional</h3>
              <p>Translate standard English into Gen Z or Gen Alpha, then decode slang back into clear English.</p>
            </article>
            <article>
              <h3>Conversation Aware</h3>
              <p>Paste a short dialogue or chat thread and speaker labels stay intact line by line.</p>
            </article>
            <article>
              <h3>Share Ready</h3>
              <p>Copy the output or generate a shareable URL with the translation embedded.</p>
            </article>
          </div>
        </section>
      </main>
    </div>
  );
}
