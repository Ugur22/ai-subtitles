# 0002. Custom multimodal retrieval and a bounded chat agent, without an LLM framework

- Status: proposed
- Date: 2026-12-02 (records the design as of 2026-11-29)
- Applies to: `backend/services/chat/`, `backend/llm_providers.py`, `backend/routers/chat.py`

## Context
Chat answers questions about one video from its transcript, screenshots and audio events (`docs/ARCHITECTURE.md`, Multi-Modal RAG Chat). Users bring their own provider key, so every LLM call is spent on the user's key. All data, vectors included, is in Supabase Postgres with pgvector, and every search is scoped to the video's owner.

## Decision
Retrieval is written in-house, one module per modality: `text_retrieval.py` (semantic plus lexical, merged), `visual_retrieval.py` (CLIP and caption embeddings) and `audio_retrieval.py`, all under `backend/services/chat/`. Classic retrieval always runs first. When a ready video summary exists, a bounded planner loop (`agent.py`) may add tool lookups. LLM calls go through the in-house `llm_providers.py` over httpx: one OpenAI-compatible tool-calling implementation for OpenAI, Groq, xAI and DeepSeek, plus Anthropic's native format and local Ollama.

## Alternatives considered
- **Provider SDKs.** The `openai` and `groq` packages were dependencies and were removed because "nothing imports them; all LLM providers call their APIs over httpx" (`d480264`).
- **An orchestration framework** (LangChain, LlamaIndex or similar). *Not recorded*: no such dependency appears in `backend/requirements.txt` or in history. Maintainer: add the reason, or leave this marked unknown.
- **An unbounded agent loop.** *Not recorded* as an explicit alternative. The bounds are explicit, though (below).

## Rationale and trade-offs
Verified in the code:
- The loop is capped: `MAX_ROUNDS = 4`, `MAX_CALLS_PER_ROUND = 4`, `MAX_SEARCHES_PER_ROUND = 1` and `LOOP_BUDGET_SECONDS = 12.0` (`agent.py`).
- The loop is cancelled with the stream (`9b999d4`).
- Classic retrieval "always runs first and its context is unchanged" (`93fe45f`).
- The loop is gated by the `video_summaries` flag (`agent.py`).

*Inferred*:
- The caps keep latency and the cost on the user's own key predictable.
- Owning retrieval keeps owner scoping in our code, where invariant tests check it, which matters because the service key bypasses RLS.
- Calling providers over httpx keeps the backend image small and avoids pulling in SDKs.

Cost: every provider quirk (tool refusals, image formats, retries) is handled in `llm_providers.py` by hand.

## Consequences and limitations
- Adding a provider means a new `BaseLLMProvider` subclass. An OpenAI-compatible API reuses `OpenAIToolsMixin`.
- The agent loop only works with models that accept tools. Refusals are remembered per provider instance, and chat falls back to classic context.
- Revisit if chat needs multi-video or cross-user retrieval, longer agent plans than the caps allow, or a provider whose API isn't OpenAI-compatible or Anthropic-native.
- `docs/ARCHITECTURE.md` still places the retrieval functions in `backend/routers/chat.py`. They moved to `backend/services/chat/`.

## Boundaries
Governs chat retrieval, the chat agent loop and how the backend calls LLM providers. It leaves open the embedding models, the index layout and the summary pipeline that feeds the overview.
