"""Test configuration that loads the bundled BLE library without Home Assistant."""

import sys
from importlib.util import find_spec
from pathlib import Path
from types import ModuleType

INTEGRATION_PATH = (
    Path(__file__).resolve().parents[1] / "custom_components" / "mitsubishi_matouch"
)

custom_components_package = ModuleType("custom_components")
custom_components_package.__path__ = [str(INTEGRATION_PATH.parent)]
sys.modules["custom_components"] = custom_components_package

if find_spec("homeassistant") is None:
    integration_package = ModuleType("custom_components.mitsubishi_matouch")
    integration_package.__path__ = [str(INTEGRATION_PATH)]
    sys.modules["custom_components.mitsubishi_matouch"] = integration_package
