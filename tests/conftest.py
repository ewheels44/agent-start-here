import shutil
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.dont_write_bytecode = True


@pytest.fixture
def data(tmp_path):
    """A copy of the sample data folder, so a test can break any file."""
    dst = tmp_path / "data"
    shutil.copytree(REPO / "data", dst)
    return dst


@pytest.fixture
def served(data):
    """The real server on a free port, reading a copy of the sample data. `s.port`, `s.watcher`, `s.data`."""
    import serve
    import start_here
    import watcher as watcher_mod
    w = watcher_mod.Watcher(start_here.Sources(data_dir=data))
    w.check()
    stop = threading.Event()
    srv = serve.build_server(w, 0)                                  # port 0: a free port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=serve.poll_forever, args=(w, stop), kwargs={"interval": 0.05}, daemon=True).start()

    class S:
        pass
    s = S()
    s.port, s.watcher, s.data = srv.server_address[1], w, data
    yield s
    stop.set()
    srv.stopping = True
    w.wake()
    srv.shutdown()
    srv.server_close()
