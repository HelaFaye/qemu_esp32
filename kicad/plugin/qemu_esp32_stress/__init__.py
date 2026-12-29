"""qemu_esp32 stress run, a KiCad PCB editor action plugin (docs/stress-testing.md, 5).

Install: link this directory into KiCad's scripting plugin folder, for example
~/.local/share/kicad/<version>/scripting/plugins/qemu_esp32_stress, then Tools >
External Plugins > Refresh Plugins. Outside KiCad (no pcbnew or wx) it registers
nothing, so its logic can be imported and tested.
"""
try:
    from .action import StressAction
except ImportError:            # not inside KiCad: core.py is still importable
    StressAction = None
else:
    StressAction().register()
