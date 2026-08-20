interface Props {
  onDismiss: () => void;
}

// Shown when a live run exhausts its revisions with zero usable draft and
// every failure was a rate limit -- the graceful-degradation path: rather
// than dead-ending on a 429 in the middle of a demo, we tell the viewer
// plainly what happened and hand them a cached trace of the same
// architecture instead of a blank error state.
export default function RateLimitModal({ onDismiss }: Props) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center px-4">
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={onDismiss} />
      <div className="relative w-full max-w-md rounded-2xl border border-amber-500/25 bg-zinc-900 p-6 space-y-4 animate-fade-in-up shadow-2xl">
        <div className="flex items-center gap-2.5">
          <span className="h-9 w-9 rounded-full bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-lg">
            ⚠
          </span>
          <h3 className="text-sm font-semibold text-zinc-100">Live API quota reached</h3>
        </div>
        <p className="text-sm text-zinc-400 leading-relaxed">
          Automatically switching to Demo Mode so you can inspect the agent execution trace — Gemini's free-tier
          quota resets daily, or you can enable billing on your API key for higher limits.
        </p>
        <button
          onClick={onDismiss}
          className="w-full rounded-xl bg-gradient-to-r from-violet-600 to-fuchsia-600 hover:from-violet-500 hover:to-fuchsia-500 text-white font-medium py-2.5 text-sm transition"
        >
          Got it — show me the trace
        </button>
      </div>
    </div>
  );
}
