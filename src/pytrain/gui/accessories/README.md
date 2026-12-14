# Tk accessory interfaces

This directory contains the retained Tk GUI implementations only.

Edit shared accessory types, operations, variants, artwork metadata, configuration,
and registry behavior in **`src/pytrain/accessories/`**. Add or change accessory
metadata in **`src/pytrain/accessories/defs/`**, including Launch Pad.

The former `defs/` directory and the `accessory_registry.py`, `accessory_type.py`,
`bootstrap_accessories.py`, `config.py`, and `configured_accessory.py` forwarding
files have been retired. Do not recreate them here.

For existing user scripts, this package's initializer still resolves the old
metadata import paths to the authoritative modules. New code should import from
`pytrain.accessories` directly. These aliases do not load Tk or create a GUI.
