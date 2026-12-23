import gettext

from Components.Language import language
from Tools.Directories import resolveFilename, SCOPE_PLUGINS

PluginLanguageDomain = "ShootYourScreen"
PluginLanguagePath = "Extensions/ShootYourScreen/locale"


def localeInit():
	gettext.bindtextdomain(PluginLanguageDomain, resolveFilename(SCOPE_PLUGINS, PluginLanguagePath))


def pluginCatalog():  # The file is cached by gettext.
	path = resolveFilename(SCOPE_PLUGINS, PluginLanguagePath)
	return getattr(gettext.translation(PluginLanguageDomain, path, fallback=True), "_catalog", {})


def _(txt):
	translated = gettext.dgettext(PluginLanguageDomain, txt)
	if translated == txt and txt not in pluginCatalog():  # A translation can be equal to the English text.
		translated = gettext.gettext(txt)  # Texts that enigma2 has already translated.
	return translated


localeInit()
language.addCallback(localeInit)

__version__ = "1.2"
