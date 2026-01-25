from huggingface_hub import list_repo_files, hf_hub_download
import sys, os

repo_id = sys.argv[1] if len(sys.argv) > 1 else "TheBloke/Mistral-7B-Instruct-v0.1-GGUF"
out_dir = sys.argv[2] if len(sys.argv) > 2 else "app/models"
os.makedirs(out_dir, exist_ok=True)

print("Listing files in:", repo_id)
files = list_repo_files(repo_id)
ggufs = [f for f in files if f.lower().endswith(".gguf")]
if not ggufs:
    print("NO_GGUF_FOUND")
    sys.exit(2)

fname = ggufs[0]
print("Downloading:", fname)
path = hf_hub_download(repo_id=repo_id, filename=fname, repo_type="model", cache_dir=out_dir)
print("Saved to:", path)