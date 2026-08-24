"""
analyze.py
Agentic RAG pipeline connecting Supabase vectors, RDF graphs, and Gemini 3.6 Flash.
Features SPARQL Query Planning, Retry Logic, and Python-native Web Search.
"""
import os
import json
import time
import random
from dotenv import load_dotenv
from storage import SupabaseGraphStore
from duckduckgo_search import DDGS  # New lightweight search library

class LegalAnalyzer:
    def __init__(self, model_name: str = "gemini-flash-lite-latest", filter_eli: str = None):
        load_dotenv(override=True)
        api_key = os.environ.get("GEMINI1_API_KEY")
        if not api_key:
            raise ValueError("GEMINI1_API_KEY must be defined in your .env file.")
            
        from google import genai
        from google.genai import types
        self.client = genai.Client(api_key=api_key)
        self.types = types
        self.model_name = model_name
        
        self.store = SupabaseGraphStore()
        self.filter_eli = filter_eli
        self.graph = self.store.load_graph(filter_eli=filter_eli)

    def _call_gemini_with_retry(self, contents, config, max_retries=4):
        """Wrapper to gracefully handle Google's 429 Rate Limits."""
        for attempt in range(max_retries):
            try:
                return self.client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config
                )
            except Exception as e:
                err_str = str(e).lower()
                if "429" in err_str and attempt < max_retries - 1:
                    sleep_time = (2 ** attempt) + random.uniform(0.5, 1.5)
                    print(f"         [Rate Limit] 429 encountered. Retrying in {sleep_time:.1f}s...")
                    time.sleep(sleep_time)
                else:
                    raise e

    def _get_embedding(self, text: str) -> list:
        # Strictly locked to gemini-embedding-001 as requested
        response = self.client.models.embed_content(
            model='gemini-embedding-001',
            contents=text,
            config=self.types.EmbedContentConfig(output_dimensionality=1536)
        )
        return response.embeddings[0].values

    def _plan_sparql_queries(self, user_question: str) -> list[str]:
        prompt = f"""
You are an expert SPARQL Query Planner for the LOMO 1.0.0 and ELI 1.5 Legal Ontology.
Translate the user's question into valid SPARQL 1.1 queries. 

PREFIXES TO USE:
PREFIX eli: <http://data.europa.eu/eli/ontology#>
PREFIX lomo: <http://data.europa.eu/leg/lomo#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

QUERY TEMPLATES:
1. DEFINITIONS: `?rule a lomo:Definition ; lomo:hasDefiniendum ?term ; lomo:hasDefiniens ?meaning .`
2. PRESCRIPTIVE RULES: `?rule a lomo:PrescriptiveRule ; lomo:hasDeonticModality ?modality ; lomo:legalText ?text .`
3. SCOPE & EXCLUSIONS: `?rule a lomo:ScopeRule ; lomo:legalText ?text .`
4. ACTIONS & AGENTS: `?action a lomo:Action ; lomo:hasAgentRole ?roleNode . ?roleNode lomo:forAgent ?agent .`
5. DIGITAL RESOURCES: `?rule lomo:references ?resource . ?resource rdfs:label ?resName .`
6. TIMELINES & DEADLINES: `?target lomo:atTime ?timeNode . ?timeNode lomo:hasFunction ?func .`
7. DEROGATIONS/EXEMPTIONS: `?rule lomo:derogatesFrom ?targetRule .`
8. TECHNICAL DOCUMENTATION: `?result a lomo:ActionResult ; rdfs:label ?docName ; lomo:establishedIn ?subdiv .`
9. CHAIN OF EVIDENCE: `?act a eli:LegalResource ; eli:title ?title ; eli:in_force ?status ; eli:date_applicability ?appDate . OPTIONAL {{ ?act eli:amends|eli:repeals ?targetAct . }}`
10. GOVERNANCE: `?rule a lomo:InstitutionalRule ; lomo:legalText ?text .` Or filter `lomo:ImplementationAndOversightRule` for "fine|penalty".

User Question: "{user_question}"

Return ONLY a JSON array of raw SPARQL query strings. MAXIMUM 3 QUERIES. No markdown, no explanations.
"""
        try:
            res = self._call_gemini_with_retry(
                contents=prompt,
                config=self.types.GenerateContentConfig(temperature=0.0)
            )
            raw_text = res.text.strip().removeprefix('```json').removesuffix('```').strip()
            return json.loads(raw_text)
        except Exception as e:
            print(f"         [Query Planner Error] {e}")
            return []

    def _execute_sparql(self, query: str) -> list[dict]:
        try:
            results = self.graph.query(query)
            return [{str(var): str(row[var]) for var in results.vars if row[var]} for row in results]
        except Exception as e:
            return []

    def ask_natural_language(self, user_question: str, role_instruction: str = "", chat_history: list = None, compliance_document: str = None, use_web_search: bool = False) -> dict:
        chat_history = chat_history or []
        history_text = "\n".join([f"{msg['role'].capitalize()}: {msg['content']}" for msg in chat_history])

        # --- STAGE 1: KNOWLEDGE GRAPH (SPARQL) ---
        planned_queries = self._plan_sparql_queries(user_question)
        planned_queries = planned_queries[:3] 
        
        graph_data = []
        for q in planned_queries:
            graph_data.extend(self._execute_sparql(q))

        # --- STAGE 2: SEMANTIC SEARCH (VECTOR) ---
        query_vector = self._get_embedding(user_question)
        db_chunks = self.store.match_chunks(query_vector, threshold=0.50, count=4)
        vector_context = [f"URI: {c.get('subdivision_uri', 'Unknown')}\nText: {c['chunk_id']}" for c in db_chunks]

        # --- STAGE 3: LIVE WEB SEARCH (PYTHON NATIVE) ---
        web_search_context = ""
        web_search_used = False
        if use_web_search:
            try:
                print("         [Web Search] Fetching live internet context...")
                results = DDGS().text(user_question, max_results=3)
                web_search_context = "\n--- LIVE WEB SEARCH RESULTS ---\n"
                for r in results:
                    web_search_context += f"Source: {r.get('title', 'Unknown')} ({r.get('href', '')})\nSnippet: {r.get('body', '')}\n\n"
                web_search_used = True
            except Exception as e:
                print(f"         [Web Search Error] {e}")
                web_search_context = "\n--- LIVE WEB SEARCH RESULTS ---\n(Web search failed or timed out.)\n"

        # --- STAGE 4: SYNTHESIS ---
        compliance_block = f"\n--- USER PROVIDED TARGET DOCUMENT FOR COMPLIANCE AUDIT ---\n{compliance_document}\n" if compliance_document else ""

        synthesis_prompt = f"""
You are an expert EU Legal Assistant. You are equipped with direct excerpts from the LOMO 1.0.0 Knowledge Graph.

User Query: "{user_question}"

--- YOUR PERSONA & LENS ---
{role_instruction if role_instruction else "Provide a clear, authoritative, and structured legal answer."}

--- CONVERSATION HISTORY ---
{history_text if history_text else "No prior history."}
{compliance_block}
--- CONTEXT 1: STRUCTURED KNOWLEDGE GRAPH FACTS ---
{json.dumps(graph_data[:15], indent=2) if graph_data else "No structural matches."}

--- CONTEXT 2: VERBATIM LEGAL TEXT (SEMANTIC SEARCH) ---
{chr(10).join(vector_context) if vector_context else "No semantic text matches found."}
{web_search_context}
INSTRUCTIONS:
1. Base your answer primarily on the provided CONTEXT 1, CONTEXT 2, and LIVE WEB SEARCH RESULTS.
2. If a 'USER PROVIDED TARGET DOCUMENT' is attached, perform a thorough compliance audit against the legal context. Point out specific gaps, risks, or passing criteria.
3. Be professional, structured, and easy to read. Use bullet points for workflows or multi-part rules.
"""
        config = self.types.GenerateContentConfig(temperature=0.1)

        response = self._call_gemini_with_retry(
            contents=synthesis_prompt,
            config=config,
            max_retries=4
        )
        
        answer_text = response.text

        if web_search_used:
            answer_text += "\n\n<hr class=\"my-4 border-slate-200\"><span class=\"text-xs italic font-bold text-orange-500\">Supplemented with real-time internet search, may not reflect the strictly curated internal EU regulation database.</span>"
            #answer_text += "\n\n---\n*Disclaimer: Supplemented with real-time internet search, may not reflect the strictly curated internal EU regulation database.*"

        return {
            "answer": answer_text,
            "raw_results": {
                "sub_queries_used": [c.get('subdivision_uri', 'Unknown') for c in db_chunks],
                "web_search_used": web_search_used
            }
        }