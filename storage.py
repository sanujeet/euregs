"""
storage.py
Supabase connectivity for RDF triples, document storage, vector similarity, and ingestion logs.
"""
from datetime import datetime
from dotenv import load_dotenv
import os
from rdflib import Graph, URIRef, Literal
from supabase import create_client, Client

class SupabaseGraphStore:
    def __init__(self):
        load_dotenv(override=True)
        url = os.environ.get("SUPABASE1_URL")
        key = os.environ.get("SUPABASE1_KEY")
        if not url or not key:
            raise ValueError("SUPABASE_URL and SUPABASE_KEY must be defined in your .env file.")
        self.client: Client = create_client(url, key)

    # --- Vector & Bucket Storage ---
    def match_entity_vector(self, embedding: list[float], entity_type: str, threshold: float = 0.92) -> dict:
        try:
            res = self.client.rpc("match_entities", {"query_embedding": embedding, "match_threshold": threshold, "match_count": 1, "p_entity_type": entity_type}).execute()
            return res.data[0] if res.data else None
        except Exception:
            return None

    def upsert_entity_vector(self, canonical_uri: str, label: str, entity_type: str, embedding: list[float]):
        try:
            self.client.table("entity_embeddings").upsert({"canonical_uri": canonical_uri, "entity_type": entity_type, "label": label, "embedding": embedding}, on_conflict="canonical_uri").execute()
        except Exception as e:
            print(f"         [DB Warning] Vector upsert error: {e}")

    def upsert_chunk_vector(self, eli_uri: str, file_name: str, chunk_id: str, embedding: list[float]):
        try:
            self.client.table("chunk_embeddings").upsert({"eli_uri": eli_uri, "file_name": file_name, "chunk_id": chunk_id, "embedding": embedding}, on_conflict="eli_uri, chunk_id").execute()
        except Exception as e:
            print(f"         [DB Warning] Chunk vector upsert error: {e}")

    def match_chunks(self, embedding: list[float], threshold: float = 0.55, count: int = 3) -> list:
        try:
            res = self.client.rpc("match_chunks", {"query_embedding": embedding, "match_threshold": threshold, "match_count": count}).execute()
            return res.data if res.data else []
        except Exception as e:
            print(f"         [DB Warning] Chunk match error: {e}")
            return []

    def download_file(self, path: str) -> bytes:
        return self.client.storage.from_("docs").download(path)

    def upload_file(self, path: str, data: bytes):
        """Uploads files (like sidecar JSONs) to the bucket."""
        try:
            self.client.storage.from_("docs").upload(path, data, file_options={"upsert": "true"})
        except Exception as e:
            print(f"         [DB Warning] Bucket upload error for {path}: {e}")

    # --- Telemetry Logs ---
    def log_ingestion_start(self, file_name: str) -> str:
        res = self.client.table("ingestion_logs").insert({"file_name": file_name, "status": "PROCESSING", "created_at": datetime.utcnow().isoformat()}).execute()
        return res.data[0]["id"]

    def log_ingestion_success(self, log_id: str, eli_uri: str, title: str, rules_count: int, actions_count: int):
        self.client.table("ingestion_logs").update({"status": "SUCCESS", "eli_uri": eli_uri, "doc_title": title, "rules_count": rules_count, "actions_count": actions_count}).eq("id", log_id).execute()

    def log_ingestion_failure(self, log_id: str, error_msg: str):
        self.client.table("ingestion_logs").update({"status": "FAILED", "error_message": error_msg}).eq("id", log_id).execute()

    def get_ingestion_logs(self):
        res = self.client.table("ingestion_logs").select("*").order("created_at", desc=True).limit(50).execute()
        return res.data

    def get_all_documents(self):
        res = self.client.table("legal_documents").select("eli_uri, title, doc_type, date_document").order("created_at", desc=True).execute()
        return res.data

    def delete_document(self, eli_uri: str) -> bool:
        """Wipes a document and all its associated vectors/triples from the system."""
        try:
            # 1. Delete knowledge graph triples
            self.client.table("rdf_triples").delete().eq("document_eli", eli_uri).execute()
            # 2. Delete semantic RAG vectors
            self.client.table("chunk_embeddings").delete().eq("eli_uri", eli_uri).execute()
            # 3. Mark ingestion logs as deleted
            self.client.table("ingestion_logs").update({"status": "DELETED"}).eq("eli_uri", eli_uri).execute()
            # 4. Delete the document metadata itself
            self.client.table("legal_documents").delete().eq("eli_uri", eli_uri).execute()
            return True
        except Exception as e:
            print(f"         [DB Warning] Deletion error for {eli_uri}: {e}")
            return False

    # --- RDF Graph Storage ---
    def persist_graph(self, eli_uri: str, metadata: dict, graph: Graph):
        self.client.table("legal_documents").upsert({
            "eli_uri": eli_uri, "title": metadata.get("title", "Untitled Act"), "doc_type": metadata.get("type_document"),
            "date_document": metadata.get("date_document"), "metadata": metadata, "turtle_content": graph.serialize(format="turtle")
        }, on_conflict="eli_uri").execute()

        triples = [{"document_eli": eli_uri, "subject": str(s), "predicate": str(p), "object": str(o), "is_literal": isinstance(o, Literal)} for s, p, o in graph]
        self.client.table("rdf_triples").delete().eq("document_eli", eli_uri).execute()
        for i in range(0, len(triples), 500):
            self.client.table("rdf_triples").insert(triples[i:i+500]).execute()

    def load_graph(self, filter_eli: str = None) -> Graph:
        g = Graph()
        query = self.client.table("rdf_triples").select("subject, predicate, object, is_literal")
        if filter_eli: query = query.eq("document_eli", filter_eli)
        res = query.execute()
        for row in res.data:
            s, p = URIRef(row["subject"]), URIRef(row["predicate"])
            o = Literal(row["object"]) if row["is_literal"] else URIRef(row["object"])
            g.add((s, p, o))
        return g

    # --- Auth & RBAC Management ---
    def get_profile(self, user_id: str):
        res = self.client.table("profiles").select("*").eq("id", user_id).execute()
        return res.data[0] if res.data else None

    def update_last_login(self, user_id: str):
        self.client.table("profiles").update({"last_login": datetime.utcnow().isoformat()}).eq("id", user_id).execute()

    def get_all_profiles(self):
        res = self.client.table("profiles").select("*").order("last_login", desc=True).execute()
        return res.data

    def update_profile(self, user_id: str, updates: dict):
        self.client.table("profiles").update(updates).eq("id", user_id).execute()

    def deduct_credit(self, user_id: str) -> bool:
        profile = self.get_profile(user_id)
        if not profile or profile.get("credits", 0) <= 0: return False
        self.client.table("profiles").update({"credits": profile["credits"] - 1}).eq("id", user_id).execute()
        return True

    def get_config(self, key: str, default: str):
        res = self.client.table("system_config").select("config_value").eq("config_key", key).execute()
        return res.data[0]["config_value"] if res.data else default

    def update_config(self, key: str, value: str):
        self.client.table("system_config").upsert({"config_key": key, "config_value": value}, on_conflict="config_key").execute()

    def create_persona(self, name: str, instruction: str):
        self.client.table("user_roles").upsert({"role_name": name, "prompt_instruction": instruction}, on_conflict="role_name").execute()

    def get_roles(self):
        res = self.client.table("user_roles").select("*").order("role_name").execute()
        return res.data