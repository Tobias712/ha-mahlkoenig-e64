"""Load the HA-independent modules (parser, api, const) without Home Assistant."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types

COMPONENT = Path(__file__).parent.parent / "custom_components" / "mahlkoenig_e64_local"
PKG = "e64local"

if "aiohttp" not in sys.modules:
    try:
        import aiohttp  # noqa: F401
    except ImportError:  # local runs without aiohttp: stub what api.py needs at import
        stub = types.ModuleType("aiohttp")
        stub.ClientTimeout = lambda **_: None
        stub.ClientSession = object
        stub.ClientError = Exception
        stub.ServerFingerprintMismatch = Exception

        class Fingerprint:
            def __init__(self, digest: bytes) -> None:
                self.digest = digest

        stub.Fingerprint = Fingerprint
        sys.modules["aiohttp"] = stub

package = types.ModuleType(PKG)
package.__path__ = [str(COMPONENT)]
sys.modules[PKG] = package
for name in ("const", "parser", "api", "cloud", "xenia", "shot_detector"):
    spec = importlib.util.spec_from_file_location(f"{PKG}.{name}", COMPONENT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[f"{PKG}.{name}"] = module
    spec.loader.exec_module(module)
