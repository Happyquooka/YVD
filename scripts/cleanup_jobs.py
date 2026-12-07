import os
import shutil
import glob
import time

def cleanup():
    print("Cleaning up old job temporary workspaces (> 7 days)...")
    workspace_dir = "workspace"
    if os.path.exists(workspace_dir):
        for item in os.listdir(workspace_dir):
            item_path = os.path.join(workspace_dir, item)
            if os.path.isdir(item_path):
                # Check modification time
                mtime = os.path.getmtime(item_path)
                if time.time() - mtime > 7 * 86400:
                    shutil.rmtree(item_path)
                    print(f"Removed expired workspace: {item_path}")
    print("Cleanup completed.")

if __name__ == "__main__":
    cleanup()
