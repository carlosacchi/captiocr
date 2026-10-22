"""Find stable public releases for the current platform."""
import json
import re
import sys
import urllib.error
import urllib.request
from typing import Optional, Tuple

from .logger import get_logger
from ..config.constants import GITHUB_RELEASES_API, GITHUB_RELEASES_URL

logger = get_logger('CaptiOCR.UpdateChecker')
_VERSION = re.compile(r'^(?:macos-)?v?(\d+)\.(\d+)\.(\d+)$')


class UpdateCheckError(RuntimeError):
    """Release discovery failed, rather than proving the app is up to date."""


def _parse_version(version_str: str) -> Tuple[int, ...]:
    match = _VERSION.fullmatch(version_str.strip())
    if not match:
        raise ValueError(f"Invalid stable version: {version_str!r}")
    return tuple(int(part) for part in match.groups())


def check_for_update(current_version: str) -> Optional[Tuple[str, str]]:
    """Return the newest compatible stable release, or raise on discovery errors."""
    try:
        local_version = _parse_version(current_version)
        prefix = 'macos-v' if sys.platform == 'darwin' else 'v'
        extensions = ('.dmg',) if sys.platform == 'darwin' else ('.exe', '.msi')
        newest = local_version
        result = None
        for page in range(1, 11):
            req = urllib.request.Request(
                f"{GITHUB_RELEASES_API}?per_page=100&page={page}",
                headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'CaptiOCR'},
            )
            with urllib.request.urlopen(req, timeout=10) as response:
                releases = json.loads(response.read().decode('utf-8'))
            if not isinstance(releases, list):
                raise ValueError("Unexpected GitHub release-list response")
            for release in releases:
                if not isinstance(release, dict):
                    raise ValueError("Invalid release entry")
                tag = release.get('tag_name', '')
                if not isinstance(tag, str) or not tag.startswith(prefix):
                    continue
                if release.get('draft') or release.get('prerelease'):
                    continue
                if not _VERSION.fullmatch(tag):
                    continue
                assets = release.get('assets', [])
                if not isinstance(assets, list):
                    raise ValueError("Invalid release assets")
                if not any(
                    isinstance(asset, dict)
                    and isinstance(asset.get('name'), str)
                    and asset['name'].endswith(extensions)
                    for asset in assets
                ):
                    continue
                version = _parse_version(tag)
                if version > newest:
                    newest = version
                    result = ('.'.join(map(str, version)), f"{GITHUB_RELEASES_URL}/tag/{tag}")
            if len(releases) < 100:
                return result
        raise ValueError("Release listing exceeded 1000 entries; check the releases page manually")
    except (urllib.error.URLError, OSError, ValueError) as e:
        logger.warning("Could not check for updates: %s", e)
        raise UpdateCheckError(f"Could not check for updates: {e}") from e
