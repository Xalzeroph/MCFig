from mcfig.paths import NATIVE_ASSETS
"""Shared native asset identities and generated vector representations."""
from functools import lru_cache
import json
from .paths import ROOT
from .resolve_mc_assets import active_version

VECTOR_ICONS=NATIVE_ASSETS/'Vector_Icons'

@lru_cache(maxsize=1)
def icon_catalog():
    data=json.loads((ROOT/'mcfig'/'vector_icons.json').read_text(encoding='utf8'))
    return data['version'],{row['texture']:row['model'] for row in data['icons']}

def sprite_identity(identifier,version=None):
    version=version or active_version()
    namespace,texture=identifier.split(':',1) if ':' in identifier else ('minecraft',identifier)
    return namespace,texture,version

def vector_icon(namespace,texture,version):
    native_version,icons=icon_catalog()
    if namespace=='minecraft' and version==native_version and texture in icons:
        return VECTOR_ICONS/(icons[texture]+'.pdf')
    return None
