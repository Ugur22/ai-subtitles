"""Question normalisation, visual-term matching and follow-up resolution."""
import re
from typing import List, Optional
from models.chat import MAX_PRIOR_VISUAL_RANGES
from services.chat.context import _chat_user_id, _hash_resources_allowed, get_transcription_from_any_source


def _extract_all_speakers_from_query(query: str, video_hash: str) -> List[str]:
    """
    Extract ALL speaker names from query by checking against enrolled speakers
    and segment speaker labels.

    Args:
        query: User's question/query
        video_hash: Video hash to get segments from

    Returns:
        List of speaker names/labels found in query
    """
    if not query:
        return []

    query_lower = query.lower()
    found_speakers = []

    def add_if_mentioned(name: Optional[str], source: str) -> None:
        if not name:
            return
        if name.lower() in query_lower and not any(
            existing.lower() == name.lower() for existing in found_speakers
        ):
            print(f"Found {source} in query: {name}")
            found_speakers.append(name)

    # First, check enrolled speakers (e.g., "Alex", "John")
    try:
        from speaker_recognition import get_speaker_recognition_system
        sr_system = get_speaker_recognition_system()
        user_id = _chat_user_id.get()
        enrolled_speakers = sr_system.list_speakers(user_id) if user_id else []

        for speaker_name in enrolled_speakers:
            add_if_mentioned(speaker_name, "enrolled speaker")
    except Exception as e:
        print(f"Could not load speaker recognition system: {e}")

    if not _hash_resources_allowed.get():
        return found_speakers

    # Check manually tagged face/person names. The frontend exposes these names
    # in @mention autocomplete, so chat retrieval must recognize them too.
    try:
        from services.supabase_service import supabase as get_supabase
        client = get_supabase()
        user_id = _chat_user_id.get()
        if not user_id:
            return found_speakers
        result = (
            client.table("face_tags")
            .select("speaker_name")
            .eq("user_id", user_id)
            .eq("video_hash", video_hash)
            .execute()
        )
        for row in result.data or []:
            add_if_mentioned(row.get("speaker_name"), "face-tagged speaker")
    except Exception as e:
        print(f"Could not check face-tagged speakers: {e}")

    # Also check for SPEAKER_XX labels in segments
    # This handles cases where segments use labels like "SPEAKER_19"
    try:
        transcription = get_transcription_from_any_source(video_hash, user_id)
        if transcription:
            segments = transcription.get('transcription', {}).get('segments', [])

            # Build a set of unique speaker labels
            speaker_labels = set()
            for segment in segments:
                speaker = segment.get('speaker')
                if speaker:
                    speaker_labels.add(speaker)

            # Check if any speaker label is mentioned in the query
            for speaker_label in speaker_labels:
                add_if_mentioned(speaker_label, "speaker label")
    except Exception as e:
        print(f"Could not check segment speakers: {e}")

    return found_speakers


def _load_face_tag_names(video_hash: str) -> list[str]:
    """Return unique manually tagged person names for a video."""
    if not _hash_resources_allowed.get():
        return []
    try:
        from services.supabase_service import supabase as get_supabase

        client = get_supabase()
        user_id = _chat_user_id.get()
        if not user_id:
            return []
        result = (
            client.table("face_tags")
            .select("speaker_name")
            .eq("user_id", user_id)
            .eq("video_hash", video_hash)
            .execute()
        )
        names = []
        for row in result.data or []:
            name = (row.get("speaker_name") or "").strip()
            if name and not any(existing.lower() == name.lower() for existing in names):
                names.append(name)
        return names
    except Exception as e:
        print(f"Could not load face-tag names: {e}")
        return []


def _clean_query_for_retrieval(query: str) -> str:
    """Normalize UI mention syntax before embedding/search providers see it."""
    return (query or "").replace("@", " ").strip()


def _split_user_visual_lines(value: Optional[str]) -> list[str]:
    """Parse user-owned visual search settings from comma/newline text."""
    import re

    if not value:
        return []
    items = []
    for item in re.split(r"[\n,]+", value):
        item = re.sub(r"\s+", " ", item).strip().lower()
        if item and item not in items:
            items.append(item)
    return items


def _user_visual_search_config(profile: Optional[dict]) -> tuple[set[str], list[str]]:
    """Return private per-user visual search trigger terms and CLIP phrases."""
    terms = set(_split_user_visual_lines((profile or {}).get("visual_search_terms")))
    phrases = _split_user_visual_lines((profile or {}).get("visual_search_phrases"))
    return terms, phrases


def _query_matches_user_visual_terms(query: str, user_terms: set[str]) -> bool:
    """Return True when the query contains a user-configured visual trigger."""
    import re

    if not user_terms:
        return False
    cleaned = _clean_query_for_retrieval(query).lower()
    cleaned = re.sub(r"[^\w\s-]+", " ", cleaned)
    words = set(cleaned.split())
    return any(term in cleaned or term in words for term in user_terms)


_GENERIC_SCENE_WORDS = frozenset(
    "the and what whats happens happen happened happening going there then that this these those scene "
    "moment shot frame frames here show describe who where when how why doing does did after before "
    "between from till until minutes minute min mins seconds second secs sec hour hours mark around "
    "about exactly video movie film clip part time point can you tell see look looks next later earlier "
    "again also still now with for his her their they she him them its are was were has have had into "
    "onto out over inside just any some something anything say says said saying talk talks talking "
    "talked speak speaks speaking spoke tell tells told ask asks asked mention mentions mentioned person "
    "people man woman men women guy someone somebody everyone stop stops stopped start starts started "
    "leave leaves left come comes came go goes went get gets got form dialogue dialog without silent "
    "another other else more different one ones "
    "silence quiet speech sound sounds music noise audio voice voices loud hear heard".split()
)


_BROAD_SCENE_QUESTION = re.compile(
    r"\bwhat(?:'s|s| is| was| has)?\s+(?:happen\w*|going on)\b|\bdescribe\b|\bsummar\w*", re.IGNORECASE
)


def _has_visual_subject(query: str) -> bool:
    """Whether the question names something to look for, rather than asking what happens."""
    remainder = _BROAD_SCENE_QUESTION.sub(" ", _clean_query_for_retrieval(query or ""))
    tokens = re.findall(r"[a-z]+", remainder.lower())
    return any(len(token) > 2 and token not in _GENERIC_SCENE_WORDS for token in tokens)


_FOLLOWUP_REFERENCE = re.compile(
    r"\b(doing it|that|this|there|those|them|same scene|while doing"
    r"|she|her|hers|herself|he|him|his|himself|they|their)\b",
    re.IGNORECASE,
)


def _latest_standalone_question(conversation_history: Optional[list]) -> Optional[str]:
    """The most recent user question that names something to look for and doesn't itself refer back."""
    for message in reversed(conversation_history or []):
        if message.get("role") != "user":
            continue
        text = str(message.get("content") or "").strip()
        if text and not _FOLLOWUP_REFERENCE.search(text) and _has_visual_subject(text):
            return text
    return None


def _resolve_contextual_visual_question(
    question: str,
    conversation_history: Optional[list],
    user_visual_terms: Optional[set[str]] = None,
    user_visual_phrases: Optional[list[str]] = None,
    video_hash: Optional[str] = None,
) -> str:
    """
    Expand short follow-up questions for retrieval.

    Users often ask "while doing it" or "that scene" after a previous visual
    question. CLIP/text retrieval needs the implied action repeated explicitly.
    """
    import re

    if not conversation_history:
        return question

    q = question or ""
    q_lower = q.lower()
    has_followup_reference = bool(_FOLLOWUP_REFERENCE.search(q_lower))
    has_elliptical_followup = (
        len(q_lower.split()) <= 8
        and bool(re.match(
            r"^\s*(?:also|and|or|but|still|even|not even|nor|neither|what about|how about)\b",
            q_lower,
        ))
    )
    if not has_followup_reference and not has_elliptical_followup:
        return question

    recent_user_text = " ".join(
        str(msg.get("content", ""))
        for msg in conversation_history[-6:]
        if msg.get("role") == "user"
    ).lower()

    additions = []
    user_visual_terms = user_visual_terms or set()
    user_visual_phrases = user_visual_phrases or []
    if _query_matches_user_visual_terms(recent_user_text, user_visual_terms):
        additions.extend(user_visual_phrases[:3])
    # If a recent message named a person tagged in this video but the current
    # question doesn't, anchor retrieval to them so follow-ups keep the subject.
    if video_hash:
        # Most recently mentioned wins, so "her" follows the latest subject rather than tag-list order.
        latest_pos, latest_name = -1, None
        for name in _load_face_tag_names(video_hash):
            name_lower = name.lower()
            if name_lower in q_lower:
                continue
            matches = list(re.finditer(rf"\b{re.escape(name_lower)}\b", recent_user_text))
            if matches and matches[-1].start() > latest_pos:
                latest_pos, latest_name = matches[-1].start(), name_lower
        if latest_name:
            additions.append(f"involving {latest_name}")

    # "Show me another time that happens" names nothing to look for: search for what the
    # conversation was about, not for those words.
    if not _has_visual_subject(q):
        subject = _latest_standalone_question(conversation_history)
        if subject:
            additions.append(subject)

    if not additions:
        return question

    resolved = f"{question} {' '.join(additions)}"
    print(f"Resolved contextual visual question: '{question}' -> '{resolved}'")
    return resolved


# A follow-up that points back at the scene just inspected ("there", "that moment",
# "in the background"), as opposed to a pronoun that only keeps the subject.
# Existential "there" ("is there a car?", "there was a fight") is not a reference.
_SCENE_REFERENCE = re.compile(
    r"(?<!\bis )(?<!\bare )(?<!\bwas )(?<!\bwere )\bthere\b(?!\s+(?:is|are|was|were|be)\b)(?!['’]s)"
    r"|\b((?:happen\w*|doing|do|did) then|at that (?:point|time)|in the background|in the foreground|in that frame"
    r"|(?:that|this|the same|same) (?:scene|moment|shot|frame|part|clip|point|time|room|place|table|wall))\b",
    re.IGNORECASE,
)
# Wording that asks to leave the scene ("anywhere else", "the whole video").
_SCENE_ESCAPE = re.compile(
    r"\b(elsewhere|anywhere|(?:where|anything|anyone|somewhere|who) else|other (?:scenes?|parts?|times?)|whole (?:video|movie|film)"
    r"|entire (?:video|movie|film)|throughout|again later|ever)\b",
    re.IGNORECASE,
)
def _active_visual_ranges(
    question: str,
    conversation_history: Optional[list],
    prior_visual_ranges: Optional[list],
) -> list[tuple[float, float]]:
    """The previous turn's inspected ranges, when this question is a follow-up about that scene.

    Empty when there is no prior turn, the question names its own time range, or it
    doesn't refer back to the scene (or explicitly asks to look elsewhere).
    """
    if not prior_visual_ranges or not conversation_history:
        return []
    q = question or ""
    if _extract_time_range(q) is not None:
        return []
    if not _SCENE_REFERENCE.search(q) or _SCENE_ESCAPE.search(q):
        return []
    return merge_visual_ranges(prior_visual_ranges)


def merge_visual_ranges(*groups: list) -> list[tuple[float, float]]:
    """Distinct ranges in order, keeping the newest within the cap a request may send back."""
    merged = dict.fromkeys(tuple(pair) for group in groups for pair in group)
    return list(merged)[-MAX_PRIOR_VISUAL_RANGES:]


_VISUAL_STOP_WORDS = frozenset({
    "is", "are", "was", "were", "does", "do", "did", "can", "could",
    "would", "should", "show", "find", "search", "look", "see", "tell",
    "me", "about", "whether", "if", "there", "any", "images", "image",
    "screenshots", "screenshot", "picture", "pictures", "of", "in",
    "looks", "looking", "amazing", "beautiful", "hot",
    "not", "never", "no", "a", "an", "the", "to", "involving",
})


def _visual_query_cleaned(query: str) -> str:
    """Lower-cased question without punctuation or references to the video itself."""
    import re

    cleaned = _clean_query_for_retrieval(query).lower()
    cleaned = re.sub(r"[^\w\s-]+", " ", cleaned)
    cleaned = re.sub(r"\b(in|from|during|inside|within)\s+(this|the|a|an)?\s*(film|movie|video|scene|clip)\b", " ", cleaned)
    return re.sub(r"\b(this|the|a|an)\s+(film|movie|video|scene|clip)\b", " ", cleaned)


def _visual_query_tokens(cleaned: str, extra_stop_words: frozenset = frozenset()) -> list[str]:
    """Content words of a cleaned question, with a repeated "person" kept once."""
    tokens = []
    seen_person = False
    for tok in cleaned.split():
        if not tok or tok in _VISUAL_STOP_WORDS or tok in extra_stop_words:
            continue
        if tok == "person":
            if seen_person:
                continue
            seen_person = True
        tokens.append(tok)
    return tokens


# Words that join two things that must both be visible.
_PART_CONNECTORS = frozenset({"and", "also", "plus", "with"})
# Filler that matters to a question but not to what a frame shows.
_PART_FILLER = frozenset({
    "we", "you", "i", "both", "frame", "frames", "shot", "same", "one", "visible",
    "appear", "appears", "seen", "shown", "showing", "where", "when", "what", "which",
    "how", "has", "have", "having", "their", "his", "her", "its", "them", "it", "that", "this",
})
# Prepositions left dangling at the edge of a part once its neighbour is split off.
_PART_EDGE_WORDS = frozenset({"on", "at", "by", "for", "from", "into", "onto", "near", "next", "together", "along"})
_PERSON_WORDS = frozenset({
    "person", "people", "man", "men", "woman", "women", "guy", "guys", "boy", "boys",
    "girl", "girls", "someone", "somebody", "kid", "kids", "child", "children",
})
_MAX_VISUAL_PARTS = 3


def _visual_query_parts(query: str) -> list[str]:
    """The things a frame must show at once for this question, for ranking a frame by its
    weakest part. CLIP scores a whole phrase as one fuzzy meaning, so "police car" also
    matches officers without a car; scoring "police car" and "car" separately does not.

    "people with red jumpsuits and money" -> ["people with red jumpsuits", "money"]
    (a person word before "with" keeps its description); a single noun phrase adds its
    head noun ("police car" -> ["police car", "car"]). Returns [] when the question names
    one thing only, so ranking stays as it is.
    """
    import re

    cleaned = re.sub(r"\b(as well as|together with|along with)\b", " and ", _visual_query_cleaned(query))
    tokens = _visual_query_tokens(cleaned, _PART_FILLER)

    segments: list[list[str]] = [[]]
    joiners: list[str] = []
    for tok in tokens:
        if tok in _PART_CONNECTORS:
            if segments[-1]:
                segments.append([])
                joiners.append(tok)
            continue
        segments[-1].append(tok)
    if not segments[-1]:
        segments.pop()

    parts: list[list[str]] = []
    for index, segment in enumerate(segments):
        joined_by = joiners[index - 1] if index > 0 else None
        if parts and joined_by == "with" and all(t in _PERSON_WORDS for t in parts[-1]):
            parts[-1] = parts[-1] + ["with"] + segment
        else:
            parts.append(list(segment))

    cleaned_parts: list[str] = []
    for part in parts:
        while part and part[0] in _PART_EDGE_WORDS:
            part = part[1:]
        while part and part[-1] in _PART_EDGE_WORDS:
            part = part[:-1]
        text = " ".join(part)
        if text and text not in cleaned_parts:
            cleaned_parts.append(text)

    if len(cleaned_parts) == 1:
        words = cleaned_parts[0].split()
        head = words[-1]
        if len(words) >= 2 and "with" not in words and not head.endswith("ing") and head not in _PERSON_WORDS:
            cleaned_parts.append(head)
    return cleaned_parts[:_MAX_VISUAL_PARTS] if len(cleaned_parts) >= 2 else []


def _visual_query_variants(
    query: str,
    user_visual_terms: Optional[set[str]] = None,
    user_visual_phrases: Optional[list[str]] = None,
) -> list[str]:
    """
    Build CLIP-friendly visual queries from chatty natural-language questions.

    CLIP image search is sensitive to filler words. A question like
    "is person swimming in this film?" can return fewer results than the
    shorter scene phrase "person swimming". For common movie-scene intents,
    add concrete visual phrases because CLIP performs better on descriptions
    of what appears in a frame than on conversational questions.
    """
    import re

    cleaned = _visual_query_cleaned(query)
    compact = " ".join(_visual_query_tokens(cleaned))

    intent_phrases: list[str] = []
    user_visual_terms = user_visual_terms or set()
    user_visual_phrases = user_visual_phrases or []
    if _query_matches_user_visual_terms(cleaned, user_visual_terms):
        intent_phrases.extend(user_visual_phrases)

    variants = []
    for candidate in (*intent_phrases, compact, _clean_query_for_retrieval(query)):
        candidate = re.sub(r"\s+", " ", candidate).strip()
        if candidate and candidate.lower() not in {v.lower() for v in variants}:
            variants.append(candidate)
    if len(variants) > 1:
        print(f"Visual query variants for '{query}': {variants[:6]}")
    return variants


_CAUSAL_MARKERS = {"why", "because", "reason", "reasons"}


def _is_causal_question(question: str) -> bool:
    """True if the question is asking for a cause/explanation ("why"/"because"
    /"reason"). Movie dialogue tends to state the reason for an event shortly
    *after* the event itself, so causal questions get a forward-biased
    context window in `_retrieve_text_context` -- see `_expand_text_hits_with_
    neighbors`'s `neighbor_chunks_after` and `_lexical_segment_matches`'s
    `after` param."""
    import re

    tokens = re.findall(r"[a-z']+", (question or "").lower())
    return any(token in _CAUSAL_MARKERS for token in tokens)


def _extract_keywords(text: str) -> set[str]:
    """Stop-word-filtered lowercase token set, shared by lexical matching
    and top-ranked-hit keyword annotation."""
    import re

    stop_words = {
        "a", "an", "and", "are", "about", "at", "can", "could", "did", "do",
        "does", "for", "from", "happen", "happened", "how", "i", "in", "is",
        "it", "me", "movie", "of", "on", "or", "scene", "show", "tell",
        "the", "this", "to", "video", "was", "what", "when", "where", "who",
        "why", "with", "would",
    }
    cleaned = _clean_query_for_retrieval(text).lower()
    return {
        token
        for token in re.findall(r"[a-z0-9_'-]+", cleaned)
        if len(token) > 2 and token not in stop_words
    }


def _parse_colon_timestamp(token: str) -> Optional[float]:
    parts = token.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if len(nums) == 2:
        minutes, seconds = nums
        if seconds >= 60:
            return None
        return float(minutes * 60 + seconds)
    hours, minutes, seconds = nums
    if minutes >= 60 or seconds >= 60:
        return None
    return float(hours * 3600 + minutes * 60 + seconds)


def _unit_multiplier(unit: str) -> float:
    u = unit.lower()
    if u.startswith(("h",)):
        return 3600.0
    if u.startswith(("m",)):
        return 60.0
    return 1.0


def _extract_time_range(question: str) -> Optional[tuple[float, float]]:
    import re

    if not question:
        return None

    q = question.strip()
    sep = r"(?:\s*(?:to|till|until|through|thru|[-–—])\s*)"
    unit_word = r"(?:hours?|hrs?|minutes?|mins?|seconds?|secs?)"

    colon_range = re.search(
        rf"(?:\bbetween\s+(?P<b_start>\d{{1,2}}:\d{{2}}(?::\d{{2}})?)\s+and\s+(?P<b_end>\d{{1,2}}:\d{{2}}(?::\d{{2}})?)\b"
        rf"|\b(?P<start>\d{{1,2}}:\d{{2}}(?::\d{{2}})?){sep}(?P<end>\d{{1,2}}:\d{{2}}(?::\d{{2}})?)\b)",
        q,
        re.IGNORECASE,
    )
    if colon_range:
        start = _parse_colon_timestamp(colon_range.group("b_start") or colon_range.group("start"))
        end = _parse_colon_timestamp(colon_range.group("b_end") or colon_range.group("end"))
        if start is not None and end is not None:
            return (start, end) if end >= start else None

    unit_first = re.search(
        rf"(?:\bbetween\s+(?:the\s+)?(?P<b_start>\d+(?:\.\d+)?)\s*[-]?\s*(?P<b_u1>{unit_word})(?:\s+mark)?\s+and\s+"
        rf"(?:the\s+)?(?:(?P<b_u2_pre>{unit_word})\s+)?(?P<b_end>\d+(?:\.\d+)?)"
        rf"(?:\s*[-]?\s*(?P<b_u2_post>{unit_word})(?:\s+mark)?)?\b"
        rf"|\b(?P<start>\d+(?:\.\d+)?)\s*[-]?\s*(?P<u1>{unit_word})(?:\s+mark)?{sep}"
        rf"(?:the\s+)?(?:(?P<u2_pre>{unit_word})\s+)?(?P<end>\d+(?:\.\d+)?)"
        rf"(?:\s*[-]?\s*(?P<u2_post>{unit_word})(?:\s+mark)?)?\b)",
        q,
        re.IGNORECASE,
    )
    if unit_first:
        u1 = unit_first.group("b_u1") or unit_first.group("u1")
        u2 = (
            unit_first.group("b_u2_pre")
            or unit_first.group("b_u2_post")
            or unit_first.group("u2_pre")
            or unit_first.group("u2_post")
            or u1
        )
        start = float(unit_first.group("b_start") or unit_first.group("start")) * _unit_multiplier(u1)
        end = float(unit_first.group("b_end") or unit_first.group("end")) * _unit_multiplier(u2)
        return (start, end) if end >= start else None

    unit_prefix = re.search(
        rf"(?:\bbetween\s+(?P<b_u1>{unit_word})\s+(?P<b_start>\d+(?:\.\d+)?)\s+and\s+"
        rf"(?:(?P<b_u2>{unit_word})\s+)?(?P<b_end>\d+(?:\.\d+)?)\b"
        rf"|\b(?P<u1>{unit_word})\s+(?P<start>\d+(?:\.\d+)?){sep}"
        rf"(?:(?P<u2>{unit_word})\s+)?(?P<end>\d+(?:\.\d+)?)\b)",
        q,
        re.IGNORECASE,
    )
    if unit_prefix:
        u1 = unit_prefix.group("b_u1") or unit_prefix.group("u1")
        u2 = unit_prefix.group("b_u2") or unit_prefix.group("u2") or u1
        start = float(unit_prefix.group("b_start") or unit_prefix.group("start")) * _unit_multiplier(u1)
        end = float(unit_prefix.group("b_end") or unit_prefix.group("end")) * _unit_multiplier(u2)
        return (start, end) if end >= start else None

    unit_last = re.search(
        rf"(?:\bbetween\s+(?P<b_start>\d+(?:\.\d+)?)\s+and\s+(?P<b_end>\d+(?:\.\d+)?)\s*[-]?\s*(?P<b_unit>{unit_word})(?:\s+mark)?\b"
        rf"|\b(?P<start>\d+(?:\.\d+)?){sep}(?P<end>\d+(?:\.\d+)?)\s*[-]?\s*(?P<unit>{unit_word})(?:\s+mark)?\b)",
        q,
        re.IGNORECASE,
    )
    if unit_last:
        mult = _unit_multiplier(unit_last.group("b_unit") or unit_last.group("unit"))
        start = float(unit_last.group("b_start") or unit_last.group("start")) * mult
        end = float(unit_last.group("b_end") or unit_last.group("end")) * mult
        return (start, end) if end >= start else None

    single_colon = re.search(r"\b(?P<t>\d{1,2}:\d{2}(?::\d{2})?)\b", q)
    if single_colon:
        t = _parse_colon_timestamp(single_colon.group("t"))
        if t is not None:
            return (max(0.0, t - 30.0), t + 30.0)

    single_mark = re.search(
        rf"\b(?P<val>\d+(?:\.\d+)?)\s*[-]?\s*(?P<unit>{unit_word})\s+mark\b",
        q,
        re.IGNORECASE,
    )
    if single_mark:
        mult = _unit_multiplier(single_mark.group("unit"))
        t = float(single_mark.group("val")) * mult
        pad_after = 60.0 if mult == 60.0 else 30.0
        return (max(0.0, t - 15.0), t + pad_after)

    single_anchored = re.search(
        rf"\b(?:at|around|near|about)\s+(?:the\s+)?"
        rf"(?:(?P<u_pre>{unit_word})\s+(?P<v_pre>\d+(?:\.\d+)?)|"
        rf"(?P<v_post>\d+(?:\.\d+)?)\s*[-]?\s*(?P<u_post>{unit_word}))\b(?!\s+ago\b)",
        q,
        re.IGNORECASE,
    )
    if single_anchored:
        unit = single_anchored.group("u_pre") or single_anchored.group("u_post")
        val = single_anchored.group("v_pre") or single_anchored.group("v_post")
        mult = _unit_multiplier(unit)
        t = float(val) * mult
        pad_after = 60.0 if mult == 60.0 else 30.0
        return (max(0.0, t - 15.0), t + pad_after)

    return None
