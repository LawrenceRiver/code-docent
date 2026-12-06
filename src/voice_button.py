"""Forward a native button click with the exact state token it displayed."""
from pathlib import Path
import sys
from voice_service import request

if __name__=="__main__":
    result=request(Path.home()/"Library/Application Support/TeachingLens",
                   dict(action=sys.argv[1],index=sys.argv[3] if len(sys.argv)>3 else "",expected=sys.argv[2]))
    sys.exit(int(result.get("isError",False)))
