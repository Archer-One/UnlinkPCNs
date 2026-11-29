"""Build the N-API library from the bundled Rust source (macOS/Linux)."""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile
here = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(prefix='unlink-build-') as build_dir:
 subprocess.run(['cargo', '+1.85.0', 'build', '--release', '--locked', '--manifest-path', str(here/'native/Cargo.toml')], cwd=build_dir, check=True)
target = Path(os.environ.get('CARGO_TARGET_DIR', str(here/'native/target')))
if not target.is_absolute(): target = here/'native'/target
name = 'libunlink_ethereum_native.dylib' if sys.platform == 'darwin' else 'libunlink_ethereum_native.so'
shutil.copy2(target/'release'/name, here/'native.node')
print('Built benchmark/native.node')
