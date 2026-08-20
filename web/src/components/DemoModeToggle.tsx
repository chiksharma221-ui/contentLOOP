interface Props {
  enabled: boolean;
  onChange: (enabled: boolean) => void;
}

export default function DemoModeToggle({ enabled, onChange }: Props) {
  return (
    <button
      type="button"
      onClick={() => onChange(!enabled)}
      title="Replay a cached pipeline run instantly, with no API calls."
      className={`flex items-center gap-2.5 rounded-full border pl-3 pr-1 py-1 transition ${
        enabled ? "border-violet-500/40 bg-violet-500/10" : "border-zinc-800 bg-zinc-900/50"
      }`}
    >
      <span className={`text-[12px] font-medium ${enabled ? "text-violet-300" : "text-zinc-400"}`}>
        Demo Mode
        <span className="hidden sm:inline text-zinc-500 font-normal"> · Instant Cached Replay</span>
      </span>
      <span
        className={`relative h-5 w-9 rounded-full transition-colors ${enabled ? "bg-violet-600" : "bg-zinc-700"}`}
      >
        <span
          className={`absolute top-0.5 h-4 w-4 rounded-full bg-white transition-transform ${
            enabled ? "translate-x-4" : "translate-x-0.5"
          }`}
        />
      </span>
    </button>
  );
}
