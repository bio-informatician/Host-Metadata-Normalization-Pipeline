import os
import re
import numpy as np
import pandas as pd
import torch
import faiss
from tqdm import tqdm

if __package__:
    from .input_data import parse_taxid, read_input_rows, select_host_candidate
else:
    from input_data import parse_taxid, read_input_rows, select_host_candidate

# ================= Configuration =================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.expanduser(
    os.getenv("VIRUS_HOST_NORMALIZER_DIR", SCRIPT_DIR)
)
NCBI_TAX_DIR = os.path.join(BASE_DIR, "db/ncbi_tax")
VIRUSHOST_DB_PATH = os.path.join(BASE_DIR, "db/virushostdb/virushostdb.tsv")
CACHE_DIR = os.path.join(BASE_DIR, "cache")
os.makedirs(CACHE_DIR, exist_ok=True)
HF_CACHE_DIR = os.path.expanduser(
    os.getenv(
        "VIRUS_HOST_NORMALIZER_HF_HOME",
        os.path.join(CACHE_DIR, "huggingface"),
    )
)
os.environ["HF_HOME"] = HF_CACHE_DIR
os.environ["HF_HUB_CACHE"] = os.path.join(HF_CACHE_DIR, "hub")
os.environ.pop("TRANSFORMERS_CACHE", None)

INPUT_FILE = os.path.expanduser(
    os.getenv(
        "VIRUS_HOST_NORMALIZER_INPUT",
        os.path.join(BASE_DIR, "input_viruses.tsv"),
    )
)
OUTPUT_FILE = os.path.expanduser(
    os.getenv(
        "VIRUS_HOST_NORMALIZER_OUTPUT",
        os.path.join(BASE_DIR, "output_normalized_hosts.tsv"),
    )
)

MODEL_NAME = "cambridgeltl/SapBERT-from-PubMedBERT-fulltext"
SAPBERT_THRESHOLD = 0.78  # Cosine similarity threshold (0.0 to 1.0)


# ================= Step 1: Load NCBI Taxonomy =================
def load_ncbi_taxonomy():
    print("[1/4] Loading NCBI names.dmp and nodes.dmp ...")
    nodes = {}       # taxid -> (parent_taxid, rank)
    sci_names = {}   # taxid -> scientific_name
    name_to_id = {}  # lower_name -> taxid

    with open(os.path.join(NCBI_TAX_DIR, "nodes.dmp"), "r", encoding="utf-8") as f:
        for line in f:
            parts = [p.strip() for p in line.split("|")]
            tid, parent_tid, rank = int(parts[0]), int(parts[1]), parts[2]
            nodes[tid] = (parent_tid, rank)

    valid_classes = {
        "scientific name",
        "synonym",
        "common name",
        "genbank common name",
        "equivalent name",
    }
    with open(os.path.join(NCBI_TAX_DIR, "names.dmp"), "r", encoding="utf-8") as f:
        for line in f:
            parts = [p.strip() for p in line.split("|")]
            tid, name, name_class = int(parts[0]), parts[1], parts[3]
            if name_class == "scientific name":
                sci_names[tid] = name
            if name_class in valid_classes:
                # Prioritize official scientific names over synonyms/common names
                if name.lower() not in name_to_id or name_class == "scientific name":
                    name_to_id[name.lower()] = tid

    return nodes, sci_names, name_to_id


def get_lineage_set(tid, nodes):
    lineage = set()
    curr = tid
    while curr in nodes and curr != 1:
        lineage.add(curr)
        parent, _ = nodes[curr]
        if parent == curr:
            break
        curr = parent
    return lineage


def is_virus(tid, nodes):
    return 10239 in get_lineage_set(tid, nodes)


# ================= Step 2: Build or Load SapBERT + FAISS Index =================
def build_or_load_sapbert_index(nodes, sci_names):
    from transformers import AutoTokenizer, AutoModel

    index_path = os.path.join(CACHE_DIR, "ncbi_hosts.faiss")
    meta_path = os.path.join(CACHE_DIR, "ncbi_hosts_meta.tsv")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"[2/4] Loading SapBERT model on {device} ...")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    model = AutoModel.from_pretrained(MODEL_NAME).to(device)
    model.eval()

    if os.path.exists(index_path) and os.path.exists(meta_path):
        print("      Loaded precomputed FAISS index from cache.")
        index = faiss.read_index(index_path)
        meta_df = pd.read_csv(meta_path, sep="\t")
        return tokenizer, model, device, index, meta_df

    print("      Building FAISS vector index for non-viral NCBI taxa (first run only)...")
    host_records = []
    for tid, sname in sci_names.items():
        if tid in nodes and not is_virus(tid, nodes):
            rank = nodes[tid][1]
            if rank in {"species", "subspecies", "genus", "family", "order", "class"}:
                host_records.append((tid, sname, rank))

    meta_df = pd.DataFrame(host_records, columns=["taxid", "sci_name", "rank"])
    names_list = meta_df["sci_name"].tolist()

    batch_size = 256
    all_embeddings = []
    with torch.no_grad():
        for i in tqdm(range(0, len(names_list), batch_size), desc="Encoding NCBI Taxa"):
            batch = names_list[i : i + batch_size]
            encoded = tokenizer(
                batch, padding=True, truncation=True, max_length=32, return_tensors="pt"
            ).to(device)
            outputs = model(**encoded)
            # Extract [CLS] token embedding per SapBERT architecture
            cls_emb = outputs.last_hidden_state[:, 0, :]
            cls_emb = torch.nn.functional.normalize(cls_emb, p=2, dim=1)
            all_embeddings.append(cls_emb.cpu().numpy())

    embeddings_matrix = np.vstack(all_embeddings).astype("float32")
    dim = embeddings_matrix.shape[1]
    index = faiss.IndexFlatIP(dim)  # Inner product on L2-normalized vectors = cosine similarity
    index.add(embeddings_matrix)

    faiss.write_index(index, index_path)
    meta_df.to_csv(meta_path, sep="\t", index=False)
    return tokenizer, model, device, index, meta_df


def query_sapbert(queries, tokenizer, model, device, index, meta_df):
    if not queries:
        return {}
    results = {}
    batch_size = 128
    with torch.no_grad():
        for i in range(0, len(queries), batch_size):
            batch = queries[i : i + batch_size]
            encoded = tokenizer(
                batch, padding=True, truncation=True, max_length=32, return_tensors="pt"
            ).to(device)
            outputs = model(**encoded)
            cls_emb = (
                torch.nn.functional.normalize(outputs.last_hidden_state[:, 0, :], p=2, dim=1)
                .cpu()
                .numpy()
                .astype("float32")
            )
            scores, indices = index.search(cls_emb, k=1)
            for q, score, idx in zip(batch, scores[:, 0], indices[:, 0]):
                row = meta_df.iloc[idx]
                results[q] = (int(row["taxid"]), row["sci_name"], row["rank"], float(score))
    return results


# ================= Step 3: Load Virus-Host DB =================
def load_virushost_db():
    print("[3/4] Loading Virus-Host DB for taxonomic rank refinement ...")
    vh_df = pd.read_csv(VIRUSHOST_DB_PATH, sep="\t")
    virus_to_hosts = {}
    for _, row in vh_df.iterrows():
        v_tid = row.get("virus tax id")
        h_tid = row.get("host tax id")
        if pd.notna(v_tid) and pd.notna(h_tid):
            v_tid, h_tid = int(v_tid), int(h_tid)
            virus_to_hosts.setdefault(v_tid, set()).add(h_tid)
    return virus_to_hosts


# ================= Helper: Clean Raw Host Strings =================
def clean_host_string(raw):
    if pd.isna(raw):
        return ""
    text = str(raw).strip()
    if text.casefold() in {"", "-", "na", "n/a", "nan", "none", "null"}:
        return ""
    noise_patterns = [
        r"\bisolated from\b",
        r"\bswab\b",
        r"\btissue\b",
        r"\blung\b",
        r"\bblood\b",
        r"\bfeces\b",
        r"\bserum\b",
        r"\bsp\.\b",
        r"\bspp\.\b",
    ]
    for pat in noise_patterns:
        text = re.sub(pat, " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# ================= Main Execution =================
def main():
    nodes, sci_names, name_to_id = load_ncbi_taxonomy()
    tokenizer, model, device, index, meta_df = build_or_load_sapbert_index(nodes, sci_names)
    virus_to_hosts = load_virushost_db()

    print(f"[4/4] Processing input file: {INPUT_FILE}")
    input_rows = read_input_rows(INPUT_FILE)
    for row in input_rows:
        row["cleaned_candidates"] = [
            {
                **candidate,
                "cleaned_value": clean_host_string(candidate["value"]),
            }
            for candidate in row["host_candidates"]
        ]

    # Pass A: Exact and synonym dictionary lookup against NCBI Taxonomy
    unmatched_queries = set()
    initial_matches = {}

    for row in input_rows:
        for candidate in row["cleaned_candidates"]:
            host = candidate["cleaned_value"]
            if not host or host in initial_matches or host in unmatched_queries:
                continue
            if host.lower() in name_to_id:
                tid = name_to_id[host.lower()]
                rank = nodes.get(tid, (None, "unknown"))[1]
                initial_matches[host] = (
                    tid,
                    sci_names.get(tid, host),
                    rank,
                    1.0,
                    "NCBI_Exact_or_Synonym",
                )
            else:
                unmatched_queries.add(host)

    # Pass B: Semantic matching with SapBERT for unresolved names/typos
    sapbert_preds = query_sapbert(list(unmatched_queries), tokenizer, model, device, index, meta_df)
    for q, (tid, sname, rank, score) in sapbert_preds.items():
        if score >= SAPBERT_THRESHOLD:
            initial_matches[q] = (tid, sname, rank, round(score, 4), "SapBERT_ML")
        else:
            initial_matches[q] = (None, None, None, round(score, 4), "Low_Confidence_Unmatched")

    # Pass C: Refine overly broad taxonomic ranks using Virus-Host DB
    final_rows = []
    for row in input_rows:
        selected_candidate, match = select_host_candidate(
            row["cleaned_candidates"],
            row["host_taxid"],
            initial_matches,
            nodes,
            sci_names,
            is_virus,
        )
        tid, sname, rank, conf, method = match
        v_tid = parse_taxid(row["virus_taxid"])
        provided_host_taxid = parse_taxid(row["host_taxid"])

        refined_tid = tid
        refined_name = sname
        refined_rank = rank
        status_note = "OK" if tid is not None else "Unmatched"

        # Check if matched host rank is broader than species (e.g., genus, family, order)
        if tid and rank not in {"species", "subspecies"}:
            status_note = f"Broad_Taxon ({rank})"
            if v_tid and v_tid in virus_to_hosts:
                known_hosts = virus_to_hosts[v_tid]
                candidates = []
                for kh_tid in known_hosts:
                    if tid in get_lineage_set(kh_tid, nodes):
                        kh_rank = nodes.get(kh_tid, (None, ""))[1]
                        if kh_rank in {"species", "subspecies"}:
                            candidates.append(kh_tid)

                if len(candidates) == 1:
                    refined_tid = candidates[0]
                    refined_name = sci_names.get(refined_tid, refined_name)
                    refined_rank = nodes[refined_tid][1]
                    method += "+VirusHostDB_Resolved"
                    status_note = "Resolved_to_Species"
                elif len(candidates) > 1:
                    cand_names = [f"{sci_names.get(c)} ({c})" for c in candidates[:5]]
                    status_note = "Multiple_Species_Candidates: " + "; ".join(cand_names)

        if (
            tid is not None
            and provided_host_taxid is not None
            and provided_host_taxid in nodes
            and provided_host_taxid in sci_names
            and not is_virus(provided_host_taxid, nodes)
            and provided_host_taxid != tid
            and provided_host_taxid not in get_lineage_set(tid, nodes)
            and tid not in get_lineage_set(provided_host_taxid, nodes)
        ):
            status_note += (
                f"; Host_TaxID_Conflict (input {provided_host_taxid}, "
                f"name matched {tid})"
            )

        output_row = {
            "record_id": row["record_id"],
            "virus_taxid": v_tid,
            "raw_host": row["raw_host"],
            "source_host_field": (
                selected_candidate["field"]
                if selected_candidate
                else row["source_host_field"]
            ),
            "raw_host_scientific_name": row["source_metadata"].get(
                "raw_host_scientific_name",
                row["source_metadata"].get("host_species_name_gtdb", ""),
            ),
            "raw_host_common_name": row["source_metadata"].get(
                "raw_host_common_name",
                row["source_metadata"].get("host_common_name", ""),
            ),
            "normalization_input_host": (
                selected_candidate["value"] if selected_candidate else ""
            ),
            "matched_taxid": refined_tid,
            "standardized_host": refined_name,
            "taxonomic_rank": refined_rank,
            "confidence": conf,
            "method": method,
            "status_note": status_note,
        }
        if row["input_format"] == "custom":
            output_row.update(row["source_metadata"])
            output_row.update(
                {
                    "record_id": row["record_id"],
                    "virus_taxid": v_tid,
                    "raw_host": row["raw_host"],
                    "source_host_field": (
                        selected_candidate["field"]
                        if selected_candidate
                        else ""
                    ),
                    "normalization_input_host": (
                        selected_candidate["value"] if selected_candidate else ""
                    ),
                    "matched_taxid": refined_tid,
                    "standardized_host": refined_name,
                    "taxonomic_rank": refined_rank,
                    "confidence": conf,
                    "method": method,
                    "status_note": status_note,
                }
            )
        final_rows.append(output_row)

    out_df = pd.DataFrame(final_rows)
    out_df.to_csv(OUTPUT_FILE, sep="\t", index=False)
    print(f"Done. Output written to: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
