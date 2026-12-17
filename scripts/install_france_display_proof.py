"""Install a reviewed display receipt or revalidate against exact new source bytes."""
import base64
import gzip
import io
import hashlib
import json
from pathlib import Path
import tempfile

STATIC = 'runtime/data/v9/france-static/all.json.gz'
PLATFORM = 'snapshot-inputs/FR/platforms/electra/source-locations.json.gz'
OUTPUT = 'runtime/data/v9/france-display-proof.json.gz'

def install_display_proof(out, proof_file, raw_path=None):
    out, proof_file = Path(out), Path(proof_file)
    destination = out / OUTPUT
    destination.unlink(missing_ok=True)
    if not proof_file.is_file():
        return 'no_reviewed_display_proof'
    try:
        # Keep malformed/unavailable optional evidence from blocking a data refresh.
        if proof_file.stat().st_size > 2 * 1024 * 1024:
            return 'invalid_display_proof'
        payload = base64.b64decode(b''.join(proof_file.read_bytes().split()), validate=True)
        if len(payload) > 1024 * 1024:
            return 'invalid_display_proof'
        with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
            decoded = stream.read(8 * 1024 * 1024 + 1)
        if len(decoded) > 8 * 1024 * 1024:
            return 'invalid_display_proof'
        receipt = json.loads(decoded)
        if (type(receipt.get('schemaVersion')) is not int or receipt.get('schemaVersion') != 1
                or receipt.get('kind') != 'displayOnlyFranceSiteProof'
                or not isinstance(receipt.get('groups'), list)):
            return 'invalid_display_proof'
        fingerprints = {}
        for key, path in [('staticSha256', STATIC), ('platformSha256', PLATFORM)]:
            if not (out / path).is_file():
                return 'no_exact_display_inputs'
            with (out / path).open('rb') as source:
                fingerprints[key] = hashlib.file_digest(source,'sha256').hexdigest()
        rebound = any(value != receipt['evidence'][key] for key, value in fingerprints.items())
        if rebound:
            if raw_path is None or not Path(raw_path).is_file():
                return 'no_exact_display_inputs'
            from revalidate_france_display_proof import revalidate
            receipt = revalidate(receipt, out / STATIC, out / PLATFORM, Path(raw_path),
                                 (out / STATIC).with_name('manifest.json'), fingerprints)
            payload = gzip.compress(json.dumps(receipt, ensure_ascii=False, separators=(',', ':'),
                                                 sort_keys=True).encode() + b'\n', mtime=0)
    except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
        return 'invalid_display_proof'
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(payload)
            handle.close()
            temp.replace(destination)
        finally:
            temp.unlink(missing_ok=True)
    return f'revalidated_display_proof_installed:{len(receipt["groups"])}' if rebound else 'exact_display_proof_installed'
