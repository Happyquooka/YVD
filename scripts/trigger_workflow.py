import os
import sys
import argparse
import requests
from app.config import get_settings

def trigger_workflow():
    parser = argparse.ArgumentParser(description="Trigger GitHub Actions Workflow via workflow_dispatch API")
    parser.add_argument("--topic", type=str, default="Agentic AI Workflows", help="Video topic")
    parser.add_argument("--duration", type=int, default=5, help="Duration in minutes")
    parser.add_argument("--format", type=str, default="both", help="Output format: long_form, shorts, both")
    parser.add_argument("--quality", type=str, default="ultra", help="Quality preset")
    
    args = parser.parse_args()
    
    settings = get_settings()
    token = os.environ.get("GITHUB_TOKEN") or settings.github_token
    repo = os.environ.get("GITHUB_REPOSITORY") or settings.github_repository
    
    if not token or not repo or repo == "owner/repo":
        print("Error: GITHUB_TOKEN and GITHUB_REPOSITORY environment variables must be configured.", file=sys.stderr)
        print("Example: export GITHUB_TOKEN='ghp_xxx' export GITHUB_REPOSITORY='yourusername/ai-youtube-studio'", file=sys.stderr)
        sys.exit(1)
        
    url = f"https://api.github.com/repos/{repo}/actions/workflows/generate-video.yml/dispatches"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }
    payload = {
        "ref": "main",
        "inputs": {
            "topic": args.topic,
            "duration_minutes": str(args.duration),
            "content_style": "educational",
            "output_format": args.format,
            "language": "en",
            "narration_voice": "en-US-AriaNeural",
            "quality_preset": args.quality,
            "job_id": f"api_job_{os.urandom(4).hex()}"
        }
    }
    
    print(f"Triggering GitHub Actions workflow for repository: {repo}...")
    resp = requests.post(url, headers=headers, json=payload)
    if resp.status_code == 204:
        print("Success! Workflow triggered successfully via GitHub Actions API.")
        print(f"Monitor execution at: https://github.com/{repo}/actions")
    else:
        print(f"Failed to trigger workflow: {resp.status_code} - {resp.text}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    trigger_workflow()
