###########################################
# maintainer: <plnick@vuplus-support.org> #
##    http://www.vuplus-support.org      ##
###########################################

# This plugin is free software, you are allowed to
# modify it (if you keep the license),
# but you are not allowed to distribute/publish
# it without source code (this version and your modifications).
# This means you also have to distribute
# source code of your modifications.

from Plugins.Plugin import PluginDescriptor

from . import _
from .capture import MENU_CLOSE_DELAY, screenshotCapture
from .settings import settings

# Enigma2 loads this file at every start. The screens are imported when they are opened.


def openMenu(session, **kwargs):
	from .ui import openMenu as showMenu
	showMenu(session)


def takeScreenshot(session, **kwargs):
	screenshotCapture.capture(minDelay=MENU_CLOSE_DELAY)


def openGallery(session, **kwargs):
	from .gallery import ScreenshotGallery
	session.open(ScreenshotGallery)


def autostart(reason, **kwargs):
	if reason == 0 and "session" in kwargs:
		screenshotCapture.start(kwargs["session"])


def Plugins(**kwargs):
	descriptors = [
		PluginDescriptor(where=PluginDescriptor.WHERE_SESSIONSTART, fnc=autostart),
		PluginDescriptor(name="ShootYourScreen", description=_("make Screenshots"), where=PluginDescriptor.WHERE_PLUGINMENU, icon="shootyourscreen.png", fnc=openMenu)
	]
	if hasattr(PluginDescriptor, "WHERE_BUTTONSETUP"):  # Not available in openHDF.
		descriptors.append(PluginDescriptor(name=_("Take a screenshot"), description=_("make Screenshots"), where=PluginDescriptor.WHERE_BUTTONSETUP, fnc=takeScreenshot))
		descriptors.append(PluginDescriptor(name=_("Show screenshots"), description=_("make Screenshots"), where=PluginDescriptor.WHERE_BUTTONSETUP, fnc=openGallery))
	if settings.extensions.value:
		descriptors.append(PluginDescriptor(name="ShootYourScreen", description=_("make Screenshots"), where=PluginDescriptor.WHERE_EXTENSIONSMENU, fnc=openMenu))
	return descriptors
