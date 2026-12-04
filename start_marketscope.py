"""Production entrypoint: resource limits apply before Streamlit/NumPy imports."""
import os
import sys
from importlib.util import find_spec
from pathlib import Path
from shutil import copyfile
from production_runtime import configure

def command():
    return [sys.executable,'-m','streamlit','run','app.py',
            '--server.address=0.0.0.0',f'--server.port={os.environ.get("PORT","8501")}',
            '--server.headless=true','--browser.gatherUsageStats=false',
            '--server.runOnSave=false','--server.fileWatcherType=none',
            '--server.disconnectedSessionTTL=1800','--server.websocketPingInterval=30']

def install_home_screen_icons():
    """Add the shortcut metadata to the pinned Streamlit shell before it serves traffic."""
    package = Path(find_spec("streamlit").origin).parent
    static = package / "static"
    index = static / "index.html"
    html = index.read_text(encoding="utf-8")
    prefix = "./static/marketscope-icons"
    if prefix in html:
        return
    if "</head>" not in html:
        raise ValueError("Streamlit shell has no head element")

    target = static / "static" / "marketscope-icons"
    target.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).with_name("marketscope_icons")
    for name in ("home.webmanifest", *(f"home-icon-{size}.png" for size in (180, 192, 512))):
        copyfile(source / name, target / name)
    tags = (
        f'<link rel="apple-touch-icon" sizes="180x180" href="{prefix}/home-icon-180.png">\n'
        f'<link rel="manifest" href="{prefix}/home.webmanifest">\n'
    )
    updated = index.with_suffix(".tmp")
    updated.write_text(html.replace("</head>", tags + "</head>", 1), encoding="utf-8")
    updated.replace(index)

if __name__=='__main__':
    threads=configure()
    print(f'MarketScope production startup: numeric_threads={threads}; disconnected_session_ttl=1800s; file_watcher=none',flush=True)
    try:
        install_home_screen_icons()
    except (OSError, ValueError) as error:
        print(f'MarketScope home-screen metadata skipped: {error}', file=sys.stderr, flush=True)
    os.execv(sys.executable,command())
