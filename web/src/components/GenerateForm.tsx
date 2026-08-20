import { useState } from "react";

export interface GenerateFormValues {
  topic: string;
  user_provided_facts: string;
  tone: string;
  formats: string[];
  max_revisions: number;
  fact_check_strictness: string;
}

interface Props {
  onSubmit: (values: GenerateFormValues) => void;
  submitting: boolean;
}

const PRIMARY_FORMATS = [
  { key: "linkedin", label: "LinkedIn Post" },
  { key: "twitter", label: "Twitter Thread" },
  { key: "technical", label: "Technical Markdown" },
] as const;

const TONE_PRESETS = [
  { value: "", label: "No specific guidance" },
  { value: "Confident and professional, for recruiters and hiring managers", label: "Professional — for recruiters" },
  { value: "Casual and relatable, for peers and friends", label: "Casual — for peers" },
  { value: "Bold and opinionated, for a broad public audience", label: "Confident & bold" },
  { value: "Precise and technical, for an engineering audience", label: "Technical & precise" },
  { value: "__custom__", label: "Custom…" },
] as const;

const STRICTNESS_OPTIONS = [
  { key: "lenient", label: "Lenient" },
  { key: "standard", label: "Standard" },
  { key: "strict", label: "Strict" },
] as const;

function SectionLabel({ children }: { children: React.ReactNode }) {
  return <label className="block text-[13px] font-medium text-zinc-300 mb-2">{children}</label>;
}

export default function GenerateForm({ onSubmit, submitting }: Props) {
  const [topic, setTopic] = useState("");
  const [facts, setFacts] = useState("");
  const [selectedFormat, setSelectedFormat] = useState<string>("linkedin");
  const [customPlatform, setCustomPlatform] = useState("");
  const [tonePreset, setTonePreset] = useState<string>("");
  const [customTone, setCustomTone] = useState("");
  const [maxRevisions, setMaxRevisions] = useState(3);
  const [strictness, setStrictness] = useState<string>("standard");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!topic.trim()) {
      setError("Give the pipeline a topic to write about.");
      return;
    }

    const format = customPlatform.trim() || selectedFormat;
    const tone = tonePreset === "__custom__" ? customTone.trim() : tonePreset;

    onSubmit({
      topic: topic.trim(),
      user_provided_facts: facts.trim(),
      tone,
      formats: [format],
      max_revisions: maxRevisions,
      fact_check_strictness: strictness,
    });
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-6">
      <div>
        <SectionLabel>
          Topic or URL <span className="text-violet-400">*</span>
        </SectionLabel>
        <textarea
          value={topic}
          onChange={(e) => setTopic(e.target.value)}
          rows={3}
          placeholder="e.g. My journey from Codeforces Newbie to Expert"
          className="w-full rounded-xl bg-zinc-900/70 border border-zinc-800 px-3.5 py-3 text-sm text-zinc-100 placeholder-zinc-600 outline-none focus:border-violet-500 focus:ring-2 focus:ring-violet-500/20 transition resize-none"
        />
      </div>

      <div>
        <SectionLabel>
          Your facts &amp; stats <span className="text-zinc-500 font-normal">(optional)</span>
        </SectionLabel>
        <textarea
          value={facts}
          onChange={(e) => setFacts(e.target.value)}
          rows={2}
          placeholder="e.g. Codeforces rating 1847 (Expert)"
          className="w-full rounded-xl bg-zinc-900/70 border border-zinc-800 px-3.5 py-3 text-sm text-zinc-100 placeholder-zinc-600 outline-none focus:border-violet-500 focus:ring-2 focus:ring-violet-500/20 transition resize-none"
        />
        <p className="text-[11px] text-zinc-500 mt-1.5 leading-snug">
          Ground truth the Fact Checker can't find by search — treated as authoritative.
        </p>
      </div>

      <div>
        <SectionLabel>Output format</SectionLabel>
        <div className="grid grid-cols-3 gap-1 rounded-xl bg-zinc-900/70 border border-zinc-800 p-1">
          {PRIMARY_FORMATS.map((f) => {
            const active = !customPlatform.trim() && selectedFormat === f.key;
            return (
              <button
                type="button"
                key={f.key}
                onClick={() => {
                  setSelectedFormat(f.key);
                  setCustomPlatform("");
                }}
                className={`text-[12.5px] font-medium rounded-lg py-2 px-1.5 transition text-center leading-tight ${
                  active
                    ? "bg-violet-600 text-white shadow-sm shadow-violet-900/40"
                    : "text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/60"
                }`}
              >
                {f.label}
              </button>
            );
          })}
        </div>
        {customPlatform.trim() && (
          <p className="text-[11px] text-violet-400 mt-1.5">
            Using custom platform "{customPlatform.trim()}" (set in Advanced Agent Controls below).
          </p>
        )}
      </div>

      <div>
        <SectionLabel>Target audience / tone</SectionLabel>
        <select
          value={tonePreset}
          onChange={(e) => setTonePreset(e.target.value)}
          className="w-full rounded-xl bg-zinc-900/70 border border-zinc-800 px-3.5 py-2.5 text-sm text-zinc-100 outline-none focus:border-violet-500 focus:ring-2 focus:ring-violet-500/20 transition appearance-none cursor-pointer"
        >
          {TONE_PRESETS.map((t) => (
            <option key={t.value} value={t.value} className="bg-zinc-900">
              {t.label}
            </option>
          ))}
        </select>
        {tonePreset === "__custom__" && (
          <input
            value={customTone}
            onChange={(e) => setCustomTone(e.target.value)}
            placeholder="e.g. wry and understated, for other engineers"
            className="w-full mt-2 rounded-xl bg-zinc-900/70 border border-zinc-800 px-3.5 py-2.5 text-sm text-zinc-100 placeholder-zinc-600 outline-none focus:border-violet-500 focus:ring-2 focus:ring-violet-500/20 transition"
          />
        )}
      </div>

      <div className="rounded-xl border border-zinc-800 overflow-hidden">
        <button
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="w-full flex items-center justify-between px-3.5 py-2.5 text-[13px] font-medium text-zinc-300 hover:bg-zinc-900/50 transition"
        >
          <span>Advanced Agent Controls</span>
          <span className="text-zinc-500 text-xs">{showAdvanced ? "▲" : "▼"}</span>
        </button>

        {showAdvanced && (
          <div className="px-3.5 pb-4 pt-1 space-y-5 border-t border-zinc-800 bg-zinc-950/30">
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-[12.5px] font-medium text-zinc-300">Max revisions</span>
                <span className="text-[12.5px] font-mono text-violet-400">{maxRevisions}</span>
              </div>
              <input
                type="range"
                min={1}
                max={3}
                step={1}
                value={maxRevisions}
                onChange={(e) => setMaxRevisions(Number(e.target.value))}
                className="w-full accent-violet-500"
              />
              <p className="text-[11px] text-zinc-500 mt-1">
                How many Writer↔Critic loops before the pipeline stops and returns its best attempt.
              </p>
            </div>

            <div>
              <span className="text-[12.5px] font-medium text-zinc-300 block mb-1.5">Fact-check strictness</span>
              <div className="grid grid-cols-3 gap-1 rounded-lg bg-zinc-900/70 border border-zinc-800 p-1">
                {STRICTNESS_OPTIONS.map((s) => (
                  <button
                    type="button"
                    key={s.key}
                    onClick={() => setStrictness(s.key)}
                    className={`text-[11.5px] font-medium rounded-md py-1.5 transition ${
                      strictness === s.key
                        ? "bg-violet-600 text-white"
                        : "text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/60"
                    }`}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <span className="text-[12.5px] font-medium text-zinc-300 block mb-1.5">
                Custom platform <span className="text-zinc-500 font-normal">(overrides the format above)</span>
              </span>
              <input
                value={customPlatform}
                onChange={(e) => setCustomPlatform(e.target.value)}
                placeholder="e.g. Instagram, Threads, Mastodon, a blog…"
                className="w-full rounded-lg bg-zinc-900/70 border border-zinc-800 px-3 py-2 text-sm text-zinc-100 placeholder-zinc-600 outline-none focus:border-violet-500 transition"
              />
            </div>
          </div>
        )}
      </div>

      {error && (
        <p className="text-sm text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">{error}</p>
      )}

      <button
        type="submit"
        disabled={submitting}
        className="w-full rounded-xl bg-gradient-to-r from-violet-600 to-fuchsia-600 hover:from-violet-500 hover:to-fuchsia-500 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold py-3.5 transition shadow-lg shadow-violet-900/30"
      >
        {submitting ? "Starting…" : "Run Agent Pipeline"}
      </button>
    </form>
  );
}
