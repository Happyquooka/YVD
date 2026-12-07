import os
import sys
from app.config import get_settings

def validate():
    print("Validating AI YouTube Video Studio Environment...")
    settings = get_settings()
    
    # Check Python version
    if sys.version_info < (3, 11):
        print("Error: Python 3.11 or higher is required.", file=sys.stderr)
        sys.exit(1)
    print(f"Python version: {sys.version.split()[0]} [OK]")
    
    # Check ffmpeg
    if os.system("ffmpeg -version >/dev/null 2>&1") != 0:
        print("Error: FFmpeg is not installed or not in PATH.", file=sys.stderr)
        sys.exit(1)
    print("FFmpeg installation [OK]")
    
    # Check configuration
    print(f"Default model: {settings.gemini_model}")
    print(f"Default quality: {settings.default_video_quality}")
    print("Environment configuration [OK]")
    print("All environment validation checks passed successfully!")

if __name__ == "__main__":
    validate()
