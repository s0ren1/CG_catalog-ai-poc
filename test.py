from src.utils.ids import workspace_paths
src = "https://github.com/expressjs/express"
rid, work_dir, store_dir, repo_path = workspace_paths(src, None, None)
print("RID:", rid)
print("Repo path:", repo_path)
print("Exists?", repo_path.exists())