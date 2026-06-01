from __future__ import annotations

import re
import requests
from typing import Any, Dict, List

from tavily import TavilyClient

from .config import settings

DEBUG_SEARCH_LOGS = True

MAX_QUERIES_PER_MULTI_SEARCH = 3
MAX_TOTAL_SEARCH_RESULTS = 12

def log_search(message: str, detail: str = ""):
    if DEBUG_SEARCH_LOGS:
        text = f"[SEARCH] {message}"
        if detail:
            text += f" | {detail}"
        print(text, flush=True)

def normalize_result(
    title: str | None,
    url: str | None,
    snippet: str | None,
    query: str = "",
    provider: str = "",
) -> Dict[str, str]:
    return {
        "query": query or "",
        "provider": provider or "",
        "title": title or "Untitled",
        "url": url or "",
        "snippet": snippet or "",
    }

def normalize_query(query: str) -> str:
    query = (query or "").lower().strip()

    remove_words = [
        "2023",
        "2024",
        "2025",
        "2026",
        "latest",
        "recent",
        "current",
        "new",
        "updated",
        "analysis",
        "overview",
        "details",
        "financial",
        "report",
        "study",
        "studies",
        "guide",
    ]

    for word in remove_words:
        query = re.sub(rf"\b{word}\b", "", query)

    query = re.sub(r"[^a-z0-9\s]", " ", query)
    query = re.sub(r"\s+", " ", query).strip()

    return query

def dedupe_queries(queries: List[str]) -> List[str]:
    cleaned = []
    seen = set()

    for query in queries:
        query = str(query or "").strip()

        if not query:
            continue

        key = normalize_query(query)

        if not key:
            continue

        if key in seen:
            log_search("duplicate query skipped", query)
            continue

        seen.add(key)
        cleaned.append(query)

    return cleaned[:MAX_QUERIES_PER_MULTI_SEARCH]

def tavily_search(query: str, max_results: int) -> List[Dict[str, str]]:
    if not settings.tavily_api_key:
        log_search("tavily skipped", "missing TAVILY_API_KEY")
        return []

    try:
        client = TavilyClient(api_key=settings.tavily_api_key)

        log_search("tavily search started", query)

        response = client.search(
            query=query,
            max_results=max_results,
            search_depth="advanced",
            include_answer=False,
        )

        results = response.get("results", [])

        log_search("tavily search results", f"query={query}, results={results}")       

        log_search("tavily search completed", f"query={query}, results={len(results)}")

        return [
            normalize_result(
                title=item.get("title"),
                url=item.get("url"),
                snippet=item.get("content"),
                query=query,
                provider="tavily",
            )
            for item in results
        ]

    except Exception as exc:
        log_search("tavily search failed", f"query={query}, error={exc}")

        return [
            normalize_result(
                title="Tavily search error",
                url="",
                snippet=f"{query}: {exc}",
                query=query,
                provider="tavily",
            )
        ]

def brave_search(query: str, max_results: int) -> List[Dict[str, str]]:
    if not settings.brave_api_key:
        log_search("brave skipped", "missing BRAVE_API_KEY")
        return []

    try:
        headers = {
            "X-Subscription-Token": settings.brave_api_key,
            "Accept": "application/json",
        }

        params = {
            "q": query,
            "count": max_results,
        }

        log_search("brave search started", query)

        response = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers=headers,
            params=params,
            timeout=30,
        )

        response.raise_for_status()

        data = response.json()
        web = data.get("web", {}).get("results", [])

        log_search("brave search completed", f"query={query}, results={len(web)}")

        return [
            normalize_result(
                title=item.get("title"),
                url=item.get("url"),
                snippet=item.get("description"),
                query=query,
                provider="brave",
            )
            for item in web
        ]

    except Exception as exc:
        log_search("brave search failed", f"query={query}, error={exc}")

        return [
            normalize_result(
                title="Brave search error",
                url="",
                snippet=f"{query}: {exc}",
                query=query,
                provider="brave",
            )
        ]

def serpapi_search(query: str, max_results: int) -> List[Dict[str, str]]:
    if not settings.serpapi_api_key:
        log_search("serpapi skipped", "missing SERPAPI_API_KEY")
        return []

    try:
        params = {
            "engine": "google",
            "q": query,
            "api_key": settings.serpapi_api_key,
            "num": max_results,
        }

        log_search("serpapi search started", query)

        response = requests.get(
            "https://serpapi.com/search.json",
            params=params,
            timeout=30,
        )

        response.raise_for_status()

        data = response.json()
        organic = data.get("organic_results", [])[:max_results]

        log_search("serpapi search completed", f"query={query}, results={len(organic)}")

        return [
            normalize_result(
                title=item.get("title"),
                url=item.get("link"),
                snippet=item.get("snippet"),
                query=query,
                provider="serpapi",
            )
            for item in organic
        ]

    except Exception as exc:
        log_search("serpapi search failed", f"query={query}, error={exc}")

        return [
            normalize_result(
                title="SerpAPI search error",
                url="",
                snippet=f"{query}: {exc}",
                query=query,
                provider="serpapi",
            )
        ]

def search_web(query: str, max_results: int | None = None) -> List[Dict[str, str]]:
    query = str(query or "").strip()

    if not query:
        return []

    max_results = max_results or settings.max_search_results
    provider = settings.search_provider.lower()

    log_search(
        "search_web",
        f"provider={provider}, query={query}, max_results={max_results}",
    )

    if provider == "brave":
        return brave_search(query, max_results)

    if provider == "serpapi":
        return serpapi_search(query, max_results)

    return tavily_search(query, max_results)

def multi_search(queries: List[str]) -> List[Dict[str, Any]]:
    queries = dedupe_queries(queries)

    log_search("multi_search started", f"queries={queries}")

    seen_urls = set()
    all_results: List[Dict[str, Any]] = []

    for query in queries:
        results = search_web(query)

        log_search("multi_search result", f"results={results}")

        for result in results:
            url = result.get("url", "")

            if url and url in seen_urls:
                continue

            if url:
                seen_urls.add(url)

            all_results.append(result)
            #log_search("multi_search append results", f"all_results={all_results}")
            if len(all_results) >= MAX_TOTAL_SEARCH_RESULTS:
                log_search(
                    "multi_search result limit reached",
                    f"limit={MAX_TOTAL_SEARCH_RESULTS}",
                )
                return all_results

    log_search("multi_search completed", f"results={len(all_results)}")

    return all_results