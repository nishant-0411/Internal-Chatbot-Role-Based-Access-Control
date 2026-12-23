"""Private local Redis, shared by integration tests and the quota benchmark."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time

import redis

HERE = Path(__file__).resolve().parent


@contextmanager
def isolated_redis(binary):
    with TemporaryDirectory(dir=HERE) as tmp:
        socket = str((Path(tmp) / "r.sock").relative_to(Path.cwd()))
        # Keep redis-server as argv[0]. Ubuntu selects the Redis tool by symlink name.
        server = subprocess.Popen([
            str(Path(binary).absolute()), "--port", "0", "--unixsocket", "r.sock",
            "--unixsocketperm", "700", "--dir", tmp, "--save", "", "--appendonly", "no",
        ])
        db = redis.Redis(unix_socket_path=socket, decode_responses=True)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Redis exited during startup")
                if Path(socket).exists():
                    break
                time.sleep(0.02)
            assert db.ping()
            yield db
        finally:
            db.close()
            server.terminate()
            server.wait(timeout=5)
