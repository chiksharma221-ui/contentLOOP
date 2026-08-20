"""
formats.py
----------
Per-content-format specs that parameterize the Writer and Editor prompts
in nodes.py. Not restricted to a fixed list: `format_spec()` resolves a
handful of hand-tuned presets (LinkedIn, X/Twitter, Instagram, Facebook,
Threads, Blog) by name, and falls back to a generic template -- built
from whatever platform name the caller passed in -- for anything else.
That means the dashboard can offer a curated dropdown for the common
cases while still accepting an arbitrary typed-in platform name without a
code change.

Kept as data (a registry + one fallback constructor), not a fork in
nodes.py's control flow: writer_node/editor_node stay platform-agnostic
code that reads `format_spec(state["content_format"])` -- tuning a
platform's rubric, or adding a new preset, never touches the node
functions.
"""

from __future__ import annotations

from dataclasses import dataclass

# Not a Literal on purpose: content_format is user-facing free text (a
# dropdown value OR a typed-in platform name), not a closed enum. See
# format_spec()'s fallback below for how an unrecognized value is handled.
ContentFormat = str


@dataclass(frozen=True)
class FormatSpec:
    label: str
    # Appended to WRITER_SYSTEM_PROMPT: format-specific shape/length/voice
    # instructions for drafting.
    writer_brief: str
    # Appended to EDITOR_SYSTEM_PROMPT's rubric: what the Editor checks
    # for, specific to this format.
    style_guidelines: str
    # Soft target, mentioned to the Writer -- not hard-enforced in code,
    # the Editor's rubric is what actually gates approval.
    target_length: str
    # Shown in the UI (dashboard) as a one-line description of the format.
    ui_description: str
    # A single blunt sentence restating the format constraint. Injected
    # directly into the Writer's user-turn prompt (see nodes.py's
    # writer_node), not just the system prompt -- belt-and-suspenders:
    # `writer_brief` already lives in the system prompt, but a user-turn
    # instruction sitting right next to "Topic: ..." is much harder for
    # the model to under-weight than a paragraph buried in the system
    # message, especially once a revision prompt gets long (research
    # notes + previous draft + feedback all competing for attention).
    explicit_instruction: str


# Aliases so obvious variants ("X", "twitter/x", "Instagram") all resolve
# to the same tuned preset instead of silently falling through to the
# generic template.
_ALIASES: dict[str, str] = {
    "x": "twitter",
    "twitter/x": "twitter",
    "x/twitter": "twitter",
    "ig": "instagram",
    "fb": "facebook",
    "linked in": "linkedin",
    "blog post": "blog",
    "markdown": "technical",
    "technical writeup": "technical",
    "readme": "technical",
    "twitter thread": "twitter",
}

FORMAT_SPECS: dict[str, FormatSpec] = {
    "linkedin": FormatSpec(
        label="LinkedIn Post",
        target_length="150-300 words (LinkedIn truncates long posts behind 'see more')",
        ui_description="A single LinkedIn post: hook, story or insight, clear takeaway.",
        explicit_instruction=(
            "Format this specifically as an engaging LinkedIn post: open with a scroll-stopping "
            "hook as the very first line (no greeting), use short punchy paragraphs with generous "
            "line breaks, write in first person, and end with a clear takeaway plus 3-5 relevant "
            "hashtags."
        ),
        writer_brief="""\
Format: LinkedIn post.
- The first line is what shows before "see more" truncates it -- it must \
work as a hook on its own, with no context. Never waste it on a greeting.
- Short paragraphs (1-3 sentences), generous line breaks -- LinkedIn has \
no real formatting, so whitespace IS your formatting.
- First person, personal and specific, professional register.
- End with a clear takeaway, question, or call-to-action.
- 3-5 relevant hashtags at the very end, not woven into the body.
- Target length: 150-300 words.""",
        style_guidelines="""\
1. First line works as a standalone hook -- no greeting, no "I'm excited \
   to share...".
2. Short paragraphs and line breaks throughout.
3. First-person, specific and concrete, professional register.
4. Ends on a takeaway, opinion, or a question that invites engagement.
5. 3-5 hashtags at the end, not mid-sentence.
6. Under ~300 words total.
7. No AI self-reference ("As an AI...").""",
    ),
    "twitter": FormatSpec(
        label="X / Twitter Post",
        target_length="under 280 characters for a single post; a numbered thread if the content genuinely needs more room",
        ui_description="A single X/Twitter post, or a short numbered thread if the topic needs more room.",
        explicit_instruction=(
            "Format this specifically as a numbered X/Twitter thread (\"1/\", \"2/\", \"3/\", ...) if "
            "the content genuinely needs more than one post, otherwise a single punchy post under "
            "280 characters -- plain, direct language, at most 0-2 hashtags."
        ),
        writer_brief="""\
Format: X (Twitter) post.
- Default to ONE post, under 280 characters. Only write a thread (numbered \
"1/", "2/", ...) if the content genuinely can't fit -- most topics can.
- Punchy, plain language. Cut every word that isn't earning its place.
- Lead with the single most interesting/specific claim, not setup.
- Hashtags are optional and sparse (0-2) -- overuse reads as spammy on \
this platform, unlike LinkedIn/Instagram.
- No corporate/formal register -- direct and a little opinionated reads \
better here than polished.""",
        style_guidelines="""\
1. A single post is under 280 characters; a thread (if used) is numbered \
   and each part stands reasonably on its own.
2. Leads with the sharpest specific claim, not throat-clearing setup.
3. Plain, direct language -- no filler words, no corporate tone.
4. At most 0-2 hashtags, only if they add discoverability (not required).
5. No AI self-reference ("As an AI...").""",
    ),
    "instagram": FormatSpec(
        label="Instagram Caption",
        target_length="50-150 words for the caption body, plus a hashtag block",
        ui_description="An Instagram caption: hook, short story, hashtag block.",
        explicit_instruction=(
            "Format this specifically as an Instagram caption: a scroll-stopping first line, warm "
            "storytelling voice, short lines with line breaks, and a separate hashtag block "
            "(5-15 tags) at the very end."
        ),
        writer_brief="""\
Format: Instagram caption (assume it accompanies an image/carousel you \
don't control -- write copy that stands on its own).
- First line is the hook shown before "more" truncates it in feed.
- Warmer, more personal/storytelling voice than LinkedIn -- this is a \
visual-first, casual platform.
- Short lines/paragraphs with line breaks; emoji are fine if they fit the \
tone, don't force them.
- End with a call-to-action or a question for the comments.
- Hashtag block (5-15 relevant tags) at the very end, separated from the \
caption body by a line break.""",
        style_guidelines="""\
1. First line works as a hook before truncation.
2. Warm, personal/storytelling voice -- not corporate.
3. Short lines with line breaks, easy to scan on mobile.
4. Ends with a CTA or question.
5. A separate hashtag block (5-15 tags) at the end, not mixed into the \
   caption body.
6. No AI self-reference ("As an AI...").""",
    ),
    "facebook": FormatSpec(
        label="Facebook Post",
        target_length="100-250 words",
        ui_description="A conversational Facebook post for a community/personal audience.",
        explicit_instruction=(
            "Format this specifically as a conversational Facebook post for people who already "
            "follow you -- warm tone, gets to the point within the first couple of lines, ends by "
            "inviting comments or discussion."
        ),
        writer_brief="""\
Format: Facebook post.
- Conversational, warm tone -- written for people who know you or follow \
your page, not a cold professional audience.
- Can open a little softer than LinkedIn/Twitter (a short personal framing \
is fine) but still get to the point within the first couple of lines.
- Encourage discussion -- end with a genuine question or invite comments.
- Hashtags are optional and minimal (0-3) -- they're much less load-bearing \
on Facebook than Instagram/LinkedIn.""",
        style_guidelines="""\
1. Conversational, warm tone appropriate for a community/personal audience.
2. Gets to the point within the first 1-2 lines even if it opens softer.
3. Ends by inviting discussion (a question or explicit invite to comment).
4. Hashtags, if used at all, are minimal (0-3).
5. No AI self-reference ("As an AI...").""",
    ),
    "threads": FormatSpec(
        label="Threads Post",
        target_length="under 500 characters, conversational",
        ui_description="A short, conversational Threads post.",
        explicit_instruction=(
            "Format this specifically as a short, conversational Threads post under 500 "
            "characters -- informal register, leads with the specific point rather than setup, "
            "no forced hashtags."
        ),
        writer_brief="""\
Format: Threads post.
- Under 500 characters. Conversational and a little informal -- more \
casual than LinkedIn, less clipped than Twitter/X.
- Lead with the specific point, not setup.
- Fine to end on an open, slightly informal note (not necessarily a hard \
CTA) -- Threads culture favors conversation-starters over polished asks.
- Hashtags are rarely used here -- omit unless there's a strong reason.""",
        style_guidelines="""\
1. Under 500 characters.
2. Conversational register -- informal but not sloppy.
3. Leads with the specific point rather than setup.
4. No forced hashtags.
5. No AI self-reference ("As an AI...").""",
    ),
    "blog": FormatSpec(
        label="Blog Post",
        target_length="600-1000 words, with headers",
        ui_description="A structured long-form blog post with headers and a conclusion.",
        explicit_instruction=(
            "Format this specifically as a structured blog post: use Markdown ## headers for an "
            "intro, 2-4 body sections, and a conclusion, opening with a concrete hook rather than "
            "a dictionary-style definition."
        ),
        writer_brief="""\
Format: blog post.
- Use markdown headers (##) to break the post into sections -- an intro, \
2-4 body sections each covering one sub-point, and a conclusion.
- Open with a concrete hook (a question, a surprising fact, a specific \
scenario) -- not a dictionary-definition opening ("X is a term that \
refers to...").
- Explain, don't just assert: when you make a claim, give the reasoning \
or example behind it, not just the conclusion.
- Conclusion should give the reader a clear takeaway or next step, not \
just restate the intro.
- Target length: 600-1000 words.""",
        style_guidelines="""\
1. Uses markdown headers (##) to structure the post into a clear intro, \
   body sections, and conclusion.
2. Opens with a concrete hook, not a dictionary-style definition of the \
   topic.
3. Claims are explained/supported, not just asserted -- reasoning or a \
   concrete example accompanies non-obvious statements.
4. Conclusion gives a real takeaway or next step, doesn't just restate \
   the introduction.
5. Between roughly 600 and 1000 words -- flag if wildly outside that \
   range in either direction.
6. No AI self-reference ("As an AI...").""",
    ),
    "technical": FormatSpec(
        label="Technical Markdown",
        target_length="400-900 words, structured with headers and code/inline-code where relevant",
        ui_description="A technical write-up in Markdown -- architecture notes, a build log, or a dev-focused explainer, for an engineering audience.",
        explicit_instruction=(
            "Format this specifically as a technical Markdown write-up: use ## headers to "
            "structure it, inline code (`like this`) for exact identifiers/values, precise "
            "engineering language, and no marketing voice or hype adjectives."
        ),
        writer_brief="""\
Format: technical Markdown write-up (think: a dev.to post, a design-doc \
excerpt, or a GitHub README section), for a technically literate audience.
- Use Markdown headers (##) to structure the piece: a short intro framing \
the problem/topic, 2-4 body sections, and a brief conclusion or takeaway.
- Precision over polish: prefer exact terminology, concrete numbers, and \
correct technical detail over vague generalities. Assume the reader can \
tell the difference.
- Use inline code (`like this`) for identifiers, commands, or exact \
values; use fenced code blocks only when an actual snippet materially \
helps (don't force one in).
- Skip the marketing voice entirely -- no hype adjectives, no "revolutionary," \
no rhetorical questions as filler. Write like an engineer explaining \
something to another engineer.
- No hashtags, no emoji unless they're doing real signal work (e.g. a \
status indicator).
- Target length: 400-900 words.""",
        style_guidelines="""\
1. Uses Markdown headers (##) to structure intro, body sections, and a \
   conclusion/takeaway.
2. Technically precise -- exact terminology and concrete specifics, not \
   vague hand-waving.
3. Inline code / fenced code blocks used correctly and only where they \
   add real value.
4. No marketing/hype voice, no filler rhetorical questions.
5. No hashtags; emoji only if functioning as real signal, not decoration.
6. Between roughly 400 and 900 words.
7. No AI self-reference ("As an AI...").""",
    ),
}


def _generic_social_spec(platform_label: str) -> FormatSpec:
    """Fallback for any platform not in FORMAT_SPECS above.

    Built dynamically from whatever the caller passed as
    `content_format` -- so a user typing "Mastodon" or "Bluesky" or
    "TikTok caption" into a free-text field still gets a coherent,
    platform-aware Writer/Editor prompt, just without the hand-tuned
    conventions the presets above encode. This is what makes the
    pipeline "any social media platform" rather than a fixed list.
    """
    label = platform_label.strip() or "social media"
    return FormatSpec(
        label=label,
        target_length="use your judgment for what's native to this platform",
        ui_description=f"A post written for {label}.",
        explicit_instruction=(
            f"Format this specifically as a post for {label}: match its typical length, tone, "
            f"hook style, and use of hashtags/mentions as best you can infer them."
        ),
        writer_brief=f"""\
Format: a post for {label}.
- Match the conventions readers on {label} actually expect: typical \
length, tone, structure, and use of hashtags/mentions for that platform.
- Strong hook in the opening line -- most platforms surface only the \
first line/sentence before a "see more" or scroll-past moment.
- First person, specific and concrete -- avoid generic statements that \
could apply to any platform or any topic.
- End with whatever closing convention fits the platform (a CTA, a \
question, or simply a strong final line).""",
        style_guidelines=f"""\
1. Matches {label}'s typical conventions for length, tone, and structure \
   as best you can infer them.
2. Strong opening hook appropriate for how {label} surfaces posts.
3. Specific and concrete, not generic filler that could apply anywhere.
4. Closes in a way that fits the platform's norms.
5. No AI self-reference ("As an AI...").""",
    )


def format_spec(content_format: str) -> FormatSpec:
    """Resolve a platform name (case/whitespace-insensitive, with common
    aliases) to its `FormatSpec`. Never raises -- an unrecognized
    platform name falls through to `_generic_social_spec` rather than a
    `KeyError`, since the whole point is supporting platforms we didn't
    hardcode.
    """
    key = content_format.strip().lower()
    key = _ALIASES.get(key, key)
    if key in FORMAT_SPECS:
        return FORMAT_SPECS[key]
    return _generic_social_spec(content_format)
