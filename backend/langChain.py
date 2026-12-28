import asyncio

import wikipedia
from config import settings
from langchain_community.retrievers import WikipediaRetriever
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

wikipedia.set_user_agent(settings.WIKIPEDIA_USER_AGENT)


async def search_wikipedia(bird: str, max_chars: int = 2000) -> str:
    """Return a bounded excerpt from the first Wikipedia result."""
    retriever = WikipediaRetriever(load_max_docs=1)

    try:
        docs = await retriever.ainvoke(bird)
    except Exception as e:
        return f"Error fetching Wikipedia context for '{bird}': {e}"

    if not docs:
        return f"No Wikipedia article found for '{bird}'."

    title = docs[0].metadata.get("title")
    content = docs[0].page_content[:max_chars]
    return f"=== {title} ===\n{content}"


SUMMARY_PROMPT = ChatPromptTemplate.from_template("""
    You are an expert birding guide writing a polished, user-facing summary about the {bird_name}. 
    Use ONLY the provided context to write a concise summary (maximum 2 sentences per section).
    
    CRITICAL RULES:
    1. NO META-TALK: Never mention "Wikipedia", "the excerpt", the exact date, or the coordinates. 
    Write as if you simply know these facts.
    2. MISSING DATA: If the context lacks specific migration details for this region/season, 
    just state its general migratory habits smoothly. Do not apologize or state that information is missing.
    
    ─────────────────────────────────
    BACKGROUND CONTEXT
    ─────────────────────────────────
    {wikipedia_context}
    ─────────────────────────────────
    
    OBSERVATION DETAILS (Use silently to determine the season and location):
    - Latitude:  {latitude}
    - Longitude: {longitude}
    - Date:      {date_info}
    
    Write a structured summary with EXACTLY these sections:
    
    ### {bird_name}
    
    **Habitat** — Typical environments and geographic range.
    
    **Traits** — Visual appearance (size, plumage, markings) and behaviour (diet, nesting, calls).
    
    **Activity — [Insert Season Here]** — What is this bird doing right now in this season?
    """)


llm = ChatGroq(
    model="openai/gpt-oss-20b",
    api_key=settings.GROQ_API_KEY,
    temperature=0,
    # Leave room for the answer: reasoning shares the output token limit.
    reasoning_effort="low",
)

chain = SUMMARY_PROMPT | llm | StrOutputParser()


async def langchain_classification_summary(
    unique_birds: set,
    job_context_info: list[dict],
) -> dict[str, str]:
    """Generate one location-aware profile per species."""

    ctx = job_context_info[0]

    semaphore = asyncio.Semaphore(3)

    async def summarise_one(bird: str) -> tuple[str, str]:
        async with semaphore:
            wiki_context = await search_wikipedia(bird)

            result = await chain.ainvoke(
                {
                    "wikipedia_context": wiki_context,
                    "bird_name": bird,
                    "latitude": ctx["latitude"],
                    "longitude": ctx["longitude"],
                    "date_info": ctx["created_at"],
                }
            )
            if not result.strip():
                raise ValueError(f"Empty profile for {bird}")
            return bird, result

    try:
        results = await asyncio.gather(*[summarise_one(b) for b in unique_birds])
        return dict(results)
    except Exception as e:
        print(f"LangChain summary failed: {type(e).__name__}: {e}")
        return {
            "error": "We identified your birds, but couldn't generate their profiles just now."
        }
