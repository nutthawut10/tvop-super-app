"""TVOP SPARK Idea — shared branding settings for the Kaizen app."""

from app.portal_branding import (
    KAIZEN_DEFAULT_LOGO,
    KAIZEN_DEFAULT_NAME,
    KAIZEN_DEFAULT_TAGLINE,
    KAIZEN_SPARK_ITEMS,
    get_portal_app_branding,
    LOGO_ALLOWED_EXTENSIONS,
    MAX_LOGO_BYTES,
)

DEFAULT_APP_NAME = KAIZEN_DEFAULT_NAME
DEFAULT_TAGLINE = KAIZEN_DEFAULT_TAGLINE
DEFAULT_LOGO_PATH = KAIZEN_DEFAULT_LOGO
SPARK_ITEMS = KAIZEN_SPARK_ITEMS

SETTING_APP_NAME = 'kaizen_app_name'
SETTING_TAGLINE = 'kaizen_app_tagline'
SETTING_LOGO = 'kaizen_app_logo'


def get_kaizen_branding():
    """Return current Kaizen app branding (name, tagline, logo URL/path)."""
    branding = get_portal_app_branding('kaizen')
    return {
        'app_name': branding['name'],
        'tagline': branding['tagline'],
        'logo_path': branding['logo_path'],
        'logo_url': branding['logo_url'],
        'spark_items': branding['spark_items'],
        'default_logo_path': DEFAULT_LOGO_PATH,
    }
